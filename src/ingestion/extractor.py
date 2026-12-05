"""Step 1 (triple extraction): Sonnet extracts {head, relation, tail, provenance=Chunk_ID} triples
at extraction temperature (0.1). Output is schema-constrained, then validated against the relation
schema and canonically resolved. Results are cached on disk (keyed by chunk text + prompt version)."""
from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel

from src.config import get_settings
from src.corpus import seed
from src.ingestion.models import Chunk, Triple
from src.ingestion.resolver import get_resolver
from src.llm import get_llm, structured

PROMPT_VERSION = "v1"
Relation = Literal[tuple(seed.RELATIONS)]  # type: ignore[valid-type]

RELATION_DOC = {
    "INDICATED_FOR": "Drug -> Condition: the drug is indicated for the condition",
    "CONTRAINDICATED_IN": "Drug -> Condition: the drug is contraindicated in patients with the condition",
    "METABOLIZED_BY": "Drug -> Enzyme: the drug is metabolized by the enzyme",
    "CLEARED_BY": "Drug -> Enzyme: the drug is cleared via the transporter",
    "INHIBITS": "Drug -> Enzyme: the drug inhibits the enzyme/transporter",
    "INDUCES": "Drug -> Enzyme: the drug induces the enzyme",
    "INTERACTS_WITH": "Drug -> Drug: direct clinically relevant interaction",
    "DOSE_ADJUST": "Drug -> Outcome: dose adjustment outcome that applies to the drug",
    "ADJUSTS_FOR": "Outcome -> Condition or Enzyme: the dose adjustment applies for that condition/enzyme",
    "REVIEWED_UNDER": "Outcome -> Policy: the adjustment is reviewed under the policy",
    "REQUIRES_PRIOR_AUTH": "Drug -> Policy: the drug requires prior authorization under the policy",
    "POLICY_REQUIRES": "Policy -> Requirement: the policy requires the documentation item",
    "TRIGGERS_REVIEW": "Enzyme -> Policy: an inhibitor/inducer of the enzyme with a substrate triggers the policy",
    "ON_TIER": "Drug -> Tier: the drug is placed on the formulary tier",
    "GOVERNED_BY": "Policy/Rule -> Rule/Regulation: governed by",
}

# relation -> (allowed head types, allowed tail types), derived from the seed schema
RELATION_SCHEMA: dict[str, tuple[set[str], set[str]]] = {}
for _h, _r, _t, *_ in seed.F:
    hs, ts = RELATION_SCHEMA.setdefault(_r, (set(), set()))
    hs.add(seed.E[_h]["type"])
    ts.add(seed.E[_t]["type"])

SYSTEM = f"""You extract knowledge-graph triples from clinical and regulatory text for a healthcare Graph RAG system.
Return ONLY facts explicitly stated in the passage. Use entity names exactly as they appear in the text
(brand names, generic names, ICD-10 codes and abbreviations are fine; they are normalised later).
Relations (use exactly these labels):
""" + "\n".join(f"- {k}: {v}" for k, v in RELATION_DOC.items()) + """

Rules:
- One triple per stated fact; every row of a table yields its own triples.
- Respect the direction shown in the relation description.
- Do not invent entities, do not infer facts that are not written, do not output patient data.
- `evidence` is a short verbatim quote (max 25 words) from the passage supporting the triple."""


class RawTriple(BaseModel):
    head: str
    relation: Relation  # type: ignore[valid-type]
    tail: str
    evidence: str


class Extraction(BaseModel):
    triples: list[RawTriple]


def _cache_path(chunk: Chunk, feedback: str):
    s = get_settings()
    h = hashlib.sha256(f"{PROMPT_VERSION}|{s.llm_model}|{s.extraction_temperature}|{feedback}|{chunk.text}".encode()).hexdigest()[:24]
    return s.cache_dir / "extract" / f"{h}.json"


def extract_chunk(chunk: Chunk, feedback: str = "") -> list[dict]:
    p = _cache_path(chunk, feedback)
    if p.exists():
        return json.loads(p.read_text())
    llm = structured(get_llm(get_settings().extraction_temperature, max_tokens=4000), Extraction)
    user = f"Section: {chunk.section_path}\n\nPassage:\n{chunk.text}"
    if feedback:
        user += f"\n\nYour previous attempt had problems; fix them: {feedback}"
    res: Extraction = llm.invoke([{"role": "system", "content": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]},
                                  {"role": "user", "content": user}])
    out = [t.model_dump() for t in res.triples]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out))
    return out


def extract_chunks(chunks: list[Chunk], feedback: dict[str, str] | None = None, workers: int = 6) -> dict[str, list[dict]]:
    feedback = feedback or {}
    with ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(lambda c: extract_chunk(c, feedback.get(c.chunk_id, "")), chunks))
    return {c.chunk_id: r for c, r in zip(chunks, results)}


def validate(chunk: Chunk, raw: list[dict]) -> tuple[list[Triple], list[str]]:
    """Resolve to canonical ids and check relation/type constraints. Returns (valid, problems)."""
    res = get_resolver()
    ok, problems = [], []
    for t in raw:
        h, tl = res.resolve(t["head"]), res.resolve(t["tail"])
        if not h or not tl:
            problems.append(f"unresolvable entity in ({t['head']} {t['relation']} {t['tail']})")
            continue
        if h == tl:
            continue
        hs, ts = RELATION_SCHEMA[t["relation"]]
        if seed.E[h]["type"] not in hs or seed.E[tl]["type"] not in ts:
            problems.append(f"{t['relation']} cannot link {seed.E[h]['type']} to {seed.E[tl]['type']} ({t['head']} -> {t['tail']})")
            continue
        ok.append(Triple(head=h, relation=t["relation"], tail=tl, provenance=chunk.chunk_id, doc_id=chunk.doc_id,
                         tenant=chunk.tenant, evidence=t.get("evidence", "")[:200]))
    return ok, problems
