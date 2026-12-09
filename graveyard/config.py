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
RESULTS_DIR = DATA_DIR / "results"

PRO_BASE = "https://pro-api.coingecko.com/api/v3"
PUBLIC_GT_BASE = "https://api.geckoterminal.com/api/v2"  # keyless dev fallback (onchain only)

NETWORK = "solana"
# Analyst plan: 500 RPM. Stay under it with headroom (4xx/5xx also count).
DEFAULT_RPM = int(os.environ.get("GRAVEYARD_RPM", "450"))
KEYLESS_RPM = 25

if load_dotenv is not None:
    load_dotenv(ROOT / ".env", override=False)


def api_key() -> str | None:
    key = os.environ.get("COINGECKO_API_KEY", "").strip()
    return key or None


def has_key() -> bool:
    return api_key() is not None
