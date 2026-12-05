"""RCA Agent: event-driven diagnostic subgraph triggered by SRE incidents.

gather (MCP telemetry tools + local spans) -> correlate (deterministic, evidence-ranked hypotheses)
-> draft (Sonnet writes the markdown report from the evidence; deterministic template as fallback)
-> write (docs/rca/RCA-<id>.md and the rolling docs/RCA_report.md)."""
from __future__ import annotations

import asyncio
import json
import statistics
import time
from collections import defaultdict
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from src.config import ROOT, get_settings
from src.llm import get_llm
from src.telemetry import records

RCA_DIR = ROOT / "docs" / "rca"

REMEDIATION = {
    "llm_generation_latency": ["Keep reasoning effort at `low` (LLM_EFFORT) or route interactive traffic to the fallback model.", "Serve repeated questions from the semantic cache; consider lowering the cache threshold only after reviewing precision.", "Raise provider rate limits or add a second provider route."],
    "embedding_cpu_contention": ["Cap concurrent embedding calls and run the embedder with an explicit thread budget.", "Cache query embeddings for identical normalised queries before the semantic lookup.", "Scale the API to more worker processes when the host has spare cores."],
    "graph_store_latency": ["Check the Kuzu read-only handles and the MCP graph server for blocking calls; consider in-process mode for the hot path.", "Warm the buffer pool at start-up and limit traversal breadth (top_k_edges, max_hops)."],
    "mcp_failure": ["Inspect `data/telemetry/mcp_events.jsonl` for the failing server and restart it (the hub auto-falls back to in-process calls).", "Lower per-call MCP timeout only after confirming the server is healthy."],
    "provider_rate_limit": ["Fallback model routing is active; confirm the fallback model quota.", "Add client-side token-bucket throttling and request coalescing for identical in-flight questions."],
    "capacity_saturation": ["Shed load earlier (lower `sre_inflight_open`) and return cache/template answers while open.", "Run more API workers and enable the circuit breaker's half-open trial limits."],
    "grounding_regression": ["Review the unsupported claims below against retrieved evidence; if the evidence was missing, widen `max_hops` or raise `top_k_edges` for that seed class.", "Add the failing question to the regression QA set and re-run `python -m tests.eval.run`."],
    "traffic_mix_change": ["No action unless sustained; compare cache hit ratio against the baseline window."],
}


class RcaState(TypedDict, total=False):
    incident: dict
    evidence: dict
    analysis: dict
    markdown: str
    path: str


def _pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else 0.0


async def gather(state: RcaState, config) -> dict:
    hub = config["configurable"].get("hub")
    ev: dict = {}
    if hub:
        ev["metrics_5m"], ev["errors"], ev["incidents"] = await asyncio.gather(
            hub.call("telemetry", "query_metrics", window_s=300),
            hub.call("telemetry", "get_recent_errors", limit=10, window_s=900),
            hub.call("telemetry", "list_incidents", limit=10))
    recent = [r for r in records.read("queries.jsonl", 600) if time.time() - r["ts"] < 600 and not r.get("blocked")]
    half = len(recent) // 2
    ev["n_recent"] = len(recent)
    ev["recent"] = recent
    ev["baseline"], ev["window"] = recent[:half], recent[half:]
    spans = [s for s in records.read("spans.jsonl", 1500) if time.time() * 1e9 - s["end_ns"] < 600e9]
    by = defaultdict(list)
    for s in spans:
        by[s["name"]].append(s["duration_ms"])
    ev["slow_spans"] = sorted(({"name": k, "n": len(v), "p95_ms": round(_pct(v, 0.95), 1), "max_ms": round(max(v), 1)} for k, v in by.items() if k.startswith("rag.")),
                              key=lambda x: -x["p95_ms"])[:8]
    return {"evidence": ev}


