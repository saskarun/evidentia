"""mcp-telemetry-store: incident and metric querying over the local telemetry store
(data/telemetry/*.jsonl, written by the Observability and SRE agents). Used by the RCA agent.
Run: python -m src.mcp_servers.telemetry_server  (stdio)"""
from __future__ import annotations

import json
import time

from mcp.server.fastmcp import FastMCP

from src.config import get_settings

NAME = "mcp-telemetry-store"


def _read(name: str, limit: int = 5000) -> list[dict]:
    p = get_settings().telemetry_dir / name
    if not p.exists():
        return []
    lines = p.read_text().splitlines()[-limit:]
    out = []
    for l in lines:
        try:
            out.append(json.loads(l))
        except json.JSONDecodeError:
            pass
    return out


def query_metrics(window_s: int = 300) -> dict:
    """Aggregate query metrics (count, error rate, latency percentiles, cache hit ratio, token savings) in the window."""
    now = time.time()
    rows = [r for r in _read("queries.jsonl") if now - r.get("ts", 0) <= window_s]
    if not rows:
        return {"count": 0, "window_s": window_s}
    lat = sorted(r["total_ms"] for r in rows)
    pct = lambda p: lat[min(len(lat) - 1, int(p * len(lat)))]
    return {
        "count": len(rows), "window_s": window_s, "p50_ms": pct(0.5), "p95_ms": pct(0.95), "max_ms": lat[-1],
        "error_rate": sum(1 for r in rows if r.get("error")) / len(rows),
        "cache_hit_ratio": sum(1 for r in rows if r.get("cache_hit")) / len(rows),
        "blocked": sum(1 for r in rows if r.get("blocked")),
        "avg_tokens_saved_pct": sum(r.get("tokens", {}).get("saved_pct", 0) for r in rows) / len(rows),
        "avg_max_hops": sum(r.get("hops", 0) for r in rows) / len(rows),
    }


def list_incidents(limit: int = 20) -> dict:
    """Recent SRE incidents (latency breaches, 429 storms, breaker trips, MCP timeouts)."""
    return {"incidents": _read("incidents.jsonl")[-limit:]}


def get_trace_summary(trace_id: str) -> dict:
    """Stage-level timing breakdown of a single query by trace id."""
    for r in reversed(_read("queries.jsonl")):
        if r.get("trace_id") == trace_id:
            return {"found": True, "record": r}
    return {"found": False}


def get_recent_errors(limit: int = 20, window_s: int = 900) -> dict:
    """Failed or low-faithfulness queries and MCP failures in the window."""
    now = time.time()
    rows = [r for r in _read("queries.jsonl") if now - r.get("ts", 0) <= window_s]
    bad = [r for r in rows if r.get("error") or r.get("faithfulness", 1.0) < 0.95 or r.get("mcp_failures")]
    return {"errors": bad[-limit:], "mcp_events": _read("mcp_events.jsonl")[-limit:]}


TOOLS = [query_metrics, list_incidents, get_trace_summary, get_recent_errors]


def build() -> FastMCP:
    mcp = FastMCP(NAME, log_level="WARNING")
    for t in TOOLS:
        mcp.tool()(t)
    return mcp


if __name__ == "__main__":
    build().run(transport="stdio")
