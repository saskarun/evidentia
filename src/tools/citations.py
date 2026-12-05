"""citation_verifier: deterministic, low-latency grounding check run inline on every answer.

For each claim (a sentence or run of sentences ending in citations; bullets; table rows) it checks that
  1. it carries at least one `[Source: Doc_ID | Node/Edge_ID]` citation,
  2. every citation resolves to something in the retrieved context (and the Doc_ID matches),
  3. every entity the claim names is covered by the cited sources, the user's question, or an
     earlier fully-cited claim of the same answer,
  4. every number / code in the claim appears in the cited evidence.
`repair()` fixes the common failure where a summary sentence is uncited but fully covered by sources
cited elsewhere in the answer, by appending those exact tags (no new facts are introduced).
The LLM-judge faithfulness score (offline, Observability agent) complements this inline check."""
from __future__ import annotations

import re

from langchain_core.tools import tool

from src.ingestion.resolver import get_resolver

CITE = re.compile(r"\[Source:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]")
NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w])")
SENTINEL = "INSUFFICIENT_EVIDENCE"


def _sentences(line: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])(?<!\bvs\.)(?<!\be\.g\.)\s+(?=[A-Z*\[])", line)
    return [p for p in (x.strip() for x in parts) if p]


def split_claims(answer: str) -> list[str]:
    """Claim groups: uncited sentences attach to the next citation that follows them (the model cites at the
    end of a run of sentences); sentences after the last citation of a line form an uncited group."""
    claims: list[str] = []
    for line in answer.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or set(s) <= set("|-: ") or s.startswith(">"):
            continue
        if not s.startswith("|"):
            s = re.sub(r"^(?:[-*+]\s+|\d+[.)]\s+)", "", s)
        buf: list[str] = []
        for sent in _sentences(s):
            buf.append(sent)
            if CITE.search(sent):
                claims.append(" ".join(buf))
                buf = []
        if buf:
            claims.append(" ".join(buf))

    def is_claim(c: str) -> bool:
        if CITE.search(c):
            return True
        if re.fullmatch(r"\*\*[^*]+\*\*:?", c.strip()):  # bold-only label such as **Chain of links**
            return False
        return len(re.findall(r"[A-Za-z]{3,}", c)) >= 4

    return [c for c in claims if is_claim(c)]


def _resolve_source(ctx: dict, doc: str, ref: str):
    """-> (kind, obj, doc_ok) or None if the reference is not in the retrieved context."""
    if ref in ctx["edges"]:
        o = ctx["edges"][ref]
        return "edge", o, doc in o.get("doc_ids", [])
    if ref in ctx["chunks"]:
        o = ctx["chunks"][ref]
        return "chunk", o, doc == o["doc_id"]
    if ref in ctx["nodes"]:
        return "node", ctx["nodes"][ref], True
    return None


def _source_text(kind: str, obj: dict, ctx: dict) -> tuple[set[str], str]:
    ents, text = set(), ""
    if kind == "edge":
        ents |= {obj["head"], obj["tail"]}
        names = ctx["nodes"]
        text += f"{obj['head']} {obj['relation']} {obj['tail']} " + " ".join(
            ctx["chunks"][p]["text"] for p in obj.get("provenance", []) if p in ctx["chunks"])
        text += f" {names.get(obj['head'], {}).get('name', '')} {names.get(obj['tail'], {}).get('name', '')}"
    elif kind == "chunk":
        ents |= set(obj.get("entity_ids", []))
        text += obj["text"]
    else:
        ents.add(obj["id"])
        text += f"{obj.get('name', '')} {obj.get('description', '')}"
    return ents, text


def verify(answer: str, ctx: dict, question: str = "") -> dict:
    """ctx = {edges:{edge_id:{...}}, chunks:{chunk_id:{...}}, nodes:{node_id:{...}}}"""
    res = get_resolver()
    q_ents = set(res.find_mentions(question))
    claims = split_claims(answer)
    results, cited, supported = [], 0, 0
    established = set(q_ents)  # entities introduced by the question or by earlier fully-cited claims
    for c in claims:
        cites = CITE.findall(c)
        reasons, ents, text, valid = [], set(), "", 0
        for doc, ref in cites:
            doc, ref = doc.strip(), ref.strip()
            r = _resolve_source(ctx, doc, ref)
            if r is None:
                reasons.append(f"citation {ref} not in retrieved context")
                continue
            kind, obj, ok_doc = r
            if not ok_doc:
                reasons.append(f"doc {doc} does not match {ref}")
                continue
            valid += 1
            e, t = _source_text(kind, obj, ctx)
            ents |= e
            text += " " + t
        body = CITE.sub("", c)
        if cites:
            cited += 1
        if not valid:
            reasons.append("no valid citation")
        else:
            mentions = res.find_mentions(body)
            missing = [i for i in mentions if i not in ents and i not in established]
            missing = [i for i in missing if not any(a.lower() in text.lower() for a in [res.entities[i]["name"], *res.entities[i]["aliases"]])]
            if missing:
                reasons.append("entities not covered by cited sources: " + ", ".join(missing))
            plain = body
            for i in mentions:  # names/codes like DDI-06 or ICD-10 C50.911 are entities, not free numbers
                for nm_ in [res.entities[i]["name"], *res.entities[i]["aliases"], res.entities[i].get("icd10") or "", res.entities[i].get("rxnorm") or ""]:
                    if nm_:
                        plain = re.sub(re.escape(nm_), " ", plain, flags=re.I)
            bad_nums = [n for n in NUM.findall(plain) if n not in text and n not in question]
            if bad_nums:
                reasons.append("numbers not in cited evidence: " + ", ".join(bad_nums))
        ok = not reasons
        if ok:
            established |= ents
        supported += ok
        results.append({"claim": c, "supported": ok, "reasons": reasons})
    n = len(claims)
    return {
        "claims": results, "n_claims": n,
        "citation_coverage": (cited / n) if n else 1.0,
        "support_rate": (supported / n) if n else 1.0,
        "unsupported": [r for r in results if not r["supported"]],
    }


def repair(answer: str, ctx: dict, question: str = "") -> tuple[str, dict]:
    """Attach already-cited, covering sources to uncited summary claims. Returns (answer, verification)."""
    v = verify(answer, ctx, question)
    todo = [u for u in v["unsupported"] if u["reasons"] == ["no valid citation"]]
    if not todo:
        return answer, v
    res = get_resolver()
    q_ents = set(res.find_mentions(question))
    srcs = []
    for doc, ref in dict.fromkeys((d.strip(), r.strip()) for d, r in CITE.findall(answer)):
        r = _resolve_source(ctx, doc, ref)
        if r and r[2]:
            srcs.append((doc, ref, _source_text(r[0], r[1], ctx)[0]))
    fixed = answer
    for u in todo:
        need = {i for i in res.find_mentions(u["claim"]) if i not in q_ents}
        chosen = []
        while need:
            best = max(srcs, key=lambda s: len(need & s[2]), default=None)
            if not best or not (need & best[2]):
                break
            chosen.append(best)
            need -= best[2]
        if need or not chosen:
            continue
        tags = "".join(f"[Source: {d} | {r}]" for d, r, _ in chosen)
        fixed = fixed.replace(u["claim"], u["claim"].rstrip() + " " + tags, 1)
    return (fixed, verify(fixed, ctx, question)) if fixed != answer else (answer, v)


@tool
def citation_verifier(claim: str, subgraph_context: dict, question: str = "") -> dict:
    """Verify that every claim in `claim` (markdown answer text) is backed by valid inline
    [Source: Doc_ID | Node/Edge_ID] citations that resolve to `subgraph_context`
    ({edges, chunks, nodes}). Returns coverage, support rate and the unsupported claims."""
    return verify(claim, subgraph_context, question)
