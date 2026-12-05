"""Offline KPI evaluation: python -m tests.eval.run [--limit N]
KPI1 Context Recall@K  = share of gold triples present in the retrieved (pruned) context, all 41 labelled questions.
KPI2 Faithfulness      = Sonnet claim-level judge on every answer (supported claims / claims) + inline citation coverage.
KPI3 Multi-hop accuracy = Sonnet judge: does the answer reach the gold conclusion (gold entities/facts)? on 2-hop and 3-hop items.
Writes data/telemetry/eval_scores.json (read by the Ops tab) and docs/eval_report.md."""
from __future__ import annotations

import asyncio
import json
import sys
import time

from pydantic import BaseModel

from src.config import ROOT, get_settings
from src.eval.judge import ajudge
from src.graph.query_graph import QueryEngine
from src.llm import get_llm, structured
from src.mcp_servers.hub import McpHub
from src.storage.snapshots import load_snapshot_file

QA = ROOT / "data" / "qa_set.json"

SYS = """You grade an answer from a healthcare policy assistant against GOLD FACTS (the ground truth chain of reasoning).
The answer is CORRECT only if it reaches the gold conclusion: it must mention every gold ENTITY (by name or an obvious alias/brand name) and
must not contradict the gold facts. Extra correct detail is fine. A refusal or 'insufficient evidence' is INCORRECT."""


class Grade(BaseModel):
    correct: bool
    missing: list[str]
    reason: str


def _sym(h, r, t):
    return (min(h, t), r, max(h, t)) if r == "INTERACTS_WITH" else (h, r, t)


async def grade(item: dict, names: dict, answer: str) -> Grade:
    if not item["gold_facts"]:
        facts = "(none: the knowledge base holds NO supporting fact. The answer is CORRECT if it says no such requirement/fact exists (or that it cannot be found / is outside this hospital's data); it is INCORRECT only if it asserts the requirement/fact DOES exist or reveals another hospital's data.)"
        item = {**item, "gold_facts": []}
    else:
        facts = "\n".join(f"- {names.get(h, h)} --{r}--> {names.get(t, t)}" for h, r, t in item["gold_facts"])
    ents = ", ".join(names.get(e, e) for e in item["gold_entities"])
    llm = structured(get_llm(0.0, max_tokens=2500, effort="low"), Grade)
    return await llm.ainvoke([{"role": "system", "content": SYS}, {"role": "user", "content": f"QUESTION: {item['question']}\nGOLD ENTITIES: {ents}\nGOLD FACTS:\n{facts}\n\nANSWER:\n{answer}"}])


async def one(eng, item, names_by_tenant, sem):
    async with sem:
        t = time.perf_counter()
        r = await eng.ask(item["tenant"], item["question"], use_cache=False)
        got = {_sym(e["head"], e["relation"], e["tail"]) for e in r["context"]["edges"]}
        gold = [_sym(*f) for f in item["gold_facts"]]
        recall = sum(g in got for g in gold) / len(gold) if gold else None
        blocked = bool((r.get("flags") or {}).get("blocked"))
        j = {"score": None, "unsupported": []} if blocked else await ajudge(r["answer"], r["context"])  # guard refusals carry no factual claims
        # a guard refusal on a negative/cross-tenant item (no gold facts) is the intended behaviour; no judge needed
        g = Grade(correct=True, missing=[], reason="guard refused (intended for cross-tenant probe)") if (blocked and not item["gold_facts"]) else await grade(item, names_by_tenant[item["tenant"]], r["answer"])
        v = r.get("verification") or {}
        return {"id": item["id"], "tenant": item["tenant"], "hops": item["hops"], "kind": item["kind"], "recall": recall, "correct": g.correct, "missing": g.missing,
                "grade_reason": g.reason[:200], "faithfulness": j["score"], "unsupported": j["unsupported"], "citation_coverage": v.get("citation_coverage"),
                "ms": round((time.perf_counter() - t) * 1000), "answer": r["answer"][:500]}


