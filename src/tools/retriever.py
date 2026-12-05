"""multi_hop_subgraph_retriever: LangChain tool that traverses the tenant graph through the
mcp-graph-store MCP server, prunes to top-K edges per seed, attaches supporting passages and
reports the exact token savings versus an unpruned baseline."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from src.config import get_settings
from src.ingestion.tokenizer import count_tokens
from src.token_opt.pruning import baseline_tokens, edge_id, prune, triple_line
from src.token_opt.semantic_cache import SubgraphCache

MAX_CHUNKS = 3


def render_context(ctx: dict) -> str:
    lines = ["## Verified knowledge-graph triples (each line starts with its citation tag; copy the tag exactly)"]
    nodes = ctx["nodes"]
    for e in ctx["edges"]:
        lines.append(triple_line(e, nodes, e["edge_id"]))
    lines.append("\n## Source passages (each starts with its citation tag)")
    for c in ctx["chunks"].values():
        lines.append(f"[Source: {c['doc_id']} | {c['chunk_id']}]\n{c['text']}\n")
    if ctx.get("community"):
        lines.append("## Theme-level community summary\n" + ctx["community"])
    return "\n".join(lines)


async def retrieve(hub, tenant: str, seeds: list[str], max_hops: int, top_k: int, use_cache: bool = True) -> dict:
    cache = SubgraphCache()
    if use_cache:
        hit = cache.get(tenant, seeds, max_hops, top_k)
        if hit:
            hit["stats"]["subgraph_cache_hit"] = True
            return hit
    t0 = time.perf_counter()
    sub = await hub.call("graph", "traverse_subgraph", tenant=tenant, seed_entities=seeds, max_hops=max_hops)
    trav_ms = (time.perf_counter() - t0) * 1000
    edges, nodes = sub["edges"], sub["nodes"]
    for e in edges:
        e["seeds"] = {k: int(v) for k, v in e["seeds"].items()}
    base = baseline_tokens(edges, nodes, tenant, sub["chunk_tokens"])
    kept = prune(edges, [s for s in seeds if any(s in e["seeds"] for e in edges)], top_k)
    for e in kept:
        e["edge_id"] = e.get("edge_id") or edge_id(tenant, e["head"], e["relation"], e["tail"])
    order: list[str] = []
    for e in kept:
        for p in e["provenance"]:
            if p not in order:
                order.append(p)
    chunks_res = (await hub.call("graph", "get_chunks", tenant=tenant, chunk_ids=order[:MAX_CHUNKS]))["chunks"] if order else []
    chunks = {c["chunk_id"]: c for c in chunks_res}
    ctx = {"seeds": seeds, "max_hops": max_hops, "edges": kept, "nodes": {k: nodes[k] for k in nodes if any(k in (e["head"], e["tail"]) for e in kept)},
           "chunks": chunks}
    sent = count_tokens(render_context(ctx))
    ctx["stats"] = {"unpruned_edges": len(edges), "kept_edges": len(kept), "baseline_tokens": base, "context_tokens": sent,
                    "pruning_saved_tokens": max(0, base - sent), "pruning_saved_pct": round(100 * max(0, base - sent) / base, 2) if base else 0.0,
                    "traversal_ms": round(trav_ms, 2), "subgraph_cache_hit": False}
    if use_cache:
        cache.put(tenant, seeds, max_hops, top_k, ctx)
    return ctx


@tool
async def multi_hop_subgraph_retriever(seed_entities: list[str], max_hops: int, config: RunnableConfig) -> dict:
    """Traverse the knowledge graph 1-3 hops from canonical seed entity ids (e.g. DRUG:abemaciclib) and
    return the pruned top-K triples per seed, their supporting passages and token-savings statistics.
    Tenant isolation is enforced from trusted run configuration, not from model input."""
    cfg = config["configurable"]
    s = get_settings()
    return await retrieve(cfg["hub"], cfg["tenant"], seed_entities, max_hops, s.top_k_edges, cfg.get("use_subgraph_cache", True))
