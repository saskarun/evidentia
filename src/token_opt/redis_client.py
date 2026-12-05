"""Redis connection (local Redis built under .local/bin). Falls back to fakeredis if unreachable
so tests/dev keep working; `backend()` reports which one is active."""
from __future__ import annotations

import redis

from src.config import get_settings

_client = None
_backend = "redis"


def get_redis() -> redis.Redis:
    global _client, _backend
    if _client is None:
        try:
            c = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=0.5, socket_timeout=1.0)
            c.ping()
            _client, _backend = c, "redis"
        except Exception:
            import fakeredis

            _client, _backend = fakeredis.FakeRedis(), "fakeredis"
    return _client


def backend() -> str:
    get_redis()
    return _backend
