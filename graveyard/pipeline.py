"""Universe pipeline stages (prereg §2–§5). Used by scripts/build_universe.py and the e2e test."""
from __future__ import annotations

import logging

import pandas as pd

from . import universe as U
from .client import APIError
from .costs import AGE_BUCKETS
from .fetch import Fetcher

log = logging.getLogger(__name__)
MAX_PAGES_PER_WINDOW = 100


def megafilter_hour(f: Fetcher, stratum: str, h: pd.Timestamp, now: pd.Timestamp) -> pd.DataFrame:
    """All megafilter pools of a stratum created in the hour starting at h (cached per stratum-hour)."""
    key = f"{stratum}_{int(h.timestamp())}"
    cached = f.cache.read("megafilter", key)
    if cached is None:
        dexes = ",".join(U.STRATA[stratum])
        amin, amax = U.age_band_hours(h, now)
        pages = []
        for page in range(1, MAX_PAGES_PER_WINDOW + 1):
            df, _ = f.megafilter_page(page, dexes=dexes, pool_created_hour_min=round(amin, 3),
                                      pool_created_hour_max=round(amax, 3))
            if df.empty:
                break
            pages.append(df)
            if len(df) < 20:
                break
        cached = pd.concat(pages, ignore_index=True) if pages else pd.DataFrame(columns=["pool_address"])
        f.cache.write("megafilter", key, cached, "/onchain/pools/megafilter",
                      {"dexes": dexes, "window_start": h.isoformat(), "pages": len(pages)})
    if cached.empty:
        return cached
    return cached[(cached["pool_created_at"] >= h) & (cached["pool_created_at"] < h + pd.Timedelta(1, unit="h"))]


def discover(f: Fetcher, hours_per_stratum: int, strata: list[str]) -> pd.DataFrame:
    """v1 §2.2 discovery via megafilter (NOT used for the primary universe: incomplete for dead pools, §9 D2)."""
    now = pd.Timestamp.now(tz="UTC")
    frames = []
    for stratum in strata:
        for h in U.sample_hours(stratum, hours_per_stratum):
            w = megafilter_hour(f, stratum, h, now)
            if not w.empty:
                frames.append(w.assign(stratum=stratum, window_start=h))
        log.info("discover %s done, calls=%d", stratum, f.client.calls_made)
    cand = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return cand.drop_duplicates("pool_address") if not cand.empty else cand


def naive_universe_share(f: Fetcher, uni: pd.DataFrame) -> pd.DataFrame:
    """§11.10(a): is each cohort pool returned by megafilter when queried for its creation hour (D2 method)?
    Adds column `in_megafilter`."""
    now = pd.Timestamp.now(tz="UTC")
    found = {}
    for (stratum, h), grp in uni.groupby([uni["stratum"], pd.to_datetime(uni["pool_created_at"], utc=True).dt.floor("h")]):
        got = set(megafilter_hour(f, stratum, h, now)["pool_address"])
        for a in grp["pool_address"]:
            found[a] = a in got
    return uni.assign(in_megafilter=uni["pool_address"].map(found).fillna(False).astype(bool))


def sol_reference(f: Fetcher, start: pd.Timestamp, end: pd.Timestamp) -> tuple[str, pd.DataFrame]:
    """§11.10(b): highest-liquidity SOL/USDC pool at snapshot and its hourly USD candles over [start, end]."""
    js = f.client.get(f"/networks/{f.network}/tokens/{U.WSOL}/pools", {"include": "base_token,quote_token,dex"})
    from .fetch import parse_pool  # local import to keep module deps light
    pools = pd.DataFrame([parse_pool(it) for it in js.get("data", [])])
    cand = pools[(pools["base_token"] == U.WSOL) & (pools["quote_token"] == U.USDC)]
    if cand.empty:
        raise RuntimeError("no SOL/USDC pool found among wSOL top pools")
    addr = cand.sort_values("reserve_usd", ascending=False)["pool_address"].iloc[0]
    return addr, f.ohlcv_window(addr, start.floor("h"), end, "hour", 1)


