"""Step 5/6: adjacency property graph in Kuzu (embedded, Cypher). One database directory per
tenant (partition key = hospital_tenant_id), so cross-tenant reads are structurally impossible."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

import kuzu

from src.config import get_settings
from src.ingestion.models import Chunk


class GraphStore:
    def __init__(self, tenant: str, reset: bool = False, read_only: bool = False):
        self.tenant = tenant
        path = get_settings().kuzu_dir / tenant
        if reset and path.exists():
            shutil.rmtree(path) if path.is_dir() else path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = kuzu.Database(str(path), read_only=read_only)  # read-only handles may be shared across processes
        self.conn = kuzu.Connection(self.db)
        if not read_only:
            self._init_schema()

    # ---------------- schema / load ----------------
    def _init_schema(self):
        have = {r[1] for r in self.conn.execute("CALL show_tables() RETURN *").get_all()}
        if "Entity" in have:
            return
        q = self.conn.execute
        q("CREATE NODE TABLE Entity(id STRING, name STRING, type STRING, description STRING, aliases STRING[], "
          "icd10 STRING, rxnorm STRING, centrality DOUBLE, PRIMARY KEY(id))")
        q("CREATE NODE TABLE Chunk(id STRING, doc_id STRING, section STRING, text STRING, token_count INT64, PRIMARY KEY(id))")
        q("CREATE REL TABLE REL(FROM Entity TO Entity, rel STRING, weight DOUBLE, support INT64, provenance STRING[], doc_ids STRING[])")
        q("CREATE REL TABLE MENTIONS(FROM Chunk TO Entity)")

    def add_entities(self, entities: list[dict]):
        for e in entities:
            self.conn.execute(
                "CREATE (:Entity {id:$id, name:$name, type:$type, description:$descr, aliases:$aliases, icd10:$icd10, rxnorm:$rx, centrality:$c})",
                {"id": e["id"], "name": e["name"], "type": e["type"], "descr": e.get("description", ""),
                 "aliases": e.get("aliases", []), "icd10": e.get("icd10") or "", "rx": e.get("rxnorm") or "",
                 "c": float(e.get("centrality", 0.0))})

    def add_chunks(self, chunks: list[Chunk], valid_entities: set[str]):
        for c in chunks:
            self.conn.execute("CREATE (:Chunk {id:$id, doc_id:$d, section:$s, text:$t, token_count:$n})",
                              {"id": c.chunk_id, "d": c.doc_id, "s": c.section_path, "t": c.text, "n": c.token_count})
            for eid in c.entity_ids:
                if eid in valid_entities:
                    self.conn.execute("MATCH (c:Chunk {id:$c}), (e:Entity {id:$e}) CREATE (c)-[:MENTIONS]->(e)",
                                      {"c": c.chunk_id, "e": eid})

    def add_edges(self, edges: list[dict]):
        for e in edges:
            self.conn.execute(
                "MATCH (a:Entity {id:$h}), (b:Entity {id:$t}) CREATE (a)-[:REL {rel:$r, weight:$w, support:$s, provenance:$p, doc_ids:$d}]->(b)",
                {"h": e["head"], "t": e["tail"], "r": e["relation"], "w": float(e["weight"]), "s": int(e["support"]),
                 "p": e["provenance"], "d": e["doc_ids"]})

    # ---------------- reads (all tenant-local by construction) ----------------
    def counts(self) -> dict:
        c = self.conn.execute
        return {"entities": c("MATCH (e:Entity) RETURN count(*)").get_next()[0],
                "edges": c("MATCH ()-[r:REL]->() RETURN count(*)").get_next()[0],
                "chunks": c("MATCH (c:Chunk) RETURN count(*)").get_next()[0],
                "mentions": c("MATCH ()-[m:MENTIONS]->() RETURN count(*)").get_next()[0]}

    def get_entity(self, eid: str) -> dict | None:
        r = self.conn.execute("MATCH (e:Entity {id:$i}) RETURN e.id, e.name, e.type, e.description, e.aliases, e.icd10, e.rxnorm, e.centrality", {"i": eid}).get_all()
        if not r:
            return None
        k = ["id", "name", "type", "description", "aliases", "icd10", "rxnorm", "centrality"]
        return dict(zip(k, r[0]))

    def all_entities(self) -> list[dict]:
        rows = self.conn.execute("MATCH (e:Entity) RETURN e.id, e.name, e.type, e.description, e.aliases, e.icd10, e.rxnorm, e.centrality").get_all()
        k = ["id", "name", "type", "description", "aliases", "icd10", "rxnorm", "centrality"]
        return [dict(zip(k, r)) for r in rows]

    def all_edges(self) -> list[dict]:
        rows = self.conn.execute("MATCH (a:Entity)-[r:REL]->(b:Entity) RETURN a.id, r.rel, b.id, r.weight, r.support, r.provenance, r.doc_ids").get_all()
        return [dict(head=a, relation=r, tail=b, weight=w, support=s, provenance=p, doc_ids=d) for a, r, b, w, s, p, d in rows]

    def edges_of(self, ids: list[str]) -> list[dict]:
        """Typed edges incident to any of the ids (both directions)."""
        out = []
        cols = "a.id, r.rel, b.id, r.weight, r.support, r.provenance, r.doc_ids"
        for q in (f"MATCH (a:Entity)-[r:REL]->(b:Entity) WHERE a.id IN $ids RETURN {cols}",
                  f"MATCH (a:Entity)-[r:REL]->(b:Entity) WHERE b.id IN $ids AND NOT a.id IN $ids RETURN {cols}"):
            for a, r, b, w, s_, p, d in self.conn.execute(q, {"ids": ids}).get_all():
                out.append(dict(head=a, relation=r, tail=b, weight=w, support=s_, provenance=p, doc_ids=d))
        return out

    def get_entities(self, ids: list[str]) -> dict[str, dict]:
        if not ids:
            return {}
        rows = self.conn.execute("MATCH (e:Entity) WHERE e.id IN $ids RETURN e.id, e.name, e.type, e.description, e.centrality", {"ids": ids}).get_all()
        return {r[0]: dict(id=r[0], name=r[1], type=r[2], description=r[3], centrality=r[4]) for r in rows}

    def chunk_tokens(self, chunk_ids: list[str]) -> dict[str, int]:
        if not chunk_ids:
            return {}
        rows = self.conn.execute("MATCH (c:Chunk) WHERE c.id IN $ids RETURN c.id, c.token_count", {"ids": chunk_ids}).get_all()
        return {a: b for a, b in rows}

    def traverse(self, seeds: list[str], max_hops: int, terminal_types=("Tier", "Regulation"), cap: int = 4000) -> dict:
        """Per-seed BFS (both edge directions) up to max_hops. Tier/Regulation nodes are included
        but never expanded through (hub nodes carry no clinical reasoning value).
        Returns {nodes, edges}; each edge has `seeds` = {seed_id: hop_distance}."""
        edges: dict[tuple, dict] = {}
        nodes: dict[str, dict] = {}
        for seed in seeds:
            if not self.get_entity(seed):
                continue
            visited, frontier = {seed}, [seed]
            for hop in range(1, max_hops + 1):
                if not frontier:
                    break
                nxt = []
                for e in self.edges_of(frontier):
                    key = (e["head"], e["relation"], e["tail"])
                    rec = edges.setdefault(key, {**e, "seeds": {}})
                    rec["seeds"][seed] = min(hop, rec["seeds"].get(seed, 99))
                    for n in (e["head"], e["tail"]):
                        if n not in visited:
                            visited.add(n)
                            nxt.append(n)
                if len(edges) > cap:
                    break
                info = self.get_entities(nxt)
                nodes.update(info)
                frontier = [n for n in nxt if info.get(n, {}).get("type") not in terminal_types]
        nodes.update(self.get_entities(list(seeds)))
        need = {n for k in edges for n in (k[0], k[2])} - set(nodes)
        nodes.update(self.get_entities(list(need)))
        return {"nodes": nodes, "edges": list(edges.values())}

    def chunks_for_entities(self, ids: list[str], limit: int = 20) -> list[dict]:
        rows = self.conn.execute(
            "MATCH (c:Chunk)-[:MENTIONS]->(e:Entity) WHERE e.id IN $ids RETURN DISTINCT c.id, c.doc_id, c.section, c.text LIMIT $n",
            {"ids": ids, "n": limit}).get_all()
        return [dict(chunk_id=a, doc_id=b, section=c, text=d) for a, b, c, d in rows]

    def get_chunks(self, chunk_ids: list[str]) -> list[dict]:
        rows = self.conn.execute("MATCH (c:Chunk) WHERE c.id IN $ids RETURN c.id, c.doc_id, c.section, c.text", {"ids": chunk_ids}).get_all()
        ents: dict[str, list[str]] = {}
        for cid, eid in self.conn.execute("MATCH (c:Chunk)-[:MENTIONS]->(e:Entity) WHERE c.id IN $ids RETURN c.id, e.id", {"ids": chunk_ids}).get_all():
            ents.setdefault(cid, []).append(eid)
        return [dict(chunk_id=a, doc_id=b, section=c, text=d, entity_ids=ents.get(a, [])) for a, b, c, d in rows]

    def entity_chunk_ids(self, eid: str) -> list[str]:
        return [r[0] for r in self.conn.execute("MATCH (c:Chunk)-[:MENTIONS]->(e:Entity {id:$i}) RETURN c.id", {"i": eid}).get_all()]

    def point_read_ms(self, eid: str) -> float:
        t = time.perf_counter()
        self.get_entity(eid)
        return (time.perf_counter() - t) * 1000

    def cypher(self, query: str, params: dict | None = None, limit: int = 200) -> list[list]:
        """Read-only Cypher for the MCP graph server."""
        low = query.lower()
        if any(w in low for w in ("create", "delete", "set ", "merge", "drop", "alter", "copy", "detach", "call ")):
            raise PermissionError("read-only Cypher only")
        return self.conn.execute(query, params or {}).get_all()[:limit]
