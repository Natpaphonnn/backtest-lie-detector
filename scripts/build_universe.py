"""Build the pre-registered universe (notes/prereg.md §2–§5). Resumable; every API page is cached.

Stages:
  discover  -> data/cache/work/candidates.parquet (fallback B by default, prereg §9 D2)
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
from graveyard.pipeline import (calibrate_by_age, discover, discover_trades, eligible,  # noqa: E402
                                naive_universe_share, sol_reference, survival)

log = logging.getLogger("build_universe")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all", choices=["discover", "eligible", "survival", "naive", "calibrate", "sol", "all"])
    ap.add_argument("--hours", type=int, default=U.HOURS_PER_STRATUM)
    ap.add_argument("--target", type=int, default=U.TARGET_ELIGIBLE)
    ap.add_argument("--strata", default=",".join(U.STRATA))
    ap.add_argument("--source", default="trades", choices=["trades", "megafilter"],
                    help="trades = fallback B (prereg §9 D2, primary); megafilter = v1 §2.2 (incomplete for dead pools)")
    ap.add_argument("--windows", type=int, default=U.FALLBACK_B_WINDOWS, help="fallback B minute windows")
    args = ap.parse_args()
    if not config.has_key() and args.stage in ("discover", "all"):
        sys.exit("discover needs the Analyst key (megafilter / trades range). Set COINGECKO_API_KEY in .env.")
    out = config.RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    work = config.WORK_DIR
    work.mkdir(parents=True, exist_ok=True)
    f = Fetcher()
    stages = (["discover", "eligible", "survival", "naive", "calibrate", "sol"] if args.stage == "all"
              else [args.stage])

    if "discover" in stages:
        cand = (discover_trades(f, args.windows) if args.source == "trades"
                else discover(f, args.hours, args.strata.split(",")))
        cand.to_parquet(work / "candidates.parquet", index=False)
        log.info("candidates: %d", len(cand))
    if "eligible" in stages:
        cand = pd.read_parquet(work / "candidates.parquet")
        ulog = U.UniverseLog()
        uni = eligible(f, cand, args.target, ulog)
        uni.to_parquet(work / "eligible.parquet", index=False)
        lf = ulog.frame()
        lf.to_parquet(work / "universe_log.parquet", index=False)
        lf.groupby(["stratum", "status"]).size().rename("pools").reset_index().to_csv(
            out / "sampling_log_summary.csv", index=False)
    if "survival" in stages:
        # prereg §11.8: S is frozen at the first full survival pull and reused afterwards
        snap_df = f.cache.read("snapshot", "S")
        snapshot = pd.Timestamp(snap_df["snapshot_at"].iloc[0]) if snap_df is not None else None
        uni = survival(f, pd.read_parquet(work / "eligible.parquet"), snapshot)
        uni.to_parquet(work / "universe.parquet", index=False)
        log.info("universe: %d pools, alive=%d, snapshot S=%s", len(uni), int(uni["alive"].sum()),
                 uni["snapshot_at"].iloc[0])
    if "naive" in stages:
        uni = naive_universe_share(f, pd.read_parquet(work / "universe.parquet"))
        uni.to_parquet(work / "universe.parquet", index=False)
        log.info("naive-universe share (megafilter returns): %.3f", uni["in_megafilter"].mean())
    if "calibrate" in stages:
        cal = calibrate_by_age(f)
        (out / "calibration_age.json").write_text(json.dumps(cal, indent=2))
        log.info("k by age: %s", {b: v.get("q50") for b, v in cal["buckets"].items()})
    if "sol" in stages:
        uni = pd.read_parquet(work / "universe.parquet")
        end = pd.to_datetime(uni["pool_created_at"], utc=True).max() + pd.Timedelta(U.DATA_DAYS_AFTER_LAUNCH + 1, unit="D")
        addr, sol = sol_reference(f, U.COHORT_START, end)
        sol.to_parquet(work / "sol_ohlcv.parquet", index=False)
        (out / "sol_reference.json").write_text(json.dumps({"pool_address": addr, "candles": len(sol)}))
        log.info("SOL reference pool %s: %d hourly candles", addr, len(sol))
    log.info("total API calls this run: %d", f.client.calls_made)


if __name__ == "__main__":
    main()