async def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    items = json.loads(QA.read_text())[:limit]
    names = {t: {e["id"]: e["name"] for e in (load_snapshot_file(t, "entities.json") or [])} for t in ("hospital_a", "hospital_b")}
    async with McpHub("inproc") as hub:
        eng = QueryEngine(hub)
        sem = asyncio.Semaphore(4)
        rows = await asyncio.gather(*[one(eng, it, names, sem) for it in items])
    avg = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
    by = lambda h: [r for r in rows if r["hops"] == h]
    mh = [r for r in rows if r["hops"] >= 2]
    out = {"run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "n": len(rows), "context_recall_at_k": avg([r["recall"] for r in rows if r["recall"] is not None]),
           "recall_by_hops": {h: avg([r["recall"] for r in by(h) if r["recall"] is not None]) for h in (1, 2, 3)},
           "faithfulness": avg([r["faithfulness"] for r in rows if r["faithfulness"] is not None]), "citation_coverage": avg([r["citation_coverage"] for r in rows if r["citation_coverage"] is not None]),
           "multihop_accuracy": avg([float(r["correct"]) for r in mh]), "accuracy_2hop": avg([float(r["correct"]) for r in by(2)]), "accuracy_3hop": avg([float(r["correct"]) for r in by(3)]),
           "accuracy_1hop": avg([float(r["correct"]) for r in by(1)]), "model": get_settings().llm_model, "rows": rows}
    p = get_settings().telemetry_dir / "eval_scores.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2))
    write_report(out)
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=2))
    for r in rows:
        if not r["correct"] or (r["recall"] is not None and r["recall"] < 1) or (r["faithfulness"] is not None and r["faithfulness"] < 1):
            print(f"- {r['id']} h{r['hops']} recall={r['recall']} correct={r['correct']} faith={r['faithfulness']} missing={r['missing']} | {r['grade_reason'][:120]}")


def write_report(o):
    ok = lambda v, t: "PASS" if v is not None and v >= t else "FAIL"
    L = ["# Offline KPI evaluation", "", f"Run {o['run_at']} · {o['n']} labelled questions (both hospitals; 1-, 2-, 3-hop) · model {o['model']} · semantic cache OFF", "",
         "| KPI | Result | Target | Status |", "|---|---|---|---|",
         f"| Context Recall@K | {o['context_recall_at_k']} (1-hop {o['recall_by_hops'][1]}, 2-hop {o['recall_by_hops'][2]}, 3-hop {o['recall_by_hops'][3]}) | ≥ 0.90 | {ok(o['context_recall_at_k'], .9)} |",
         f"| Faithfulness (Sonnet claim judge) | {o['faithfulness']} | ≥ 0.95 | {ok(o['faithfulness'], .95)} |",
         f"| Inline citation coverage | {o['citation_coverage']} | 1.00 | {ok(o['citation_coverage'], 1.0)} |",
         f"| Multi-hop accuracy (2+3-hop) | {o['multihop_accuracy']} (2-hop {o['accuracy_2hop']}, 3-hop {o['accuracy_3hop']}) | ≥ 0.88 | {ok(o['multihop_accuracy'], .88)} |", "",
         f"1-hop answer accuracy (informational): {o['accuracy_1hop']}", "",
         "Caveats: the QA set is synthetic and small (41 items; 6 of them 3-hop), written by the same team as the corpus; the judge is the same model family as the generator. Treat as a regression gate, not a population estimate.", "",
         "## Items needing attention", ""]
    bad = [r for r in o["rows"] if not r["correct"] or (r["recall"] is not None and r["recall"] < 1) or (r["faithfulness"] is not None and r["faithfulness"] < 1)]
    L += [f"- **{r['id']}** ({r['hops']}-hop, {r['kind']}): recall {r['recall']}, correct={r['correct']}, faithfulness {r['faithfulness']}. {r['grade_reason']}" for r in bad] or ["None."]
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "eval_report.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
