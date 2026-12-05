"""Ingestion StateGraph (spec steps 1-6):

load -> chunk -> extract -> validate --(problems, attempts left)--> extract   (cyclic retry)
                                     \\--> build_graph -> embed_index -> persist
"""
from __future__ import annotations

import time
from collections import defaultdict
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from src.config import TENANTS, get_settings
from src.corpus import seed
from src.indexing import communities as comm
from src.indexing.graph_store import GraphStore
from src.indexing.vector_store import VectorStore
from src.ingestion import extractor
from src.ingestion.chunker import chunk_document
from src.ingestion.loaders import load_tenant_documents
from src.ingestion.models import Chunk, Document, Triple
from src.ingestion.resolver import get_resolver
from src.storage.snapshots import write_snapshot

MAX_ATTEMPTS = 2

REL_WEIGHT = {
    "CONTRAINDICATED_IN": 1.0, "INTERACTS_WITH": 0.95, "INHIBITS": 0.9, "INDUCES": 0.9, "DOSE_ADJUST": 0.9,
    "REQUIRES_PRIOR_AUTH": 0.9, "METABOLIZED_BY": 0.85, "CLEARED_BY": 0.85, "TRIGGERS_REVIEW": 0.85,
    "POLICY_REQUIRES": 0.85, "ADJUSTS_FOR": 0.8, "REVIEWED_UNDER": 0.8, "INDICATED_FOR": 0.7, "ON_TIER": 0.5,
    "GOVERNED_BY": 0.4,
}


class IngestState(TypedDict, total=False):
    tenant: str
    docs: list[Document]
    chunks: list[Chunk]
    pending: list[str]
    feedback: dict[str, str]
    attempts: int
    raw: dict[str, list[dict]]
    valid: dict[str, list[Triple]]
    problems: dict[str, list[str]]
    entities: list[dict]
    edges: list[dict]
    communities: list[dict]
    stats: dict
    timings: dict


def _tick(state, name, t0):
    tm = dict(state.get("timings", {}))
    tm[name] = round(time.perf_counter() - t0, 2)
    return tm


def load(state: IngestState):
    t0 = time.perf_counter()
    docs = load_tenant_documents(state["tenant"])
    return {"docs": docs, "attempts": 0, "feedback": {}, "raw": {}, "valid": {}, "problems": {}, "timings": _tick(state, "load", t0)}


def chunk(state: IngestState):
    t0 = time.perf_counter()
    chunks = [c for d in state["docs"] for c in chunk_document(d)]
    return {"chunks": chunks, "pending": [c.chunk_id for c in chunks], "timings": _tick(state, "chunk", t0)}


def extract(state: IngestState):
    t0 = time.perf_counter()
    by_id = {c.chunk_id: c for c in state["chunks"]}
    todo = [by_id[i] for i in state["pending"]]
    raw = dict(state["raw"])
    raw.update(extractor.extract_chunks(todo, state["feedback"]))
    return {"raw": raw, "attempts": state["attempts"] + 1, "timings": _tick(state, f"extract_{state['attempts'] + 1}", t0)}


def validate(state: IngestState):
    by_id = {c.chunk_id: c for c in state["chunks"]}
    valid, problems, feedback, pending = dict(state["valid"]), {}, {}, []
    for cid in state["pending"]:
        ok, probs = extractor.validate(by_id[cid], state["raw"][cid])
        valid[cid] = ok
        if probs:
            problems[cid] = probs
            feedback[cid] = "; ".join(probs[:4])
            pending.append(cid)
    return {"valid": valid, "problems": problems, "feedback": feedback, "pending": pending}


def after_validate(state: IngestState) -> str:
    return "extract" if state["pending"] and state["attempts"] < MAX_ATTEMPTS else "build_graph"


def build_graph(state: IngestState):
    t0 = time.perf_counter()
    tenant = state["tenant"]
    res = get_resolver()
    triples = [t for ts in state["valid"].values() for t in ts]
    # merge duplicate triples; support = number of distinct chunks asserting the same fact
    merged: dict[tuple, dict] = {}
    for t in triples:
        k = (t.head, t.relation, t.tail)
        m = merged.setdefault(k, dict(head=t.head, relation=t.relation, tail=t.tail, provenance=[], doc_ids=set()))
        if t.provenance not in m["provenance"]:
            m["provenance"].append(t.provenance)
        m["doc_ids"].add(t.doc_id)
    edges = []
    for m in merged.values():
        support = len(m["provenance"])
        w = REL_WEIGHT.get(m["relation"], 0.5) * min(1.3, 1 + 0.1 * (support - 1))
        edges.append({**m, "doc_ids": sorted(m["doc_ids"]), "support": support, "weight": round(w, 4)})
    ent_ids = {e["head"] for e in edges} | {e["tail"] for e in edges} | {i for c in state["chunks"] for i in c.entity_ids}
    entities = [dict(res.entities[i]) for i in sorted(ent_ids)]
    g = comm.build_nx(entities, edges)
    cen = comm.centrality(g)
    for e in entities:
        e["centrality"] = cen.get(e["id"], 0.0)
    # hierarchical communities (fine -> coarse), each summarised by the LLM
    levels = comm.detect(g)
    communities = []
    by_ent = {e["id"]: e for e in entities}
    from concurrent.futures import ThreadPoolExecutor

    jobs = [(lvl, i, sorted(members)) for lvl, part in enumerate(levels) for i, members in enumerate(part)]

    def work(job):
        lvl, i, members = job
        mem = [by_ent[m] for m in members]
        s = comm.summarise(mem, edges)
        prov = sorted({p for e in edges if e["head"] in members and e["tail"] in members for p in e["provenance"]})[:20]
        return dict(id=f"{tenant}:comm:L{lvl}:{i}", level=lvl, title=s.title, summary=s.summary, members=members, provenance=prov)

    with ThreadPoolExecutor(4) as ex:
        communities = list(ex.map(work, jobs))
    return {"entities": entities, "edges": edges, "communities": communities, "timings": _tick(state, "build_graph", t0)}