def discover_trades(f: Fetcher, n_windows: int = U.FALLBACK_B_WINDOWS, pages: int = U.FALLBACK_B_PAGES) -> pd.DataFrame:
    """Fallback B (prereg §9 D2): young cohort pools seen in wSOL trades in random one-minute windows."""
    first_seen: dict[str, pd.Timestamp] = {}
    for t in U.sample_minutes(n_windows):
        key = f"wsol_{int(t.timestamp())}"
        cached = f.cache.read("trades_window", key)
        if cached is None:
            rows, cursor = [], None
            for _ in range(pages):
                js = f.client.get(f"/networks/{f.network}/tokens/{U.WSOL}/trades/range",
                                  {"from": t.strftime("%Y-%m-%dT%H:%M"),
                                   "to": (t + pd.Timedelta(1, unit="min")).strftime("%Y-%m-%dT%H:%M"),
                                   "per_page": 300, "cursor": cursor})
                rows += [{"pool_address": it["attributes"]["pool_address"], "pool_dex": it["attributes"]["pool_dex"]}
                         for it in js.get("data", [])]
                cursor = (js.get("meta") or {}).get("next_cursor")
                if not cursor:
                    break
            cached = pd.DataFrame(rows, columns=["pool_address", "pool_dex"]).drop_duplicates()
            f.cache.write("trades_window", key, cached, "/onchain/networks/solana/tokens/{wsol}/trades/range",
                          {"window_start": t.isoformat(), "pages": pages})
        for a, dex in zip(cached["pool_address"], cached["pool_dex"]):
            if dex in U.DEX_TO_STRATUM and a not in first_seen:
                first_seen[a] = t
    log.info("fallback B: %d stratum-dex pools seen, calls=%d", len(first_seen), f.client.calls_made)
    if not first_seen:
        return pd.DataFrame()
    meta = f.pools_multi(list(first_seen))
    meta["window_start"] = meta["pool_address"].map(first_seen)
    meta = meta[U.in_scope(meta)
                & (meta["pool_created_at"] >= meta["window_start"] - U.YOUNG_MAX_AGE)
                & (meta["pool_created_at"] <= meta["window_start"] + pd.Timedelta(1, unit="min"))
                & (meta["pool_created_at"] >= U.COHORT_START) & (meta["pool_created_at"] < U.COHORT_END)].copy()
    meta["stratum"] = meta["dex"].map(U.DEX_TO_STRATUM)
    log.info("fallback B: %d young in-scope cohort pools", len(meta))
    return meta.drop_duplicates("pool_address").reset_index(drop=True)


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
            if o.empty:
                ulog.add(a, stratum, "no_ohlcv")
                continue
            ok, vol = U.eligibility(o, t0)
            ulog.add(a, stratum, "eligible" if ok else "low_launch_volume", launch_volume_usd=vol, candles=len(o))
            if ok:
                n_ok += 1
                ws = row.get("window_start")
                cluster = f"{stratum}|{pd.Timestamp(ws).isoformat()}" if ws is not None and not pd.isna(ws) else f"{stratum}|{a}"
                keep.append({**row.to_dict(), "launch_volume_usd": vol, "n_candles": len(o), "cluster": cluster})
        log.info("eligible %s: %d", stratum, n_ok)
    return pd.DataFrame(keep)


