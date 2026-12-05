"""Token optimisation mechanism 2: semantic + subgraph caching in Redis.

* SemanticCache: stores (query embedding -> final cited answer + the context size it replaced).
  A new query whose cosine similarity to a cached query is >= cache_threshold (0.94) is served
  straight from Redis: no traversal, no LLM call. Cosine is computed in our code over the packed
  float32 embeddings (plain Redis, no RediSearch needed).
* SubgraphCache: stores the pruned subgraph context keyed by (tenant, snapshot, seeds, hops), so a
  differently-phrased question about the same entities skips traversal and chunk fetches.

Every key is tenant-scoped and snapshot-versioned; answers that were blocked, insufficient, or had
unsupported claims are never cached."""
from __future__ import annotations

import hashlib
import json
import time

import numpy as np

from src.config import get_settings
from src.storage.snapshots import latest_snapshot
from src.token_opt.redis_client import get_redis

MAX_ENTRIES = 400
TTL_S = 24 * 3600


_SNAP: dict[str, tuple[float, str]] = {}


def snapshot_version(tenant: str) -> str:
    """Latest snapshot id; memoised for a few seconds (it was a directory scan on every Redis key build)."""
    now = time.monotonic()
    hit = _SNAP.get(tenant)
    if hit and now - hit[0] < 5.0:
        return hit[1]
    d = latest_snapshot(tenant)
    v = d.name if d else "none"
    _SNAP[tenant] = (now, v)
    return v


_MATS: dict[str, tuple[bytes | None, list[bytes], "np.ndarray"]] = {}  # key -> (redis version, ids, stacked vectors)


class SemanticCache:
    def __init__(self):
        self.r = get_redis()

    def _k(self, tenant: str, what: str) -> str:
        return f"sc:{tenant}:{snapshot_version(tenant)}:{what}"

    def lookup(self, tenant: str, qvec: list[float], threshold: float | None = None) -> dict | None:
        thr = threshold if threshold is not None else get_settings().cache_threshold
        vk = self._k(tenant, "vec")
        ver = self.r.get(self._k(tenant, "ver"))
        cached = _MATS.get(vk)
        if cached and cached[0] == ver:  # unchanged since last lookup: reuse the stacked matrix, no vector transfer
            _, ids, mat = cached
        else:
            ids_vecs = self.r.hgetall(vk)
            if not ids_vecs:
                _MATS.pop(vk, None)
                return None
            ids = list(ids_vecs)
            mat = np.stack([np.frombuffer(v, dtype="float32") for v in ids_vecs.values()])
            _MATS[vk] = (ver, ids, mat)
        if not len(ids):
            return None
        sims = mat @ np.asarray(qvec, dtype="float32")  # embeddings are L2-normalised -> cosine
        i = int(sims.argmax())
        if sims[i] < thr:
            return None
        raw = self.r.get(self._k(tenant, "ans:" + ids[i].decode()))
        if raw is None:  # expired
            self.r.hdel(self._k(tenant, "vec"), ids[i])
            self.r.incr(self._k(tenant, "ver"))
            return None
        entry = json.loads(raw)
        entry["similarity"] = float(sims[i])
        return entry

    def store(self, tenant: str, qvec: list[float], entry: dict):
        key = hashlib.sha1(json.dumps(entry["query"]).encode() + str(time.time_ns()).encode()).hexdigest()[:12]
        pipe = self.r.pipeline()
        pipe.hset(self._k(tenant, "vec"), key, np.asarray(qvec, dtype="float32").tobytes())
        pipe.set(self._k(tenant, "ans:" + key), json.dumps({**entry, "stored_at": time.time()}), ex=TTL_S)
        pipe.zadd(self._k(tenant, "order"), {key: time.time()})
        pipe.incr(self._k(tenant, "ver"))
        pipe.execute()
        n = self.r.zcard(self._k(tenant, "order"))
        if n > MAX_ENTRIES:  # evict oldest
            old = self.r.zrange(self._k(tenant, "order"), 0, n - MAX_ENTRIES - 1)
            for o in old:
                self.r.hdel(self._k(tenant, "vec"), o)
                self.r.delete(self._k(tenant, "ans:" + o.decode()))
                self.r.zrem(self._k(tenant, "order"), o)
            self.r.incr(self._k(tenant, "ver"))

    def clear(self, tenant: str | None = None):
        for k in self.r.scan_iter("sc:*" if tenant is None else f"sc:{tenant}:*"):
            self.r.delete(k)
        _MATS.clear()

    def size(self, tenant: str) -> int:
        return int(self.r.zcard(self._k(tenant, "order")))


class SubgraphCache:
    # Stores PRUNED contexts: bump the key version whenever pruning/ranking logic changes (v3: direct 1-hop edges rank first).
    def __init__(self):
        self.r = get_redis()

    @staticmethod
    def key(tenant: str, seeds: list[str], hops: int, top_k: int) -> str:
        h = hashlib.sha1(("|".join(sorted(seeds)) + f"|{hops}|{top_k}").encode()).hexdigest()[:16]
        return f"sg:v3:{tenant}:{snapshot_version(tenant)}:{h}"

    def get(self, tenant, seeds, hops, top_k) -> dict | None:
        raw = self.r.get(self.key(tenant, seeds, hops, top_k))
        return json.loads(raw) if raw else None

    def put(self, tenant, seeds, hops, top_k, value: dict):
        self.r.set(self.key(tenant, seeds, hops, top_k), json.dumps(value), ex=TTL_S)
