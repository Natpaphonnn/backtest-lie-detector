"""Build the pre-registered universe (notes/prereg.md §2–§5). Resumable; every API page is cached.

Stages:
  discover  -> data/cache/universe/candidates.parquet
  eligible  -> OHLCV per candidate (shuffled order) until TARGET_ELIGIBLE per stratum
  survival  -> current reserve (pools/multi) + last trading day -> alive/dead at snapshot S
  calibrate -> k for the reserve proxy from young pools (new_pools)
Outputs in data/results/: universe.parquet, universe_log.parquet, calibration.json

Usage:
  .venv/bin/python scripts/build_universe.py --stage all
  .venv/bin/python scripts/build_universe.py --stage all --hours 3 --target 5   # tiny dev sample
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard import universe as U  # noqa: E402
from graveyard.fetch import Fetcher  # noqa: E402
from graveyard.pipeline import calibrate, discover, eligible, survival  # noqa: E402

log = logging.getLogger("build_universe")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all", choices=["discover", "eligible", "survival", "calibrate", "all"])
    ap.add_argument("--hours", type=int, default=U.HOURS_PER_STRATUM)
    ap.add_argument("--target", type=int, default=U.TARGET_ELIGIBLE)
    ap.add_argument("--strata", default=",".join(U.STRATA))
    args = ap.parse_args()
    if not config.has_key() and args.stage in ("discover", "all"):
        sys.exit("discover needs the Analyst key (megafilter). Set COINGECKO_API_KEY in .env.")
    out = config.RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    work = config.CACHE_DIR / "universe"
    work.mkdir(parents=True, exist_ok=True)
    f = Fetcher()
    stages = ["discover", "eligible", "survival", "calibrate"] if args.stage == "all" else [args.stage]

    if "discover" in stages:
        cand = discover(f, args.hours, args.strata.split(","))
        cand.to_parquet(work / "candidates.parquet", index=False)
        log.info("candidates: %d", len(cand))
    if "eligible" in stages:
        cand = pd.read_parquet(work / "candidates.parquet")
        ulog = U.UniverseLog()
        uni = eligible(f, cand, args.target, ulog)
        uni.to_parquet(work / "eligible.parquet", index=False)
        ulog.frame().to_parquet(out / "universe_log.parquet", index=False)
    if "survival" in stages:
        uni = survival(f, pd.read_parquet(work / "eligible.parquet"))
        uni.to_parquet(out / "universe.parquet", index=False)
        log.info("universe: %d pools, alive=%d", len(uni), int(uni["alive"].sum()))
    if "calibrate" in stages:
        cal = calibrate(f)
        (out / "calibration.json").write_text(json.dumps(cal, indent=2))
        log.info("k = %.4f from %d young pools", cal["k_reserve_per_24h_volume"], cal["n_pools"])
    log.info("total API calls this run: %d", f.client.calls_made)


if __name__ == "__main__":
    main()
