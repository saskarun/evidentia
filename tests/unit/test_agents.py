import asyncio
import time
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from src.agents import rca as rca_mod
from src.agents.runtime import get_runtime, set_runtime
from src.agents.sre import SreAgent
from src.config import get_settings
from src.graph import query_graph as qg
from src.mcp_servers.hub import McpHub
from src.telemetry import records


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    real = get_settings()
    fake = SimpleNamespace(telemetry_dir=tmp_path / "telemetry", mock_llm=True, sre_p95_ms=0.0, sre_error_rate=real.sre_error_rate,
                           sre_inflight_throttle=real.sre_inflight_throttle, sre_inflight_open=real.sre_inflight_open,
                           sre_429_threshold=real.sre_429_threshold, sre_breaker_cooldown_s=real.sre_breaker_cooldown_s,
                           sre_interval_s=1.0, fallback_llm_model=real.fallback_llm_model)
    monkeypatch.setattr(records, "get_settings", lambda: fake)
    import src.agents.sre as sre_mod
    monkeypatch.setattr(sre_mod, "get_settings", lambda: fake)
    monkeypatch.setattr(rca_mod, "get_settings", lambda: fake)
    monkeypatch.setattr(rca_mod, "RCA_DIR", tmp_path / "rca")
    monkeypatch.setattr(rca_mod, "ROOT", tmp_path)
    (tmp_path / "docs").mkdir()
    set_runtime(breaker="closed", max_hops_cap=3, use_fallback_model=False, reason="")
    yield fake
    set_runtime(breaker="closed", max_hops_cap=3, use_fallback_model=False, reason="")


def rec(ms=100, error=None, hit=False, blocked=False):
    return {"tenant": "hospital_a", "trace_id": "t", "total_ms": ms, "error": error, "cache_hit": hit, "blocked": blocked, "timings": {"synthesize_1": ms * 0.8, "cache": 5},
            "tokens": {}, "hops": 2, "seeds": 3, "model": "m", "verification": {}}


def test_sre_throttles_hops_on_latency_breach_then_restores():
    async def run():
        sre = SreAgent()
        for _ in range(10):
            sre.observe(rec(ms=6000))
        await sre.evaluate()
        assert get_runtime().max_hops_cap == 1
        assert any(i["type"] == "latency_breach" for i in sre.incidents)
        sre.win.clear()
        for _ in range(10):
            sre.observe(rec(ms=100))
        sre._healthy_since = time.time() - 30
        await sre.evaluate()
        await sre.evaluate()
        assert get_runtime().max_hops_cap == 3
    asyncio.run(run())


def test_sre_breaker_open_half_open_closed():
    async def run():
        sre = SreAgent()
        for _ in range(12):
            sre.observe(rec(ms=100, error="RuntimeError"))
        await sre.evaluate()
        assert get_runtime().breaker == "open"
        assert any(i["type"] == "circuit_open" and i["severity"] == "critical" for i in sre.incidents)
        set_runtime(breaker_opened_at=time.time() - 60)
        sre.win.clear()
        await sre.evaluate()
        assert get_runtime().breaker == "half_open"
        for _ in range(3):
            sre.observe(rec(ms=100))
        assert get_runtime().breaker == "closed"
        # a failure while half-open re-opens immediately
        set_runtime(breaker="half_open")
        sre.observe(rec(error="X"))
        assert get_runtime().breaker == "open"
    asyncio.run(run())


def test_sre_load_shedding_and_429_fallback_routing(isolated):
    async def run():
        sre = SreAgent()
        sre.inflight = isolated.sre_inflight_open + 1
        await sre.evaluate()
        assert get_runtime().breaker == "open"
        set_runtime(breaker="closed")
        sre.inflight = 0
        for _ in range(3):
            sre.record_llm_error("429")
        await sre.evaluate()
        assert get_runtime().use_fallback_model is True
    asyncio.run(run())


def test_incident_triggers_rca_report(tmp_path):
    async def run():
        agent = rca_mod.RcaAgent(hub=None)
        for i in range(20):
            records.append("queries.jsonl", rec(ms=200 + 100 * i))
        sre = SreAgent(on_incident=agent.handle)
        for _ in range(10):
            sre.observe(rec(ms=7000))
        await sre.evaluate()
        await asyncio.sleep(0.5)
        for _ in range(50):
            if agent.reports:
                break
            await asyncio.sleep(0.2)
        assert agent.reports, "RCA agent was not triggered by the SRE incident"
        md = open(agent.reports[0]["path"]).read()
        for section in ("# Root Cause Analysis", "## Summary", "## Evidence", "## Ranked root-cause hypotheses", "## Remediation steps"):
            assert section in md
        assert (tmp_path / "docs" / "RCA_report.md").exists()
    asyncio.run(run())


# ---------------- LLM failure handling inside the query graph ----------------
def _rate_limit():
    return anthropic.RateLimitError("rate limited", response=httpx.Response(429, request=httpx.Request("POST", "http://x")), body=None)


def test_llm_429_routes_to_fallback_model_and_is_reported(monkeypatch):
    async def run():
        calls = []

        async def fake_generate(msgs, model, temperature):
            calls.append(model)
            if len(calls) == 1:
                raise _rate_limit()
            return "INSUFFICIENT_EVIDENCE: test", {"input": 1, "output": 1, "cache_read": 0}

        monkeypatch.setattr(qg, "_generate", fake_generate)
        monkeypatch.setattr(qg.get_settings(), "mock_llm", False, raising=False)
        async with McpHub("inproc") as hub:
            sre = SreAgent(hub)
            eng = qg.QueryEngine(hub, sre)
            r = await eng.ask("hospital_a", "Which tier is tirzepatide on at St. Meridian Health?", use_cache=False)
        assert len(set(calls)) == 2 and r["model"] == get_settings().fallback_llm_model
        assert [k for _, k in sre.llm_events] == ["429"]
    asyncio.run(run())


def test_both_routes_failing_degrades_to_verified_evidence(monkeypatch):
    async def run():
        async def always_429(*a, **k):
            raise _rate_limit()

        monkeypatch.setattr(qg, "_generate", always_429)
        async with McpHub("inproc") as hub:
            r = await qg.QueryEngine(hub, SreAgent(hub)).ask("hospital_a", "Which tier is tirzepatide on at St. Meridian Health?", use_cache=False)
        assert r["model"] == "degraded-template" and "Degraded mode" in r["answer"]
        assert r["verification"]["support_rate"] == 1.0  # template answers are built only from cited triples
    asyncio.run(run())


def test_open_breaker_serves_degraded_answers_without_llm(monkeypatch):
    async def run():
        async def boom(*a, **k):
            raise AssertionError("LLM must not be called while the breaker is open")

        monkeypatch.setattr(qg, "_generate", boom)
        set_runtime(breaker="open", breaker_opened_at=time.time())
        async with McpHub("inproc") as hub:
            r = await qg.QueryEngine(hub).ask("hospital_a", "Does dulaglutide require prior authorization at St. Meridian Health?", use_cache=False)
        assert r["model"] == "degraded-template" and r["flags"].get("blocked") is None
    asyncio.run(run())
