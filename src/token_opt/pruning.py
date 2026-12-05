"""Token optimisation mechanism 1: subgraph pruning + top-K edge filtering.

For every seed entity keep only the top-K (default 15) highest-scoring triples reachable within
the hop radius (score = edge weight x hop decay; a seed's direct 1-hop edges always rank ahead of deeper ones), drop duplicates (same triple, or symmetric
INTERACTS_WITH pairs), then take the union. Everything pruned is counted so the exact token
reduction against the unpruned baseline can be reported."""
from __future__ import annotations

import hashlib

from src.ingestion.tokenizer import count_tokens

HOP_DECAY = 0.85


def edge_id(tenant: str, head: str, rel: str, tail: str) -> str:
    return "E-" + hashlib.sha1(f"{tenant}|{head}|{rel}|{tail}".encode()).hexdigest()[:8]


def score(edge: dict, seed: str) -> float:
    return edge["weight"] * (HOP_DECAY ** (edge["seeds"][seed] - 1))


def dedupe(edges: list[dict]) -> list[dict]:
    seen, out = set(), []
    for e in edges:
        k = (min(e["head"], e["tail"]), e["relation"], max(e["head"], e["tail"])) if e["relation"] == "INTERACTS_WITH" else (e["head"], e["relation"], e["tail"])
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def prune(edges: list[dict], seeds: list[str], top_k: int) -> list[dict]:
    kept: dict[tuple, dict] = {}
    for s in seeds:
        mine = sorted((e for e in edges if s in e["seeds"]), key=lambda e: (e["seeds"][s] > 1, -score(e, s), e["head"], e["tail"]))
        for e in dedupe(mine)[:top_k]:
            kept.setdefault((e["head"], e["relation"], e["tail"]), e)
    return dedupe(sorted(kept.values(), key=lambda e: -e["weight"]))


def triple_line(e: dict, nodes: dict, eid: str) -> str:
    """One evidence line, led by the exact citation tag the model must copy."""
    h, t = nodes.get(e["head"], {}), nodes.get(e["tail"], {})
    doc = (e.get("doc_ids") or ["n/a"])[0]
    return f"[Source: {doc} | {eid}] {h.get('name', e['head'])} ({e['head']}) --{e['relation']}--> {t.get('name', e['tail'])} ({e['tail']})"


def baseline_tokens(edges: list[dict], nodes: dict, tenant: str, chunk_tokens: dict[str, int]) -> int:
    """Tokens a naive Graph RAG would inject: every retrieved triple plus every supporting chunk."""
    lines = sum(count_tokens(triple_line(e, nodes, edge_id(tenant, e["head"], e["relation"], e["tail"]))) for e in edges)
    prov = {p for e in edges for p in e.get("provenance", [])}
    return lines + sum(chunk_tokens.get(p, 0) for p in prov)