def survival(f: Fetcher, uni: pd.DataFrame, snapshot: pd.Timestamp | None = None) -> pd.DataFrame:
    """Alive/dead at snapshot S (prereg §9 D1 primary, v1 literal for transparency) and at t0+90d (§10.5).
    S is frozen at the full pull (§11.8) and written to the cache manifest."""
    snapshot = snapshot or pd.Timestamp.now(tz="UTC")
    meta = f.pools_multi(uni["pool_address"].tolist())
    cur = meta.set_index("pool_address")[["reserve_usd", "volume_h24_usd", "pool_fee_pct"]].add_prefix("now_")
    uni = uni.drop(columns=[c for c in uni.columns if c.startswith("now_")], errors="ignore")
    uni = uni.join(cur, on="pool_address")
    uni["in_pools_multi"] = uni["pool_address"].isin(meta["pool_address"])
    now_act = [f.daily_activity(a) for a in uni["pool_address"]]
    uni["last_trade_day"] = [d["last_trade_day"] for d in now_act]
    uni["vol30_now_usd"] = [d["vol_usd"] for d in now_act]
    uni["ohlcv_found"] = [d["found"] for d in now_act]
    t90 = [f.daily_activity(a, pd.Timestamp(t0) + pd.Timedelta(U.T90_DAYS, unit="D"))
           for a, t0 in zip(uni["pool_address"], uni["pool_created_at"])]
    uni["vol30_t90_usd"] = [d["vol_usd"] for d in t90]
    uni["snapshot_at"] = snapshot
    uni["alive"] = [U.label_alive_vol(v, r) for v, r in zip(uni["vol30_now_usd"], uni["now_reserve_usd"])]
    uni["alive_v1_literal"] = [U.label_alive(d, r, snapshot) for d, r in zip(uni["last_trade_day"], uni["now_reserve_usd"])]
    uni["alive_t90"] = uni["vol30_t90_usd"] >= U.ALIVE_MIN_VOL30_USD
    uni["missing"] = ~uni["in_pools_multi"] & ~uni["ohlcv_found"]
    f.cache.write("snapshot", "S", pd.DataFrame({"snapshot_at": [snapshot], "n_pools": [len(uni)]}),
                  "survival snapshot (prereg §11.8)", {"snapshot_at": snapshot.isoformat()})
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
    return {"k_reserve_per_24h_volume": k, "k_quartiles": U.k_quartiles(young), "n_pools": int(len(young)),
            "by_dex": young.groupby("dex").size().to_dict(), "at": pd.Timestamp.now(tz="UTC").isoformat()}


def calibrate_by_age(f: Fetcher, min_pools: int = 200, max_pages: int = 50) -> dict:
    """Prereg §11.2: k = median(reserve / 24h volume) per pool-age bucket, from megafilter's age filter.

    Megafilter (all stratum DEX ids, sort=pool_created_at_desc), paging until >= min_pools in-scope pools with
    24h volume > 0, or max_pages. Also returns q25/q50/q75 per bucket and the pool counts used.
    """
    dexes = ",".join(d for ds in U.STRATA.values() for d in ds)
    out: dict = {"buckets": {}, "at": pd.Timestamp.now(tz="UTC").isoformat(), "min_pools": min_pools}
    for label, lo, hi in AGE_BUCKETS:
        frames, n_ok = [], 0
        for page in range(1, max_pages + 1):
            params = {"dexes": dexes, "pool_created_hour_min": lo}
            if hi is not None:
                params["pool_created_hour_max"] = hi
            df, _ = f.megafilter_page(page, **params)
            if df.empty:
                break
            df = df[U.in_scope(df) & (df["volume_h24_usd"] > 0) & (df["reserve_usd"] > 0)]
            frames.append(df)
            n_ok += len(df)
            if n_ok >= min_pools:
                break
        d = pd.concat(frames, ignore_index=True).drop_duplicates("pool_address") if frames else pd.DataFrame()
        if d.empty:
            out["buckets"][label] = {"n": 0}
            continue
        r = d["reserve_usd"] / d["volume_h24_usd"]
        out["buckets"][label] = {"n": int(len(d)), "q25": float(r.quantile(0.25)), "q50": float(r.median()),
                                 "q75": float(r.quantile(0.75)), "by_dex": d.groupby("dex").size().to_dict()}
        log.info("k bucket %s: n=%d q50=%.4f", label, len(d), r.median())
    return out