def _entity_text(e: dict, edges: list[dict], names: dict[str, str]) -> str:
    rel = sorted((x for x in edges if e["id"] in (x["head"], x["tail"])), key=lambda x: -x["weight"])[:8]
    facts = "; ".join(f"{names[x['head']]} {x['relation'].lower().replace('_', ' ')} {names[x['tail']]}" for x in rel)
    codes = ", ".join(f"{k} {e[k]}" for k in ("icd10", "rxnorm") if e.get(k))
    return (f"{e['name']} ({e['type']}). {e['description']} Also known as: {', '.join(e['aliases']) or 'n/a'}. "
            f"{('Codes: ' + codes + '. ') if codes else ''}Key relations: {facts}.")


def embed_index(state: IngestState):
    t0 = time.perf_counter()
    tenant = state["tenant"]
    vs = VectorStore()
    vs.reset_tenant(tenant)
    names = {e["id"]: e["name"] for e in state["entities"]}
    ents = state["entities"]
    vs.add("entity", tenant, [f"{tenant}:{e['id']}" for e in ents], [_entity_text(e, state["edges"], names) for e in ents],
           [dict(entity_id=e["id"], name=e["name"], type=e["type"]) for e in ents])
    cs = state["communities"]
    vs.add("community", tenant, [c["id"] for c in cs], [f"{c['title']}. {c['summary']}" for c in cs],
           [dict(level_idx=c["level"], title=c["title"], members=",".join(c["members"])) for c in cs])
    ch = state["chunks"]
    vs.add("chunk", tenant, [c.chunk_id for c in ch], [c.text for c in ch],
           [dict(doc_id=c.doc_id, section=c.section_path, entity_ids=",".join(c.entity_ids), bge_tokens=c.bge_tokens) for c in ch])
    return {"timings": _tick(state, "embed_index", t0)}


def persist(state: IngestState):
    t0 = time.perf_counter()
    tenant = state["tenant"]
    gs = GraphStore(tenant, reset=True)
    gs.add_entities(state["entities"])
    valid_ids = {e["id"] for e in state["entities"]}
    gs.add_chunks(state["chunks"], valid_ids)
    gs.add_edges(state["edges"])
    counts = gs.counts()
    # --- self-check vs. ground-truth facts of the seed knowledge base
    def canon(h, r, t):  # INTERACTS_WITH is symmetric
        return (min(h, t), r, max(h, t)) if r == "INTERACTS_WITH" else (h, r, t)

    truth = {canon(h, r, t) for h, r, t, *_ in seed.facts_for(tenant)}
    got = {canon(e["head"], e["relation"], e["tail"]) for e in state["edges"]}
    stats = {
        "tenant": tenant, "documents": len(state["docs"]), "chunks": len(state["chunks"]),
        "max_chunk_tokens": max(c.token_count for c in state["chunks"]), "max_chunk_bge_tokens": max(c.bge_tokens for c in state["chunks"]),
        "graph": counts, "communities": len(state["communities"]),
        "extraction_attempts": state["attempts"], "chunks_with_problems": len(state["problems"]),
        "triple_recall_vs_seed": round(len(truth & got) / len(truth), 4), "triple_precision_vs_seed": round(len(truth & got) / max(1, len(got)), 4),
        "missing_facts": sorted(map(list, truth - got))[:15], "extra_facts": sorted(map(list, got - truth))[:15],
        "point_read_ms": round(gs.point_read_ms(state["entities"][0]["id"]), 3), "timings_s": state["timings"],
    }
    payload = {"entities.json": state["entities"], "triples.jsonl": state["edges"], "chunks.jsonl": [c.to_dict() for c in state["chunks"]],
               "communities.json": state["communities"], "docs.json": [dict(doc_id=d.doc_id, title=d.title, kind=d.kind, source=d.source_path) for d in state["docs"]]}
    write_snapshot(tenant, payload, {"stats": stats})
    return {"stats": stats, "timings": _tick(state, "persist", t0)}


def build_ingestion_graph():
    g = StateGraph(IngestState)
    for n, f in [("load", load), ("chunk", chunk), ("extract", extract), ("validate", validate), ("build_graph", build_graph),
                 ("embed_index", embed_index), ("persist", persist)]:
        g.add_node(n, f)
    g.add_edge(START, "load")
    g.add_edge("load", "chunk")
    g.add_edge("chunk", "extract")
    g.add_edge("extract", "validate")
    g.add_conditional_edges("validate", after_validate, {"extract": "extract", "build_graph": "build_graph"})
    g.add_edge("build_graph", "embed_index")
    g.add_edge("embed_index", "persist")
    g.add_edge("persist", END)
    return g.compile()


def ingest_tenant(tenant: str) -> dict:
    return build_ingestion_graph().invoke({"tenant": tenant}, {"recursion_limit": 30})["stats"]
