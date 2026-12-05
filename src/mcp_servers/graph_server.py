"""mcp-graph-store: Cypher / subgraph traversal over the per-tenant Kuzu property graph
(the local counterpart of the spec's graph-database connector).
Every tool takes `tenant` (injected by the host application, never by the model).
Run: python -m src.mcp_servers.graph_server  (stdio)"""
from __future__ import annotations

from functools import lru_cache

from mcp.server.fastmcp import FastMCP

from src.config import TENANTS
from src.indexing.graph_store import GraphStore
from src.token_opt.pruning import edge_id

NAME = "mcp-graph-store"


@lru_cache(maxsize=8)
def _store(tenant: str) -> GraphStore:
    if tenant not in TENANTS:
        raise ValueError(f"unknown tenant {tenant!r}")
    return GraphStore(tenant, read_only=True)


def get_entity(tenant: str, entity_id: str) -> dict:
    """Entity node with codes and aliases."""
    return {"entity": _store(tenant).get_entity(entity_id)}


def get_entities(tenant: str, entity_ids: list[str]) -> dict:
    """Batch lookup of entity name/type/description/centrality."""
    return {"entities": _store(tenant).get_entities(list(entity_ids)[:50])}


def get_neighbors(tenant: str, entity_id: str, limit: int = 50) -> dict:
    """Typed edges incident to an entity (both directions)."""
    edges = sorted(_store(tenant).edges_of([entity_id]), key=lambda e: -e["weight"])[:limit]
    return {"edges": [{**e, "edge_id": edge_id(tenant, e["head"], e["relation"], e["tail"])} for e in edges]}


def traverse_subgraph(tenant: str, seed_entities: list[str], max_hops: int = 2) -> dict:
    """1-3 hop traversal from the seed entities. Returns nodes, edges (with per-seed hop distance and
    edge ids) and the token counts of all supporting chunks (used for the token-savings baseline)."""
    max_hops = max(1, min(3, int(max_hops)))
    g = _store(tenant)
    sub = g.traverse(list(seed_entities)[:8], max_hops)
    for e in sub["edges"]:
        e["edge_id"] = edge_id(tenant, e["head"], e["relation"], e["tail"])
    prov = sorted({p for e in sub["edges"] for p in e["provenance"]})
    return {**sub, "chunk_tokens": g.chunk_tokens(prov), "max_hops": max_hops}


def get_chunks(tenant: str, chunk_ids: list[str]) -> dict:
    """Supporting source passages by chunk id."""
    return {"chunks": _store(tenant).get_chunks(list(chunk_ids)[:20])}


def run_cypher(tenant: str, query: str, limit: int = 100) -> dict:
    """Read-only Cypher against the tenant graph (schema: Entity, Chunk, REL, MENTIONS)."""
    try:
        return {"rows": _store(tenant).cypher(query, limit=limit)}
    except PermissionError as e:
        return {"error": str(e)}


TOOLS = [get_entity, get_entities, get_neighbors, traverse_subgraph, get_chunks, run_cypher]


def build() -> FastMCP:
    mcp = FastMCP(NAME, log_level="WARNING")
    for t in TOOLS:
        mcp.tool()(t)
    return mcp


if __name__ == "__main__":
    build().run(transport="stdio")
