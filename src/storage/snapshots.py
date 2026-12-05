"""Step 6: versioned, tenant-partitioned snapshots of raw inputs and the derived graph on local disk."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from src.config import get_settings, hyperparameters


def write_snapshot(tenant: str, payload: dict[str, object], manifest_extra: dict) -> Path:
    base = get_settings().snapshot_dir / tenant
    version = time.strftime("%Y%m%dT%H%M%S")
    d = base / version
    d.mkdir(parents=True)
    for name, data in payload.items():
        if name.endswith(".jsonl"):
            (d / name).write_text("\n".join(json.dumps(r) for r in data) + "\n")
        else:
            (d / name).write_text(json.dumps(data, indent=2))
    (d / "manifest.json").write_text(json.dumps({"tenant": tenant, "version": version, "hyperparameters": hyperparameters(), **manifest_extra}, indent=2))
    (base / "LATEST").write_text(version)
    return d


def latest_snapshot(tenant: str) -> Path | None:
    base = get_settings().snapshot_dir / tenant
    f = base / "LATEST"
    return base / f.read_text().strip() if f.exists() else None


def load_snapshot_file(tenant: str, name: str):
    d = latest_snapshot(tenant)
    if not d:
        return None
    p = d / name
    if name.endswith(".jsonl"):
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    return json.loads(p.read_text())
