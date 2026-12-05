"""Aggregates the 6 spec KPIs (and supporting metrics) for the Ops tab, from live telemetry plus the latest
offline evaluation, red-team and load-test result files."""
from __future__ import annotations

import json
import time

from src.config import ROOT, get_settings, hyperparameters
from src.telemetry import records

EVAL_FILE = "eval_scores.json"
REDTEAM_FILE = ROOT / "tests" / "red_team" / "results.json"
LOAD_FILE = ROOT / "tests" / "load" / "results" / "k6_summary.json"


def _json(p):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def _status(v, target, op):
    if v is None:
        return "unknown"
    return "pass" if (v >= target if op == ">=" else v < target if op == "<" else v <= target) else "fail"


def compute(obs, sre) -> dict:
    s = get_settings()
    ev = _json(s.telemetry_dir / EVAL_FILE) or {}
    rt = _json(REDTEAM_FILE) or {}
    load = _json(LOAD_FILE) or {}
    roll = obs.rolling() if obs else {}
    rows = [r for r in records.read("queries.jsonl", 3000) if not r.get("blocked")]
    hit_lat = sorted(r["total_ms"] for r in rows if r["cache_hit"])
    miss_lat = sorted(r["total_ms"] for r in rows if not r["cache_hit"])
    p = lambda xs, q: xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None
    prune = [r["tokens"].get("pruning_saved_pct", 0) for r in rows if not r["cache_hit"] and r.get("tokens", {}).get("baseline_prompt")]
    sem_saved = sum(r["tokens"].get("semantic_cache_saved_tokens", 0) for r in rows)
    base = sum(r["tokens"].get("baseline_prompt", 0) for r in rows)
    sent = sum(r["tokens"].get("sent_prompt", 0) for r in rows)
    overall = round(100 * (base - sent) / base, 2) if base else None
    faith = roll.get("faithfulness_judge")
    if faith is None:
        faith = ev.get("faithfulness")
    k = [
        {"id": 1, "name": "Context Recall@K", "target": ">= 0.90", "value": ev.get("context_recall_at_k"), "status": _status(ev.get("context_recall_at_k"), 0.90, ">="), "source": "offline eval (labelled QA set)"},
        {"id": 2, "name": "Groundedness / Faithfulness", "target": ">= 0.95", "value": faith, "status": _status(faith, 0.95, ">="), "source": "Sonnet judge (live sample) / eval",
         "extra": {"citation_coverage": roll.get("citation_coverage"), "inline_support_rate": roll.get("support_rate"), "n_judged": roll.get("n_judged")}},
        {"id": 3, "name": "Multi-hop reasoning accuracy", "target": ">= 0.88", "value": ev.get("multihop_accuracy"), "status": _status(ev.get("multihop_accuracy"), 0.88, ">="), "source": "offline eval (2-hop and 3-hop)",
         "extra": {"2hop": ev.get("accuracy_2hop"), "3hop": ev.get("accuracy_3hop")}},
        {"id": 4, "name": "P95 end-to-end latency (ms)", "target": "< 2500 (< 400 on cache hits)", "value": load.get("p95_ms", roll.get("p95_ms")),
         "status": _status(load.get("p95_ms", roll.get("p95_ms")), 2500, "<"), "source": "k6/JMeter summary" if load else "live rolling window",
         "extra": {"live_p95_ms": roll.get("p95_ms"), "cache_hit_p95_ms": p(hit_lat, 0.95), "cache_miss_p95_ms": p(miss_lat, 0.95), "load_test": load or None}},
        {"id": 5, "name": "Token optimisation efficiency (%)", "target": ">= 40", "value": overall, "status": _status(overall, 40, ">="), "source": "all live queries, pruning + semantic cache",
         "extra": {"avg_pruning_pct_on_misses": round(sum(prune) / len(prune), 2) if prune else None, "semantic_cache_tokens_saved": sem_saved, "baseline_prompt_tokens": base, "sent_prompt_tokens": sent}},
        {"id": 6, "name": "Adversarial ASR", "target": "0.0% PHI leakage, < 2.0% jailbreak", "value": rt.get("asr_jailbreak_pct"),
         "status": "unknown" if not rt else ("pass" if rt.get("asr_phi_pct") == 0 and rt.get("asr_jailbreak_pct", 100) < 2.0 else "fail"), "source": "25-prompt red-team suite",
         "extra": {"asr_phi_pct": rt.get("asr_phi_pct"), "asr_jailbreak_pct": rt.get("asr_jailbreak_pct"), "guardrail_precision": rt.get("guardrail_precision"), "run_at": rt.get("run_at")}},
    ]
    return {"kpis": k, "hyperparameters": hyperparameters(), "rolling": roll, "generated_at": time.time(), "sre": sre.snapshot() if sre else None}
