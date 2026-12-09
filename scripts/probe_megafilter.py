"""Prereg §2.3: does megafilter return dead cohort pools? Needs the Analyst key.

For each stratum, query megafilter over the whole cohort age band sorted by h24 volume ascending,
then check last trading day of the returned pools. Prints counts only (no key, no secrets).
Usage: .venv/bin/python scripts/probe_megafilter.py [--pages 3]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard.fetch import Fetcher  # noqa: E402
from graveyard.universe import COHORT_END, COHORT_START, STRATA  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=3)
    args = ap.parse_args()
    if not config.has_key():
        sys.exit("COINGECKO_API_KEY not set — megafilter is Analyst-only.")
    f = Fetcher()
    now = pd.Timestamp.now(tz="UTC")
    age_min = (now - COHORT_END).total_seconds() / 3600
    age_max = (now - COHORT_START).total_seconds() / 3600
    report = {"run_at": now.isoformat(), "age_band_h": [round(age_min, 1), round(age_max, 1)], "strata": {}}
    for stratum, dexes in STRATA.items():
        frames = []
        for page in range(1, args.pages + 1):
            df, _ = f.megafilter_page(page, dexes=",".join(dexes), sort="h24_volume_usd_asc",
                                      pool_created_hour_min=age_min, pool_created_hour_max=age_max)
            if df.empty:
                break
            frames.append(df)
        pools = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        if pools.empty:
            report["strata"][stratum] = {"returned": 0}
            continue
        sample = pools.head(10).copy()
        sample["last_trade_day"] = [f.last_trade_day(a) for a in sample["pool_address"]]
        stale = (sample["last_trade_day"].isna()
                 | (sample["last_trade_day"] < now.floor("D") - pd.Timedelta(days=30)))
        report["strata"][stratum] = {
            "returned": int(len(pools)),
            "zero_h24_volume": int((pools["volume_h24_usd"].fillna(0) == 0).sum()),
            "reserve_lt_1000": int((pools["reserve_usd"].fillna(0) < 1000).sum()),
            "checked_last_trade": int(len(sample)),
            "last_trade_gt_30d": int(stale.sum()),
            "created_min": str(pools["pool_created_at"].min()), "created_max": str(pools["pool_created_at"].max()),
        }
        print(stratum, report["strata"][stratum], flush=True)
    dead_found = any(s.get("last_trade_gt_30d", 0) > 0 for s in report["strata"].values())
    report["decision"] = "megafilter (prereg §2.2)" if dead_found else "fallback B (trades sampler)"
    print("DECISION:", report["decision"])
    out = config.RESULTS_DIR / "probe_megafilter.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print("calls made:", f.client.calls_made, "->", out)


if __name__ == "__main__":
    main()