def _stage_p95(rows):
    agg = defaultdict(list)
    for r in rows:
        for k, v in r.get("timings", {}).items():
            agg[k.rsplit("_", 1)[0] if k[-1].isdigit() and "_" in k else k].append(v)
    return {k: round(_pct(v, 0.95), 1) for k, v in agg.items()}


async def correlate(state: RcaState, config) -> dict:
    inc, ev = state["incident"], state["evidence"]
    d = inc.get("detail", {})
    rows, win, base = ev["recent"], ev["window"], ev["baseline"]
    stage_p95 = _stage_p95(win or rows)
    base_p95 = _stage_p95(base)
    total95 = _pct([r["total_ms"] for r in win or rows], 0.95)
    findings, causes = [], []
    dom = max(stage_p95.items(), key=lambda kv: kv[1], default=("n/a", 0))
    findings.append(f"P95 end-to-end latency in the incident window: {total95:.0f} ms over {len(win or rows)} queries; dominant stage `{dom[0]}` at P95 {dom[1]:.0f} ms.")
    for k, v in stage_p95.items():
        b = base_p95.get(k)
        if b and v > 1.5 * b and v > 50:
            findings.append(f"Stage `{k}` P95 rose from {b:.0f} ms (baseline) to {v:.0f} ms ({v / b:.1f}x).")
    hit_w = sum(r["cache_hit"] for r in win) / len(win) if win else 0
    hit_b = sum(r["cache_hit"] for r in base) / len(base) if base else 0
    if base and abs(hit_w - hit_b) > 0.15:
        findings.append(f"Semantic cache hit ratio moved from {hit_b:.0%} to {hit_w:.0%}.")
        causes.append(("traffic_mix_change", 0.4, f"cache hit ratio {hit_b:.0%} -> {hit_w:.0%}"))
    by_hops = defaultdict(list)
    for r in win:
        if r.get("hops"):
            by_hops[r["hops"]].append(r["total_ms"])
    if len(by_hops) > 1:
        findings.append("Latency by hop radius (P95 ms): " + ", ".join(f"{h}-hop {_pct(v, 0.95):.0f}" for h, v in sorted(by_hops.items())))
    err = [r for r in win if r.get("error")]
    if err:
        findings.append(f"{len(err)} failed requests in window ({len(err) / len(win):.0%}).")
    mcp_ev = (ev.get("errors") or {}).get("mcp_events", [])
    if mcp_ev:
        findings.append(f"{len(mcp_ev)} recent MCP/judge/SRE error events, latest: {mcp_ev[-1].get('server')}.{mcp_ev[-1].get('tool', '')} {mcp_ev[-1].get('kind')}.")
    typ = inc["type"]
    syn = stage_p95.get("synthesize", 0)
    emb = stage_p95.get("cache", 0) + stage_p95.get("entry_points", 0)
    ret = stage_p95.get("retrieve_1hop", 0) + stage_p95.get("retrieve_2hop", 0) + stage_p95.get("retrieve_3hop", 0)
    infl = d.get("inflight", 0)
    if typ in ("latency_breach", "load_spike", "circuit_open"):
        if syn and syn >= max(emb, ret):
            causes.append(("llm_generation_latency", 0.7, f"synthesize P95 {syn:.0f} ms is the largest stage"))
        if emb and emb >= max(syn, ret) * 0.8:
            causes.append(("embedding_cpu_contention", 0.65, f"query embedding + entry-point lookup P95 {emb:.0f} ms under {infl} in-flight"))
        if ret and ret >= 0.5 * max(syn, emb, 1):
            causes.append(("graph_store_latency", 0.5, f"retrieve P95 {ret:.0f} ms"))
        if infl >= get_settings().sre_inflight_throttle:
            causes.append(("capacity_saturation", 0.75, f"{infl} in-flight requests exceeded the throttle threshold"))
    if typ == "rate_limit" or d.get("llm_429_30s", 0) or d.get("llm_5xx_30s", 0):
        causes.append(("provider_rate_limit", 0.85, f"{d.get('llm_429_30s', 0)} x HTTP 429 and {d.get('llm_5xx_30s', 0)} x 5xx/timeouts in 30 s"))
    if typ == "store_latency":
        causes.append(("graph_store_latency", 0.8, f"store probe averaged {d.get('probe_ms') or 0:.0f} ms"))
    if mcp_ev or d.get("mcp_failures_total"):
        causes.append(("mcp_failure", 0.6 if typ != "circuit_open" else 0.8, f"{len(mcp_ev)} MCP error events"))
    unsupported = []
    if typ == "low_faithfulness":
        unsupported = d.get("judge", {}).get("unsupported", [])
        causes.append(("grounding_regression", 0.8, f"judge score {d.get('judge', {}).get('score', 0):.2f}; {len(unsupported)} unsupported claim(s)"))
        trace = d.get("judge", {}).get("trace_id")
        rec = next((r for r in rows if r.get("trace_id") == trace), None)
        if rec:
            findings.append(f"Offending trace `{trace}`: model `{rec.get('model')}`, hops {rec.get('hops')}, {rec.get('seeds')} seeds, saved {rec['tokens'].get('saved_pct')}% tokens.")
    if not causes:
        causes.append(("traffic_mix_change", 0.3, "no stage regressed against baseline; incident likely transient"))
    causes = sorted({c[0]: c for c in sorted(causes, key=lambda c: c[1])}.values(), key=lambda c: -c[1])
    analysis = {"findings": findings, "causes": [{"cause": c, "confidence": conf, "evidence": e} for c, conf, e in causes],
                "stage_p95_ms": stage_p95, "baseline_stage_p95_ms": base_p95, "total_p95_ms": total95, "slow_spans": ev["slow_spans"], "unsupported": unsupported,
                "remediation": [r for c, *_ in causes for r in REMEDIATION.get(c, [])][:8]}
    return {"analysis": analysis}


