"""Runtime configuration. The API key is read from the COINGECKO_API_KEY env var only.

For local dev, python-dotenv loads a project-root .env into os.environ (it never prints it).
The key value is never logged, printed, cached, or written to the manifest.
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("GRAVEYARD_DATA_DIR", ROOT / "data"))
CACHE_DIR = DATA_DIR / "cache"
WORK_DIR = CACHE_DIR / "work"         # private intermediates (raw-derived, contain market data) — gitignored
RESULTS_DIR = DATA_DIR / "results"    # PUBLIC aggregates only (committed; no prices / OHLCV)

PRO_BASE = "https://pro-api.coingecko.com/api/v3"
PUBLIC_GT_BASE = "https://api.geckoterminal.com/api/v2"  # keyless dev fallback (onchain only)

NETWORK = "solana"
# Analyst plan allows 500 RPM, but the key may be shared with a second project: hard cap 200 RPM here
# (4xx/5xx also count). GRAVEYARD_RPM can lower it, never raise it above the cap.
RPM_CAP = 200
DEFAULT_RPM = min(RPM_CAP, int(os.environ.get("GRAVEYARD_RPM", "190")))
KEYLESS_RPM = 25

if load_dotenv is not None:
    load_dotenv(ROOT / ".env", override=False)


def api_key() -> str | None:
    key = os.environ.get("COINGECKO_API_KEY", "").strip()
    return key or None


def has_key() -> bool:
    return api_key() is not None
