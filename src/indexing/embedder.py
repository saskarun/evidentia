"""Step 4: BAAI/bge-base-en-v1.5 dense embeddings (fastembed/ONNX backend, CPU)."""
from __future__ import annotations

import asyncio
import threading
from collections import OrderedDict
from functools import lru_cache

import numpy as np
from langchain_core.embeddings import Embeddings

from src.config import get_settings

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class BgeEmbeddings(Embeddings):
    def __init__(self):
        from fastembed import TextEmbedding

        st = get_settings()
        self._m = TextEmbedding(st.embed_model, threads=st.embed_threads) if st.embed_threads else TextEmbedding(st.embed_model)
        self._lock = threading.Lock()

    def _embed(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            vecs = np.array(list(self._m.embed(texts)), dtype="float32")
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12
        return vecs.tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts) if texts else []

    def embed_query(self, text: str) -> list[float]:
        return self._embed([BGE_QUERY_PREFIX + text])[0]

    # ---- async path used by the API: LRU + in-flight de-duplication + micro-batching ----
    LRU_SIZE, BATCH_MAX, BATCH_WAIT_S = 4096, 32, 0.004

    def _async_state(self):
        if not hasattr(self, "_lru"):
            self._lru: OrderedDict[str, list[float]] = OrderedDict()
            self._inflight: dict[str, asyncio.Future] = {}
            self._pending: list[tuple[str, asyncio.Future]] = []
            self._flusher: asyncio.Task | None = None
            self.stats = {"hits": 0, "misses": 0, "batches": 0, "batched_texts": 0}

    async def aembed_query(self, text: str) -> list[float]:
        self._async_state()
        if text in self._lru:
            self._lru.move_to_end(text)
            self.stats["hits"] += 1
            return self._lru[text]
        if text in self._inflight:  # identical query already being embedded: share the result
            self.stats["hits"] += 1
            return await asyncio.shield(self._inflight[text])
        self.stats["misses"] += 1
        fut = asyncio.get_running_loop().create_future()
        self._inflight[text] = fut
        self._pending.append((text, fut))
        if self._flusher is None or self._flusher.done():
            self._flusher = asyncio.create_task(self._flush())
        return await asyncio.shield(fut)

    async def _flush(self):
        await asyncio.sleep(self.BATCH_WAIT_S)  # let concurrent requests join the batch
        while self._pending:
            batch, self._pending = self._pending[: self.BATCH_MAX], self._pending[self.BATCH_MAX:]
            try:
                vecs = await asyncio.to_thread(self._embed, [BGE_QUERY_PREFIX + t for t, _ in batch])
                self.stats["batches"] += 1
                self.stats["batched_texts"] += len(batch)
                for (t, f), v in zip(batch, vecs):
                    self._lru[t] = v
                    if len(self._lru) > self.LRU_SIZE:
                        self._lru.popitem(last=False)
                    self._inflight.pop(t, None)
                    if not f.done():
                        f.set_result(v)
            except Exception as e:  # never strand waiters
                for t, f in batch:
                    self._inflight.pop(t, None)
                    if not f.done():
                        f.set_exception(e)


@lru_cache(maxsize=1)
def get_embedder() -> BgeEmbeddings:
    return BgeEmbeddings()
