"""mcp-clinical-terminology: ICD-10 / RxNorm code lookup and drug-name normalisation.
Run: python -m src.mcp_servers.terminology_server  (stdio)"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from src.ingestion.resolver import get_resolver

NAME = "mcp-clinical-terminology"


def _slim(e: dict) -> dict:
    return {k: e.get(k) for k in ("id", "name", "type", "icd10", "rxnorm", "aliases", "score") if k in e}


def lookup_code(code: str) -> dict:
    """Look up an ICD-10 or (synthetic) RxNorm code and return the canonical entity."""
    r = get_resolver()
    eid = r.alias_to_id.get(code.strip().lower())
    return {"found": bool(eid), "entity": _slim(r.entities[eid]) if eid else None}


def normalize_drug(name: str) -> dict:
    """Normalise a brand / generic / abbreviation to the canonical drug node id."""
    r = get_resolver()
    eid = r.resolve(name)
    ent = r.entities.get(eid) if eid else None
    return {"input": name, "canonical_id": eid, "entity": _slim(ent) if ent else None}


def search_terms(query: str, limit: int = 5) -> dict:
    """Fuzzy search over names, aliases and codes."""
    return {"results": [_slim(e) for e in get_resolver().lookup(query, limit)]}


def find_entities(text: str) -> dict:
    """Entity linking: canonical ids of every known entity mentioned in free text."""
    r = get_resolver()
    return {"entities": [_slim(r.entities[i]) for i in r.find_mentions(text)]}


TOOLS = [lookup_code, normalize_drug, search_terms, find_entities]


def build() -> FastMCP:
    mcp = FastMCP(NAME, log_level="WARNING")
    for t in TOOLS:
        mcp.tool()(t)
    return mcp


if __name__ == "__main__":
    build().run(transport="stdio")
