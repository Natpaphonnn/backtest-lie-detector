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
from graveyard.client import APIError  # noqa: E402
from graveyard.fetch import Fetcher  # noqa: E402

log = logging.getLogger("build_universe")
MAX_PAGES_PER_WINDOW = 100


def discover(f: Fetcher, hours_per_stratum: int, strata: list[str]) -> pd.DataFrame:
    now = pd.Timestamp.now(tz="UTC")
    frames = []
    for stratum in strata:
        dexes = ",".join(U.STRATA[stratum])
        for h in U.sample_hours(stratum, hours_per_stratum):
            key = f"{stratum}_{int(h.timestamp())}"
            cached = f.cache.read("megafilter", key)
            if cached is None:
                amin, amax = U.age_band_hours(h, now)
                pages = []
                for page in range(1, MAX_PAGES_PER_WINDOW + 1):
                    df, params = f.megafilter_page(page, dexes=dexes, pool_created_hour_min=round(amin, 3),
                                                   pool_created_hour_max=round(amax, 3))
                    if df.empty:
                        break
                    pages.append(df)
                    if len(df) < 20:
                        break
                cached = pd.concat(pages, ignore_index=True) if pages else pd.DataFrame(columns=["pool_address"])
                f.cache.write("megafilter", key, cached, "/onchain/pools/megafilter",
                              {"dexes": dexes, "window_start": h.isoformat(), "pages": len(pages)})
            if not cached.empty:
                w = cached[(cached["pool_created_at"] >= h) & (cached["pool_created_at"] < h + pd.Timedelta(hours=1))]
                frames.append(w.assign(stratum=stratum, window_start=h))
        log.info("discover %s done, calls=%d", stratum, f.client.calls_made)
    cand = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return cand.drop_duplicates("pool_address") if not cand.empty else cand


def eligible(f: Fetcher, cand: pd.DataFrame, target: int, ulog: U.UniverseLog) -> pd.DataFrame:
    keep = []
    for stratum, grp in cand.groupby("stratum"):
        grp = U.shuffle_candidates(grp)
        n_ok = 0
        for _, row in grp.iterrows():
            if n_ok >= target:
                break
            a, t0 = row["pool_address"], row["pool_created_at"]
            if not U.in_scope(pd.DataFrame([row])).iloc[0]:
                ulog.add(a, stratum, "out_of_scope", dex=row["dex"], quote=row["quote_token"])
                continue
            try:
                o = f.ohlcv_window(a, t0.floor("h"), t0 + pd.Timedelta(days=U.DATA_DAYS_AFTER_LAUNCH))
            except APIError as e:
                ulog.add(a, stratum, f"ohlcv_error_{e.status}")
                continue
            ok, vol = U.eligibility(o, t0)
            ulog.add(a, stratum, "eligible" if ok else "low_launch_volume", launch_volume_usd=vol, candles=len(o))
            if ok:
                n_ok += 1
                keep.append({**row.to_dict(), "launch_volume_usd": vol, "n_candles": len(o)})
        log.info("eligible %s: %d", stratum, n_ok)
    return pd.DataFrame(keep)


def survival(f: Fetcher, uni: pd.DataFrame) -> pd.DataFrame:
    snapshot = pd.Timestamp.now(tz="UTC")
    meta = f.pools_multi(uni["pool_address"].tolist())
    cur = meta.set_index("pool_address")[["reserve_usd", "volume_h24_usd", "pool_fee_pct"]].add_prefix("now_")
    uni = uni.drop(columns=[c for c in uni.columns if c.startswith("now_")], errors="ignore")
    uni = uni.join(cur, on="pool_address")
    uni["last_trade_day"] = [f.last_trade_day(a) for a in uni["pool_address"]]
    uni["snapshot_at"] = snapshot
    uni["alive"] = [U.label_alive(d, r, snapshot) for d, r in zip(uni["last_trade_day"], uni["now_reserve_usd"])]
    return uni


def calibrate(f: Fetcher, max_pages: int = 200, min_pools: int = 200) -> dict:
    """Page /new_pools until >= min_pools in-scope pools or the 48 h list is exhausted (prereg §5)."""
    frames, n_in = [], 0
    for p in range(1, max_pages + 1):
        try:
            page = f.new_pools(page=p)
        except APIError as e:
            log.warning("new_pools page %d: HTTP %s", p, e.status)
            break
        if page.empty:
            break
        frames.append(page)
        n_in += int(U.in_scope(page).sum())
        if n_in >= min_pools:
            break
    young = pd.concat(frames, ignore_index=True)
    young = young[U.in_scope(young)]
    k = U.calibrate_k(young)
    return {"k_reserve_per_24h_volume": k, "n_pools": int(len(young)),
            "by_dex": young.groupby("dex").size().to_dict(), "at": pd.Timestamp.now(tz="UTC").isoformat()}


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
