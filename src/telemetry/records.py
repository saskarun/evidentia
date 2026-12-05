"""Append-only JSONL telemetry store (local replacement for a managed metrics/log database).
Files under data/telemetry/: queries.jsonl, incidents.jsonl, mcp_events.jsonl, spans.jsonl.
Records never contain raw user text: only the PHI-redacted, truncated question."""
from __future__ import annotations

import json
import threading
import time

from src.config import get_settings

_lock = threading.Lock()


def append(name: str, record: dict) -> None:
    p = get_settings().telemetry_dir / name
    p.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"ts": time.time(), **record}, default=str)
    with _lock, p.open("a") as f:
        f.write(line + "\n")


def read(name: str, limit: int = 5000) -> list[dict]:
    p = get_settings().telemetry_dir / name
    if not p.exists():
        return []
    out = []
    for l in p.read_text().splitlines()[-limit:]:
        try:
            out.append(json.loads(l))
        except json.JSONDecodeError:
            pass
    return out
