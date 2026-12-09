"""Prereg §2.3 (corrected test, see §9): is megafilter COMPLETE for cohort pools, dead ones included?

Independent source: wSOL trades/range in random 1-minute windows inside the cohort -> pools that traded
while young (created <= 24 h before the trade, inside the cohort, in a stratum). For each such pool, query
megafilter for its creation hour and record whether it is returned. Also records each pool's current
state (reserve, USD volume over the last 30 days) so we can see whether dead pools are among those found.
Prints counts only. Usage: .venv/bin/python scripts/probe_completeness.py [--minutes 25]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard import universe as U  # noqa: E402
from graveyard.fetch import Fetcher  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=25)
    ap.add_argument("--pages", type=int, default=2)
    args = ap.parse_args()
    if not config.has_key():
        sys.exit("needs COINGECKO_API_KEY")
    f = Fetcher()
    now = pd.Timestamp.now(tz="UTC")
    rng = np.random.default_rng([U.SEED, 23])
    n_min = int((U.COHORT_END - U.COHORT_START).total_seconds() // 60)
    starts = sorted(U.COHORT_START + pd.Timedelta(minutes=int(m)) for m in rng.choice(n_min, args.minutes, replace=False))

    seen: dict[str, pd.Timestamp] = {}
    for t in starts:
        cursor = None
        for _ in range(args.pages):
            js = f.client.get(f"/networks/solana/tokens/{U.WSOL}/trades/range",
                              {"from": t.strftime("%Y-%m-%dT%H:%M"),
                               "to": (t + pd.Timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M"),
                               "per_page": 300, "cursor": cursor})
            for it in js.get("data", []):
                a = it["attributes"]
                if a.get("pool_dex") in U.DEX_TO_STRATUM:
                    seen.setdefault(a["pool_address"], t)
            cursor = (js.get("meta") or {}).get("next_cursor")
            if not cursor:
                break
    print(f"windows={len(starts)} stratum-dex pools seen in trades={len(seen)}", flush=True)

    meta = f.pools_multi(list(seen))
    print(f"resolved by pools/multi: {len(meta)}/{len(seen)}", flush=True)
    meta["trade_t"] = meta["pool_address"].map(seen)
    young = meta[(meta["pool_created_at"] >= meta["trade_t"] - pd.Timedelta(hours=24))
                 & (meta["pool_created_at"] <= meta["trade_t"])
                 & (meta["pool_created_at"] >= U.COHORT_START) & (meta["pool_created_at"] < U.COHORT_END)
                 & U.in_scope(meta)].copy()
    print(f"young in-scope cohort pools: {len(young)}", flush=True)

    rows = []
    for _, p in young.iterrows():
        stratum = U.DEX_TO_STRATUM[p["dex"]]
        h = p["pool_created_at"].floor("h")
        amin, amax = U.age_band_hours(h, now)
        found, pages = False, 0
        for page in range(1, 60):
            df, _ = f.megafilter_page(page, dexes=",".join(U.STRATA[stratum]),
                                      pool_created_hour_min=round(amin, 3), pool_created_hour_max=round(amax, 3))
            pages = page
            if df.empty:
                break
            if p["pool_address"] in set(df["pool_address"]):
                found = True
                break
            if len(df) < 20:
                break
        d = f.client.get(f"/networks/solana/pools/{p['pool_address']}/ohlcv/day", {"limit": 30})
        lst = d["data"]["attributes"]["ohlcv_list"] or []
        vol30 = sum(r[5] for r in lst if r[0] >= (now - pd.Timedelta(days=30)).timestamp())
        rows.append({"pool": p["pool_address"], "stratum": stratum, "found_in_megafilter": found, "pages": pages,
                     "reserve_now": p["reserve_usd"], "vol30_usd": vol30})
    r = pd.DataFrame(rows)
    if r.empty:
        sys.exit("no young cohort pools found; increase --minutes")
    r["dead_by_vol"] = (r["vol30_usd"] < 1000) | (r["reserve_now"].fillna(0) < 1000)
    summary = {"run_at": now.isoformat(), "windows": len(starts), "pools_seen": len(seen),
               "young_cohort_pools": int(len(r)), "found": int(r.found_in_megafilter.sum()),
               "dead_by_vol": int(r.dead_by_vol.sum()),
               "dead_found": int((r.dead_by_vol & r.found_in_megafilter).sum()),
               "by_stratum": r.groupby("stratum").agg(n=("pool", "size"), found=("found_in_megafilter", "sum"),
                                                      dead=("dead_by_vol", "sum")).to_dict("index"),
               "calls": f.client.calls_made}
    print(json.dumps(summary, indent=2, default=int))
    (config.RESULTS_DIR / "probe_completeness.json").write_text(json.dumps(summary, indent=2, default=int))


if __name__ == "__main__":
    main()
