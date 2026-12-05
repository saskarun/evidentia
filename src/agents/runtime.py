"""Shared mutable runtime state that the SRE agent writes and the query graph reads
(hop throttle, circuit breaker, fallback-model routing)."""
from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field


@dataclass
class RuntimeState:
    max_hops_cap: int = 3  # SRE lowers to 1 under load
    breaker: str = "closed"  # closed | open | half_open
    breaker_opened_at: float = 0.0
    use_fallback_model: bool = False
    reason: str = ""
    updated_at: float = field(default_factory=time.time)

    def snapshot(self) -> dict:
        return asdict(self)


_state = RuntimeState()
_lock = threading.Lock()


def get_runtime() -> RuntimeState:
    return _state


def set_runtime(**changes) -> RuntimeState:
    with _lock:
        for k, v in changes.items():
            setattr(_state, k, v)
        _state.updated_at = time.time()
    return _state
