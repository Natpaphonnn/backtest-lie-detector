"""Prereg v2.3 §13.1: re-run ONLY the k calibration (live pools, spread across each age bucket), once.

  .venv/bin/python scripts/calibrate_k_v23.py

<= 10 RPM (runs alongside the staged pull at <= 190 RPM), hard cap 3,000 calls. Moves the as-registered v2.2
calibration to `sensitivity_v2_2` inside data/results/calibration_age.json (aggregates only: n and k quantiles).
Computes no return and runs no backtest.
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard.client import OnchainClient  # noqa: E402
from graveyard.fetch import Fetcher  # noqa: E402
from graveyard.pipeline import K_MAX_CALLS, calibrate_by_age_live, with_v22_sensitivity  # noqa: E402

DIAGNOSTIC_CALLS = 168  # the 9 Dec 2026 diagnostic re-run of the v2.2 queries (prereg §13)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(config.WORK_DIR / "calibrate_v23.log")])
    path = config.RESULTS_DIR / "calibration_age.json"
    v22 = json.loads(path.read_text())
    if v22.get("version") == "v2.3":
        sys.exit("calibration_age.json is already v2.3; the calibration is run once (prereg §13.4)")
    if not config.has_key():
        sys.exit("needs COINGECKO_API_KEY")
    f = Fetcher(client=OnchainClient(rpm=10))
    new = calibrate_by_age_live(f, max_calls=K_MAX_CALLS)
    out = with_v22_sensitivity(new, v22)
    out["diagnostic_calls"] = DIAGNOSTIC_CALLS
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=2))
    tmp.replace(path)
    logging.info("v2.3 k (q50): %s; calls %d", {b: (v["n"], v["q50"]) for b, v in out["buckets"].items()},
                 new["calls"])


if __name__ == "__main__":
    main()
