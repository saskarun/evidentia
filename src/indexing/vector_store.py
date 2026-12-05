"""Step 4/5: Chroma (embedded, HNSW, cosine) with one collection per granularity level
(entity descriptions / community summaries / parent chunks). Every vector carries the tenant
partition key and every query filters on it."""
from __future__ import annotations

import threading

import chromadb
from langchain_chroma import Chroma

from src.config import get_settings
from src.indexing.embedder import get_embedder

LEVELS = {"entity": "entities", "community": "communities", "chunk": "chunks"}


_CLIENTS: dict[str, chromadb.ClientAPI] = {}
_COLS: dict[tuple[str, str], Chroma] = {}
_LOCK = threading.Lock()


class VectorStore:
    """Cheap to construct: the Chroma client and collection wrappers are shared per process (building them per
    request cost ~190 ms of CPU and dominated the query path under load)."""

    def __init__(self):
        s = get_settings()
        self._path = str(s.chroma_dir)
        with _LOCK:
            if self._path not in _CLIENTS:
                s.chroma_dir.mkdir(parents=True, exist_ok=True)
                _CLIENTS[self._path] = chromadb.PersistentClient(self._path)
        self.client = _CLIENTS[self._path]

    def col(self, level: str) -> Chroma:
        key = (self._path, level)
        with _LOCK:
            if key not in _COLS:
                _COLS[key] = Chroma(client=self.client, collection_name=LEVELS[level], embedding_function=get_embedder(),
                                    collection_metadata={"hnsw:space": "cosine"})
            return _COLS[key]

    def reset_tenant(self, tenant: str):
        for level in LEVELS:
            c = self.col(level)
            ids = c.get(where={"tenant": tenant})["ids"]
            if ids:
                c.delete(ids=ids)

    def add(self, level: str, tenant: str, ids: list[str], texts: list[str], metadatas: list[dict], batch: int = 64):
        c = self.col(level)
        for i in range(0, len(ids), batch):
            md = [{**m, "tenant": tenant, "level": level, "id": ids[i + j]} for j, m in enumerate(metadatas[i:i + batch])]
            c.add_texts(texts=texts[i:i + batch], metadatas=md, ids=ids[i:i + batch])

    def search(self, level: str, query: str, tenant: str, k: int = 5) -> list[dict]:
        res = self.col(level).similarity_search_with_score(query, k=k, filter={"tenant": tenant})
        return [dict(id=d.metadata.get("id", ""), text=d.page_content, metadata=d.metadata, score=1.0 - dist) for d, dist in res]

    def search_vec(self, level: str, qvec: list[float], tenant: str, k: int = 5) -> list[dict]:
        """Search with a precomputed query embedding (avoids re-embedding the same query)."""
        r = self.col(level)._collection.query(query_embeddings=[qvec], n_results=k, where={"tenant": tenant},
                                              include=["documents", "metadatas", "distances"])
        return [dict(id=i, text=d, metadata=m, score=1.0 - dist)
                for i, d, m, dist in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])]

    def count(self, level: str, tenant: str) -> int:
        return len(self.col(level).get(where={"tenant": tenant})["ids"])
