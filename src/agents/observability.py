"""Observability Agent: asynchronous post-execution telemetry node.

For every query it (1) persists the structured JSON trace record (stage latencies, token burn, cache
outcome, citation coverage), (2) updates OTel metrics, (3) feeds the SRE agent, and (4) for a sampled
share of answers runs the Sonnet faithfulness judge, maintaining rolling Faithfulness/Recall scores."""
from __future__ import annotations

import asyncio
import json
import random
import time
from collections import deque

from src.config import get_settings
from src.eval.judge import ajudge
from src.telemetry import metrics, records


class ObservabilityAgent:
    def __init__(self, sre=None, window: int = 500):
        self.sre = sre
        self.recent: deque[dict] = deque(maxlen=window)
        self.judged: deque[dict] = deque(maxlen=200)
        self._tasks: set[asyncio.Task] = set()

    def schedule(self, rec: dict, result: dict) -> None:
        t = asyncio.get_running_loop().create_task(self.on_query(rec, result))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def on_query(self, rec: dict, result: dict) -> None:
        """Never blocks the response path: heavy work is scheduled as background tasks."""
        self.recent.append(rec)
        await asyncio.to_thread(records.append, "queries.jsonl", rec)
        metrics.record_query(rec)
        if self.sre:
            self.sre.observe(rec)
        self._refresh_gauges()
        s = get_settings()
        if (not rec["cache_hit"] and not rec["blocked"] and not s.mock_llm and result.get("context", {}).get("edges")
                and rec.get("verification", {}).get("n_claims") and random.random() < s.judge_sample_rate):
            t = asyncio.create_task(self._judge(rec, result))
            self._tasks.add(t)
            t.add_done_callback(self._tasks.discard)

    async def _judge(self, rec: dict, result: dict) -> None:
        try:
            j = await ajudge(result["answer"], result["context"])
        except Exception as e:  # judge failures must never affect serving
            records.append("mcp_events.jsonl", {"server": "judge", "kind": "error", "msg": str(e)[:160]})
            return
        out = {"trace_id": rec["trace_id"], "tenant": rec["tenant"], "score": j["score"], "n_claims": j["n_claims"], "unsupported": j["unsupported"][:5]}
        self.judged.append(out)
        records.append("judgements.jsonl", out)
        self._refresh_gauges()
        if self.sre and j["score"] < 0.95:
            self.sre.report_low_faithfulness(out)

    def _refresh_gauges(self) -> None:
        rows = [r for r in self.recent if not r["blocked"]]
        if rows:
            cov = [r["verification"].get("citation_coverage") for r in rows if r.get("verification")]
            if cov:
                metrics.set_gauge("rag.citation_coverage", sum(cov) / len(cov))
            metrics.set_gauge("rag.tokens.saved_pct_rolling", sum(r["tokens"].get("saved_pct", 0) for r in rows) / len(rows))
            metrics.set_gauge("rag.cache.hit_ratio", sum(1 for r in rows if r["cache_hit"]) / len(rows))
        if self.judged:
            metrics.set_gauge("rag.faithfulness", sum(j["score"] for j in self.judged) / len(self.judged))

    def rolling(self) -> dict:
        rows = [r for r in self.recent if not r["blocked"]]
        lat = sorted(r["total_ms"] for r in rows)
        pct = lambda p: lat[min(len(lat) - 1, int(p * len(lat)))] if lat else None
        return {
            "n": len(rows), "p50_ms": pct(0.5), "p95_ms": pct(0.95),
            "faithfulness_judge": (sum(j["score"] for j in self.judged) / len(self.judged)) if self.judged else None, "n_judged": len(self.judged),
            "citation_coverage": metrics.get_gauges().get("rag.citation_coverage"), "support_rate": (sum(r["verification"].get("support_rate", 1) for r in rows if r.get("verification")) / max(1, sum(1 for r in rows if r.get("verification")))) if rows else None,
            "cache_hit_ratio": metrics.get_gauges().get("rag.cache.hit_ratio"), "tokens_saved_pct": metrics.get_gauges().get("rag.tokens.saved_pct_rolling"),
        }
