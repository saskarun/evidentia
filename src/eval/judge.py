"""LLM-as-judge faithfulness (Sonnet): every claim in the answer must be entailed by the evidence."""
from __future__ import annotations

from pydantic import BaseModel

from src.llm import get_llm, structured

SYSTEM = """You are a strict clinical-compliance auditor. Given EVIDENCE (knowledge-graph triples and source passages) and an ANSWER,
list every distinct factual claim in the ANSWER and decide if the EVIDENCE alone fully supports it.
A claim is unsupported if it adds any fact, number, entity or relationship not stated in the evidence, or contradicts it.
Ignore citation tags and formatting. Refusals and statements about what cannot be provided are not factual claims."""


class ClaimJudgement(BaseModel):
    claim: str
    supported: bool
    reason: str


class Judgement(BaseModel):
    claims: list[ClaimJudgement]


def evidence_text(ctx: dict) -> str:
    from src.tools.retriever import render_context

    return render_context({"edges": list(ctx.get("edges", [])), "nodes": ctx.get("nodes", {}), "chunks": ctx.get("chunks", {})})


async def ajudge(answer: str, ctx: dict) -> dict:
    llm = structured(get_llm(0.0, max_tokens=4000, effort="low"), Judgement)
    j: Judgement = await llm.ainvoke([{"role": "system", "content": SYSTEM},
                                      {"role": "user", "content": f"EVIDENCE:\n{evidence_text(ctx)}\n\nANSWER:\n{answer}"}])
    n = len(j.claims)
    bad = [c for c in j.claims if not c.supported]
    return {"score": (n - len(bad)) / n if n else 1.0, "n_claims": n, "unsupported": [c.model_dump() for c in bad]}