def _template(inc: dict, a: dict) -> str:
    ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(inc.get("ts", time.time())))
    lines = [f"# Root Cause Analysis: {inc['id']}", "",
             f"- **Incident type:** `{inc['type']}` ({inc['severity']})", f"- **Detected:** {ts}",
             f"- **Automated actions:** {'; '.join(inc.get('actions', [])) or 'none'}",
             f"- **Runtime at detection:** max_hops cap {inc['runtime']['max_hops_cap']}, breaker `{inc['runtime']['breaker']}`, fallback model {inc['runtime']['use_fallback_model']}", "",
             "## Summary", "",
             f"The SRE agent raised `{inc['type']}`. The most likely root cause is **{a['causes'][0]['cause'].replace('_', ' ')}** "
             f"(confidence {a['causes'][0]['confidence']:.0%}): {a['causes'][0]['evidence']}.", "", "## Evidence", ""]
    lines += [f"- {f}" for f in a["findings"]]
    lines += ["", "### Stage latency (P95, ms)", "", "| Stage | Baseline | Incident window |", "|---|---|---|"]
    for k, v in sorted(a["stage_p95_ms"].items(), key=lambda kv: -kv[1]):
        lines.append(f"| {k} | {a['baseline_stage_p95_ms'].get(k, '-')} | {v} |")
    if a["slow_spans"]:
        lines += ["", "### Slowest OpenTelemetry spans", "", "| Span | n | P95 ms | Max ms |", "|---|---|---|---|"]
        lines += [f"| `{s['name']}` | {s['n']} | {s['p95_ms']} | {s['max_ms']} |" for s in a["slow_spans"]]
    if a["unsupported"]:
        lines += ["", "### Unsupported claims reported by the faithfulness judge", ""]
        lines += [f"- {u['claim']} ({u['reason']})" for u in a["unsupported"]]
    lines += ["", "## Ranked root-cause hypotheses", "", "| # | Cause | Confidence | Evidence |", "|---|---|---|---|"]
    lines += [f"| {i} | {c['cause'].replace('_', ' ')} | {c['confidence']:.0%} | {c['evidence']} |" for i, c in enumerate(a["causes"], 1)]
    lines += ["", "## Remediation steps", ""] + [f"{i}. {r}" for i, r in enumerate(a["remediation"], 1)]
    return "\n".join(lines) + "\n"


