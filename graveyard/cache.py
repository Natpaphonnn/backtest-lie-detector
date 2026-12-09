"""Local parquet cache with an append-only manifest of fetch timestamps.

Layout:
  data/cache/<kind>/<key>.parquet
  data/cache/manifest.jsonl   one JSON line per write: kind, key, endpoint, params, rows, fetched_at
Params are stored as passed to the client (they never contain the API key, which is a header).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import config

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Cache:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or config.CACHE_DIR)
        self.root.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.root / "manifest.jsonl"

    def path(self, kind: str, key: str) -> Path:
        return self.root / kind / f"{_SAFE.sub('_', key)}.parquet"

    def has(self, kind: str, key: str) -> bool:
        return self.path(kind, key).exists()

    def read(self, kind: str, key: str) -> pd.DataFrame | None:
        p = self.path(kind, key)
        return pd.read_parquet(p) if p.exists() else None

    def write(self, kind: str, key: str, df: pd.DataFrame, endpoint: str, params: dict | None = None) -> Path:
        p = self.path(kind, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(p, index=False)
        entry = {
            "kind": kind, "key": key, "endpoint": endpoint,
            "params": {k: v for k, v in (params or {}).items() if "key" not in k.lower()},
            "rows": int(len(df)), "fetched_at": utcnow_iso(),
        }
        with self.manifest_path.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        return p

    def manifest(self) -> pd.DataFrame:
        if not self.manifest_path.exists():
            return pd.DataFrame(columns=["kind", "key", "endpoint", "params", "rows", "fetched_at"])
        return pd.read_json(self.manifest_path, lines=True)
