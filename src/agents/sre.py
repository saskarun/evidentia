"""SRE Agent: continuous health-check + circuit-breaker node.

Signals (rolling 60 s window): P95 end-to-end latency, error rate, in-flight load, LLM HTTP 429/5xx,
MCP tool failures/timeouts, and a local graph-store latency probe (the local analogue of database
RU/s throttling). Actions: throttle max_hops 3 -> 1, route to the fallback model, open the circuit
breaker (serve verified-evidence template answers / semantic-cache hits only), then half-open and close.
Every action is recorded as an incident and triggers the RCA agent."""
from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque

from src.agents.runtime import get_runtime, set_runtime
from src.config import get_settings
from src.telemetry import metrics, records

WINDOW_S = 60.0
BREAKER_CODE = {"closed": 0, "half_open": 1, "open": 2}


class SreAgent:
    def __init__(self, hub=None, on_incident=None):
        self.hub = hub
        self.on_incident = on_incident
        self.win: deque[tuple[float, dict]] = deque()
        self.llm_events: deque[tuple[float, str]] = deque()  # (ts, "429" | "5xx" | "timeout")
        self.probe_ms: deque[float] = deque(maxlen=5)
        self.inflight = 0
        self.consecutive_failures = 0
        self.half_open_ok = 0
        self.incidents: list[dict] = []
        self._cooldown: dict[str, float] = {}
        self._healthy_since: float | None = None
        self._mcp_seen = 0
        self._task: asyncio.Task | None = None
        self.last_eval: dict = {}
        self.sim_until = 0.0  # operator fault injection in progress (tags incidents as simulated)

    # ------------------------------------------------------------ signals
    def enter(self):
        self.inflight += 1
        metrics.set_gauge("rag.sre.inflight", self.inflight)

    def leave(self):
        self.inflight = max(0, self.inflight - 1)
        metrics.set_gauge("rag.sre.inflight", self.inflight)

    def observe(self, rec: dict) -> None:
        now = time.time()
        self.win.append((now, rec))
        failed = bool(rec.get("error"))
        self.consecutive_failures = self.consecutive_failures + 1 if failed else 0
        rt = get_runtime()
        if rt.breaker == "half_open" and not rec.get("blocked"):
            if failed:
                self._open("half-open trial failed")
            else:
                self.half_open_ok += 1
                if self.half_open_ok >= 3:
                    set_runtime(breaker="closed", reason="recovered after half-open trials")
                    self._incident("circuit_closed", "info", {"trials_ok": self.half_open_ok}, ["breaker closed"], trigger_rca=False)
        self._trim(now)

    def record_llm_error(self, kind: str) -> None:
        self.llm_events.append((time.time(), kind))
        from src.telemetry.metrics import llm_errors
        llm_errors.add(1, {"kind": kind})

    def report_low_faithfulness(self, judged: dict) -> None:
        self._incident("low_faithfulness", "warning", {"judge": judged}, ["flagged for RCA"], cooldown=120)

    def _trim(self, now: float):
        while self.win and now - self.win[0][0] > WINDOW_S:
            self.win.popleft()
        while self.llm_events and now - self.llm_events[0][0] > WINDOW_S:
            self.llm_events.popleft()

    # ------------------------------------------------------------ evaluation
    def threshold_p95(self) -> float:
        s = get_settings()
        return s.sre_p95_ms or (2500.0 if s.mock_llm else 20000.0)

    def window_stats(self) -> dict:
        now = time.time()
        self._trim(now)
        rows = [r for _, r in self.win if not r.get("blocked")]
        lat = sorted(r["total_ms"] for r in rows)
        pct = lambda p: lat[min(len(lat) - 1, int(p * len(lat)))] if lat else 0.0
        errs = sum(1 for r in rows if r.get("error"))
        ev = [k for t, k in self.llm_events if now - t <= 30]
        mcp = self.hub.stats["failures"] + self.hub.stats["timeouts"] if self.hub else 0
        return {"n": len(rows), "p50_ms": pct(0.5), "p95_ms": pct(0.95), "error_rate": errs / len(rows) if rows else 0.0,
                "llm_429_30s": ev.count("429"), "llm_5xx_30s": ev.count("5xx") + ev.count("timeout"), "inflight": self.inflight,
                "mcp_failures_total": mcp, "probe_ms": (sum(self.probe_ms) / len(self.probe_ms)) if self.probe_ms else None}

    async def _probe_store(self):
        if not self.hub:
            return
        t = time.perf_counter()
        try:
            await self.hub.call("graph", "get_entity", tenant="hospital_a", entity_id="DRUG:tirzepatide")
        except Exception:
            self.probe_ms.append(9999.0)
            return
        self.probe_ms.append((time.perf_counter() - t) * 1000)

    async def evaluate(self) -> dict:
        s = get_settings()
        rt = get_runtime()
        now = time.time()
        await self._probe_store()
        st = self.window_stats()
        self.last_eval = st
        metrics.set_gauge("rag.sre.p95_ms", st["p95_ms"])
        metrics.set_gauge("rag.sre.breaker_state", BREAKER_CODE[rt.breaker])
        metrics.set_gauge("rag.sre.max_hops_cap", rt.max_hops_cap)
        thr = self.threshold_p95()
        new_mcp = st["mcp_failures_total"] - self._mcp_seen
        self._mcp_seen = st["mcp_failures_total"]

        # ---- circuit breaker
        if rt.breaker == "closed":
            why = None
            if st["n"] >= 10 and st["error_rate"] >= s.sre_error_rate:
                why = f"error rate {st['error_rate']:.0%} >= {s.sre_error_rate:.0%}"
            elif self.consecutive_failures >= 5:
                why = f"{self.consecutive_failures} consecutive failures"
            elif st["inflight"] >= s.sre_inflight_open:
                why = f"in-flight {st['inflight']} >= {s.sre_inflight_open} (load shedding)"
            elif new_mcp >= 3:
                why = f"{new_mcp} MCP tool failures/timeouts"
            elif st["llm_429_30s"] >= 2 * s.sre_429_threshold or st["llm_5xx_30s"] >= 2 * s.sre_429_threshold:
                why = "LLM provider failing (429/5xx storm)"
            if why:
                self._open(why, st)
        elif rt.breaker == "open" and now - rt.breaker_opened_at >= s.sre_breaker_cooldown_s and st["inflight"] < s.sre_inflight_open:
            self.half_open_ok = 0
            set_runtime(breaker="half_open", reason="cooldown elapsed; trialling")
            self._incident("circuit_half_open", "info", st, ["breaker half-open"], trigger_rca=False)

        # ---- hop throttle (3 -> 1)
        overloaded = (st["n"] >= 5 and st["p95_ms"] > thr) or st["inflight"] >= s.sre_inflight_throttle
        if overloaded:
            self._healthy_since = None
            if rt.max_hops_cap != 1:
                set_runtime(max_hops_cap=1, reason=f"P95 {st['p95_ms']:.0f} ms (thr {thr:.0f}) / in-flight {st['inflight']}")
                self._incident("latency_breach" if st["p95_ms"] > thr else "load_spike", "warning", st,
                               [f"max_hops cap 3 -> 1 (P95 {st['p95_ms']:.0f} ms, threshold {thr:.0f} ms, in-flight {st['inflight']})"])
        elif rt.max_hops_cap == 1:
            self._healthy_since = self._healthy_since or now
            if now - self._healthy_since >= 20:
                set_runtime(max_hops_cap=3, reason="load normalised")
                self._incident("hops_restored", "info", st, ["max_hops cap restored to 3"], trigger_rca=False)

        # ---- fallback model on provider rate limits
        if st["llm_429_30s"] >= s.sre_429_threshold or st["llm_5xx_30s"] >= s.sre_429_threshold:
            if not rt.use_fallback_model:
                set_runtime(use_fallback_model=True, reason="LLM 429/5xx; routing to fallback model")
                self._incident("rate_limit", "warning", st, [f"fallback model routing enabled ({s.fallback_llm_model})"])
        elif rt.use_fallback_model and st["llm_429_30s"] == 0 and st["llm_5xx_30s"] == 0 and not any(now - t < 60 for t, _ in self.llm_events):
            set_runtime(use_fallback_model=False, reason="provider healthy")

        # ---- local store latency (analogue of DB throttling)
        if st["probe_ms"] and st["probe_ms"] > 250:
            self._incident("store_latency", "warning", st, ["graph-store probe latency high"], cooldown=60)
        return st

    # ------------------------------------------------------------ fault injection (operator demo / drills)
    SCENARIOS = {"latency_spike": "Synthetic slow queries push P95 over the threshold: SRE throttles max_hops 3 -> 1",
                 "error_burst": "A burst of failed queries: SRE opens the circuit breaker",
                 "rate_limit": "LLM provider returns HTTP 429: SRE routes to the fallback model",
                 "load_spike": "In-flight requests jump: SRE throttles hops (load shedding)"}

    def simulate(self, scenario: str) -> dict:
        """Feed synthetic signals into the same window/counters the real traffic uses. They age out of the 60 s window on their own;
        nothing is written to queries.jsonl, so KPIs and dashboards are not polluted."""
        if scenario not in self.SCENARIOS:
            raise ValueError(f"unknown scenario {scenario!r}")
        self.sim_until = time.time() + 20
        now = time.time()
        if scenario == "latency_spike":
            for _ in range(8):
                self.win.append((now, {"total_ms": self.threshold_p95() * 2.2, "error": None, "blocked": False}))
        elif scenario == "error_burst":
            for _ in range(12):
                self.win.append((now, {"total_ms": 800.0, "error": "simulated failure", "blocked": False}))
            self.consecutive_failures = 5
        elif scenario == "rate_limit":
            for _ in range(get_settings().sre_429_threshold):
                self.record_llm_error("429")
        elif scenario == "load_spike":
            n = get_settings().sre_inflight_throttle + 6
            self.inflight += n
            asyncio.get_running_loop().call_later(12, lambda: setattr(self, "inflight", max(0, self.inflight - n)))
        return {"scenario": scenario, "description": self.SCENARIOS[scenario]}

    # ------------------------------------------------------------ actions
    def _open(self, why: str, st: dict | None = None):
        set_runtime(breaker="open", breaker_opened_at=time.time(), reason=why)
        self.half_open_ok = 0
        self._incident("circuit_open", "critical", st or self.window_stats(), [f"breaker OPEN: {why}", "serving cache hits and verified-evidence template answers"])

    def _incident(self, typ: str, severity: str, detail: dict, actions: list[str], cooldown: float = 30.0, trigger_rca: bool = True):
        now = time.time()
        if now - self._cooldown.get(typ, 0) < cooldown:
            return None
        self._cooldown[typ] = now
        if now < self.sim_until:
            detail = {**detail, "simulated": True}
        inc = {"ts": now, "id": f"INC-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}", "type": typ, "severity": severity, "detail": detail,
               "actions": actions, "runtime": get_runtime().snapshot(), "status": "open" if trigger_rca else "info"}
        self.incidents.append(inc)
        self.incidents = self.incidents[-100:]
        records.append("incidents.jsonl", inc)
        from src.telemetry.metrics import sre_incidents
        sre_incidents.add(1, {"type": typ})
        if trigger_rca and self.on_incident:
            try:
                asyncio.get_running_loop().create_task(self.on_incident(inc))
            except RuntimeError:
                pass
        return inc

    # ------------------------------------------------------------ lifecycle
    async def run(self):
        while True:
            try:
                await self.evaluate()
            except Exception as e:  # the watchdog must never die
                records.append("mcp_events.jsonl", {"server": "sre", "kind": "error", "msg": str(e)[:160]})
            await asyncio.sleep(get_settings().sre_interval_s)

    def start(self):
        self._task = asyncio.create_task(self.run())

    async def stop(self):
        if self._task:
            self._task.cancel()

    def snapshot(self) -> dict:
        return {"runtime": get_runtime().snapshot(), "window": self.last_eval or self.window_stats(), "threshold_p95_ms": self.threshold_p95(),
                "incidents": self.incidents[-10:]}