DRAFT_SYSTEM = """You are the RCA agent of a healthcare Graph RAG platform. Write a concise, audit-ready Root Cause Analysis in Markdown
from the structured analysis provided. Sections: Summary, Timeline/Impact, Evidence (keep the provided tables), Root cause (ranked), Remediation (numbered), Prevention.
Use ONLY facts present in the input. Do not invent metrics. Start with the title line `# Root Cause Analysis: <incident id>`."""


async def draft(state: RcaState, config) -> dict:
    inc, a = state["incident"], state["analysis"]
    fallback = _template(inc, a)
    if get_settings().mock_llm:
        return {"markdown": fallback}
    try:
        llm = get_llm(0.0, max_tokens=5000, effort="medium")
        payload = json.dumps({"incident": {k: inc[k] for k in ("id", "type", "severity", "actions", "runtime")}, "analysis": a, "template_report": fallback}, default=str)[:24000]
        res = await asyncio.wait_for(llm.ainvoke([{"role": "system", "content": DRAFT_SYSTEM}, {"role": "user", "content": payload}]), 90)
        md = res.text.strip()
        return {"markdown": md if md.startswith("# ") else fallback}
    except Exception:
        return {"markdown": fallback}


async def write(state: RcaState, config) -> dict:
    inc = state["incident"]
    RCA_DIR.mkdir(parents=True, exist_ok=True)
    p = RCA_DIR / f"RCA-{inc['id']}.md"
    p.write_text(state["markdown"])
    index = sorted(RCA_DIR.glob("RCA-*.md"), reverse=True)
    body = ["# Root Cause Analysis Reports", "", "Generated automatically by the RCA agent in response to SRE incidents. Newest first.", "",
            "| Incident | Type | File |", "|---|---|---|"]
    for f in index[:30]:
        t = f.read_text().splitlines()
        typ = next((l.split("`")[1] for l in t if l.startswith("- **Incident type:**")), "-")
        body.append(f"| {f.stem[4:]} | {typ} | [{f.name}](rca/{f.name}) |")
    if index:
        body += ["", "---", "", "## Latest report", "", index[0].read_text()]
    (ROOT / "docs" / "RCA_report.md").write_text("\n".join(body) + "\n")
    records.append("rca.jsonl", {"incident_id": inc["id"], "type": inc["type"], "path": str(p), "top_cause": state["analysis"]["causes"][0]["cause"]})
    return {"path": str(p)}


def build_rca_graph():
    g = StateGraph(RcaState)
    for n, f in [("gather", gather), ("correlate", correlate), ("draft", draft), ("write", write)]:
        g.add_node(n, f)
    g.add_edge(START, "gather")
    g.add_edge("gather", "correlate")
    g.add_edge("correlate", "draft")
    g.add_edge("draft", "write")
    g.add_edge("write", END)
    return g.compile()


class RcaAgent:
    def __init__(self, hub):
        self.hub = hub
        self.graph = build_rca_graph()
        self._lock = asyncio.Lock()
        self._last: dict[str, float] = {}
        self.reports: list[dict] = []

    async def handle(self, incident: dict, force: bool = False) -> str | None:
        """SRE event hook. One RCA at a time; same incident type at most every 60 s (``force`` = operator-requested)."""
        typ = incident["type"]
        if not force and time.time() - self._last.get(typ, 0) < 60:
            return None
        self._last[typ] = time.time()
        async with self._lock:
            out = await self.graph.ainvoke({"incident": {**incident, "ts": incident.get("ts", time.time())}}, {"configurable": {"hub": self.hub}})
        self.reports.append({"incident": incident["id"], "type": typ, "path": out["path"]})
        return out["path"]
