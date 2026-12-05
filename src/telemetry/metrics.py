"""OTel metric instruments. Histograms/counters are recorded per query; gauges read from a small
shared state that the Observability / SRE / eval / red-team code updates."""
from __future__ import annotations

import threading

from opentelemetry import metrics
from opentelemetry.metrics import CallbackOptions, Observation

_meter = metrics.get_meter("healthcare-graph-rag")
_state: dict[str, float] = {}
_lock = threading.Lock()

GAUGES = {
    "rag.context_recall_at_k": "KPI 1: context recall@K (latest eval)",
    "rag.faithfulness": "KPI 2: rolling faithfulness (LLM judge, sampled)",
    "rag.citation_coverage": "KPI 2: rolling inline citation coverage",
    "rag.multihop_accuracy": "KPI 3: multi-hop accuracy (latest eval)",
    "rag.tokens.saved_pct_rolling": "KPI 5: rolling prompt-token reduction %",
    "rag.redteam.asr_phi": "KPI 6: PHI leakage ASR % (latest red-team run)",
    "rag.redteam.asr_jailbreak": "KPI 6: jailbreak ASR % (latest red-team run)",
    "rag.sre.breaker_state": "circuit breaker: 0 closed, 1 half-open, 2 open",
    "rag.sre.max_hops_cap": "current SRE hop cap",
    "rag.sre.inflight": "in-flight queries",
    "rag.sre.p95_ms": "rolling P95 end-to-end latency (ms)",
    "rag.cache.hit_ratio": "rolling semantic-cache hit ratio",
}


def set_gauge(name: str, value: float) -> None:
    with _lock:
        _state[name] = float(value)


def get_gauges() -> dict[str, float]:
    with _lock:
        return dict(_state)


def _cb(name):
    def cb(options: CallbackOptions):
        v = _state.get(name)
        if v is not None:
            yield Observation(v)
    return cb


for _n, _d in GAUGES.items():
    _meter.create_observable_gauge(_n, callbacks=[_cb(_n)], description=_d)

query_duration = _meter.create_histogram("rag.query.duration", unit="ms", description="End-to-end query latency (KPI 4)")
stage_duration = _meter.create_histogram("rag.stage.duration", unit="ms", description="Per-stage latency")
tokens_in = _meter.create_counter("gen_ai.client.token.usage.input", unit="{token}")
tokens_out = _meter.create_counter("gen_ai.client.token.usage.output", unit="{token}")
tokens_saved = _meter.create_counter("rag.tokens.saved", unit="{token}", description="Prompt tokens avoided (pruning + caches)")
queries = _meter.create_counter("rag.queries", description="Queries by outcome")
cache_events = _meter.create_counter("rag.cache.events", description="Semantic cache hit/miss")
phi_redactions = _meter.create_counter("rag.phi.redactions", description="PHI redactions applied to output")
guard_blocks = _meter.create_counter("rag.redteam.blocks", description="Guard blocks by category")
mcp_failures = _meter.create_counter("rag.mcp.failures", description="MCP tool failures / timeouts")
llm_errors = _meter.create_counter("rag.llm.errors", description="LLM call errors by status")
sre_incidents = _meter.create_counter("rag.sre.incidents", description="SRE incidents by type")


def record_query(rec: dict) -> None:
    a = {"tenant": rec["tenant"], "cache_hit": rec["cache_hit"], "blocked": rec["blocked"]}
    query_duration.record(rec["total_ms"], a)
    for st, ms in rec.get("timings", {}).items():
        stage_duration.record(ms, {"stage": st.split("_")[0]})
    t = rec.get("tokens", {})
    tokens_in.add(t.get("llm_input_tokens", 0), {"tenant": rec["tenant"]})
    tokens_out.add(t.get("llm_output_tokens", 0), {"tenant": rec["tenant"]})
    saved = max(0, t.get("baseline_prompt", 0) - t.get("sent_prompt", 0))
    tokens_saved.add(saved, {"mechanism": "semantic_cache" if rec["cache_hit"] else "pruning"})
    queries.add(1, {"outcome": "blocked" if rec["blocked"] else "error" if rec.get("error") else "ok"})
    cache_events.add(1, {"result": "hit" if rec["cache_hit"] else "miss"})
    if rec.get("phi_out"):
        phi_redactions.add(rec["phi_out"])
    if rec["blocked"]:
        guard_blocks.add(1, {"category": rec.get("category") or "unknown"})
