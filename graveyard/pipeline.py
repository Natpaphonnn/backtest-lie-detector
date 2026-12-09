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


def scan_windows(f: Fetcher, windows, pages: int = U.FALLBACK_B_PAGES) -> tuple[pd.DataFrame, int]:
    """wSOL trades in each one-minute window (cached per window). Returns (pool_address, pool_dex, window_start)
    rows for stratum DEXes and the number of windows that hit the per-window trade limit (§12.6)."""
    frames, n_trunc = [], 0
    for t in windows:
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
            cached["truncated"] = bool(cursor)
            f.cache.write("trades_window", key, cached, "/onchain/networks/solana/tokens/{wsol}/trades/range",
                          {"window_start": t.isoformat(), "pages": pages, "truncated": bool(cursor)})
        if "truncated" in cached and len(cached) and bool(cached["truncated"].iloc[0]):
            n_trunc += 1
        c = cached[cached["pool_dex"].isin(U.DEX_TO_STRATUM)]
        frames.append(c[["pool_address", "pool_dex"]].assign(window_start=t))
    seen = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["pool_address", "pool_dex",
                                                                                     "window_start"])
    return seen, n_trunc


def resolve(f: Fetcher, addresses, known: set) -> tuple[pd.DataFrame, list[str]]:
    """pools/multi metadata for addresses not resolved before; returns (meta, unresolved addresses)."""
    new = [a for a in dict.fromkeys(addresses) if a not in known]
    if not new:
        return pd.DataFrame(), []
    meta = f.pools_multi(new)
    got = set(meta["pool_address"]) if len(meta) else set()
    return meta, [a for a in new if a not in got]


def qualify(seen: pd.DataFrame, meta: pd.DataFrame) -> pd.DataFrame:
    """§12.1: in-scope cohort pools whose discovering window is before their T_d; each pool is assigned its
    earliest qualifying window (cluster = stratum x window)."""
    if seen.empty or meta.empty:
        return pd.DataFrame()
    m = meta.drop_duplicates("pool_address")
    m = m[U.in_scope(m)]
    x = seen.merge(m, on="pool_address", how="inner")
    if x.empty:
        return pd.DataFrame()
    ok = [U.qualifies(w, t0) for w, t0 in zip(x["window_start"], x["pool_created_at"])]
    x = x[ok].sort_values(["pool_address", "window_start"]).drop_duplicates("pool_address")
    x = x.drop(columns=["pool_dex"]).assign(stratum=lambda d: d["dex"].map(U.DEX_TO_STRATUM))
    return x.reset_index(drop=True)


def discover_trades(f: Fetcher, n_windows: int = U.FALLBACK_B_WINDOWS, pages: int = U.FALLBACK_B_PAGES) -> pd.DataFrame:
    """Fallback B (prereg §9 D2 as amended by §12.1): pre-T_d cohort pools seen in wSOL trades in random minutes."""
    seen, _ = scan_windows(f, U.sample_minutes(n_windows), pages)
    meta, _ = resolve(f, seen["pool_address"], set())
    cand = qualify(seen, meta)
    log.info("fallback B: %d pre-T_d in-scope cohort pools, calls=%d", len(cand), f.client.calls_made)
    return cand


def eligible(f: Fetcher, cand: pd.DataFrame, target: int | None, ulog: U.UniverseLog) -> pd.DataFrame:
    """Eligibility (§2.4) for every candidate; `target=None` = no per-stratum cap (prereg §12.2)."""
    keep = []
    if cand is None or cand.empty:
        return pd.DataFrame()
    for stratum, grp in cand.groupby("stratum"):
        grp = U.shuffle_candidates(grp)
        n_ok = 0
        for _, row in grp.iterrows():
            if target is not None and n_ok >= target:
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


class RelabelError(RuntimeError):
    """Raised when labels would be taken at a different snapshot than the frozen S (prereg §12.7)."""


def frozen_snapshot(f: Fetcher) -> pd.Timestamp | None:
    d = f.cache.read("snapshot", "S")
    return pd.Timestamp(d["snapshot_at"].iloc[0]) if d is not None and len(d) else None


def survival(f: Fetcher, uni: pd.DataFrame, snapshot: pd.Timestamp | None = None) -> pd.DataFrame:
    """Alive/dead at snapshot S (prereg §9 D1 primary, v1 literal, §12.8 thresholds) and at t0+90d (§10.5),
    all in one pass. S is frozen (§12.7): once set, labelling at any other time raises RelabelError."""
    frozen = frozen_snapshot(f)
    snapshot = pd.Timestamp(snapshot) if snapshot is not None else (frozen or pd.Timestamp.now(tz="UTC"))
    if frozen is not None and snapshot != frozen:
        raise RelabelError(f"snapshot S is frozen at {frozen.isoformat()}; refusing to relabel at {snapshot}")
    meta = f.pools_multi(uni["pool_address"].tolist())
    cur = meta.set_index("pool_address")[["reserve_usd", "volume_h24_usd", "pool_fee_pct"]].add_prefix("now_")
    uni = uni.drop(columns=[c for c in uni.columns if c.startswith("now_")], errors="ignore")
    uni = uni.join(cur, on="pool_address")
    uni["in_pools_multi"] = uni["pool_address"].isin(meta["pool_address"])
    now_act = [f.daily_activity(a, snapshot) for a in uni["pool_address"]]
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
    for thr in U.D1_SENSITIVITY_USD:  # §12.8
        uni[f"alive_{int(thr)}"] = [U.label_alive_threshold(v, r, thr)
                                    for v, r in zip(uni["vol30_now_usd"], uni["now_reserve_usd"])]
    uni["missing"] = ~uni["in_pools_multi"] & ~uni["ohlcv_found"]
    if frozen is None:
        f.cache.write("snapshot", "S", pd.DataFrame({"snapshot_at": [snapshot], "n_pools": [len(uni)]}),
                      "survival snapshot (prereg §12.7)", {"snapshot_at": snapshot.isoformat()})
    return uni


def provisional_alive(f: Fetcher, df: pd.DataFrame) -> pd.Series:
    """§12.2 stopping count only: D1 with 30-day volume to now and the reserve from discovery-time pools/multi.
    Never used in any analysis (labels for analysis are taken once at S)."""
    vols = [f.daily_activity(a)["vol_usd"] for a in df["pool_address"]]
    return pd.Series([U.label_alive_vol(v, r) for v, r in zip(vols, df["reserve_usd"])], index=df.index)


def pre_td_activity(f: Fetcher, uni: pd.DataFrame) -> pd.Series:
    """§12.4: A = minutes with a trade in [t0, T_d) from minute OHLCV (empty minutes are skipped by the API)."""
    out = []
    for a, t0 in zip(uni["pool_address"], uni["pool_created_at"]):
        t0 = pd.Timestamp(t0)
        td = U.decision_time(t0)
        try:
            m = f.ohlcv_window(a, t0.floor("min"), td - pd.Timedelta(1, unit="s"), "minute", 1)
            out.append(int((m["ts"] < int(td.timestamp())).sum()))
        except APIError:
            out.append(None)
    return pd.Series(out, index=uni.index, dtype="float")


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


THIN_BUCKET_MIN = 50  # prereg §12.5


def merge_thin_buckets(ratios: dict, min_n: int = THIN_BUCKET_MIN) -> dict:
    """§12.5: a bucket with < min_n pools is merged with the next older bucket (repeat while still thin); a thin
    oldest group merges downward. Quantiles are computed on the union and used for every bucket of the group."""
    labels = [b[0] for b in AGE_BUCKETS]
    groups, cur = [], []
    for lb in labels:
        cur.append(lb)
        if sum(len(ratios.get(x, ())) for x in cur) >= min_n:
            groups.append(cur)
            cur = []
    if cur:
        if groups:
            groups[-1] = groups[-1] + cur
        else:
            groups = [cur]
    out = {}
    for g in groups:
        r = pd.concat([pd.Series(ratios.get(x, []), dtype=float) for x in g], ignore_index=True)
        q = ({"q25": float(r.quantile(0.25)), "q50": float(r.median()), "q75": float(r.quantile(0.75))}
             if len(r) else {})
        for lb in g:
            out[lb] = {"n": int(len(r)), "n_own": int(len(ratios.get(lb, ()))),
                       "merged_with": [x for x in g if x != lb], **q}
    return out


LIVE_MIN_RESERVE_USD = 100.0
K_SUBRANGES = 12
K_PER_SUBRANGE = 17
K_MAX_PAGES_SUBRANGE = 15
K_MAX_CALLS = 3000
OPEN_BUCKET_MAX_H = 24 * U.DATA_DAYS_AFTER_LAUNCH  # prereg §13.1: 30 d+ sampled over [720 h, 888 h)


def is_live(df: pd.DataFrame, min_reserve: float = LIVE_MIN_RESERVE_USD) -> pd.Series:
    """Prereg §13.1: still trading at query = reserve >= $100 and volume in the last 1 h or 6 h (and 24 h volume)."""
    def col(c):
        return pd.to_numeric(df[c], errors="coerce").fillna(0.0) if c in df else pd.Series(0.0, index=df.index)
    return ((col("reserve_usd") >= min_reserve) & ((col("volume_h1_usd") > 0) | (col("volume_h6_usd") > 0))
            & (col("volume_h24_usd") > 0))


def age_subranges(lo: float, hi: float | None, n: int = K_SUBRANGES) -> list[tuple[float, float]]:
    """Equal-width age sub-ranges of a bucket (prereg §13.1); the open bucket ends at OPEN_BUCKET_MAX_H."""
    hi = OPEN_BUCKET_MAX_H if hi is None else hi
    w = (hi - lo) / n
    return [(lo + i * w, lo + (i + 1) * w) for i in range(n)]


def calibrate_by_age_live(f: Fetcher, n_sub: int = K_SUBRANGES, per_sub: int = K_PER_SUBRANGE,
                          max_pages: int = K_MAX_PAGES_SUBRANGE, max_calls: int = K_MAX_CALLS) -> dict:
    """Prereg §13.1 (v2.3 primary): k = reserve / 24 h volume over LIVE pools, drawn evenly across each bucket's age
    range (n_sub equal-width sub-ranges, the first `per_sub` live pools of each, <= max_pages pages per sub-range).
    Thin-bucket merge as §12.5. Records coverage (pools, pages, sampled ages) per bucket and sub-range."""
    dexes = ",".join(d for ds in U.STRATA.values() for d in ds)
    calls0 = f.client.calls_made
    ratios, by_dex, coverage = {}, {}, {}
    for label, lo, hi in AGE_BUCKETS:
        frames, subs = [], []
        for a, b in age_subranges(lo, hi, n_sub):
            got, page, seen_live = [], 0, set()
            for page in range(1, max_pages + 1):
                if f.client.calls_made - calls0 >= max_calls:
                    raise RuntimeError(f"k calibration call cap {max_calls} reached")
                df, _ = f.megafilter_page(page, dexes=dexes, pool_created_hour_min=round(a, 4),
                                          pool_created_hour_max=round(b, 4))
                if df.empty:
                    break
                df = df[U.in_scope(df) & is_live(df) & ~df["pool_address"].isin(seen_live)]
                seen_live |= set(df["pool_address"])
                got.append(df)
                if sum(len(x) for x in got) >= per_sub:
                    break
            d = pd.concat(got, ignore_index=True).head(per_sub) if got else pd.DataFrame()
            if len(d):
                d = d.assign(sub_lo_h=a, sub_hi_h=b)
                frames.append(d)
            subs.append({"lo_h": round(a, 3), "hi_h": round(b, 3), "pools": int(len(d)), "pages": int(page)})
        d = pd.concat(frames, ignore_index=True).drop_duplicates("pool_address") if frames else pd.DataFrame()
        ratios[label] = (d["reserve_usd"] / d["volume_h24_usd"]).tolist() if len(d) else []
        by_dex[label] = {k: int(v) for k, v in d.groupby("dex").size().items()} if len(d) else {}
        coverage[label] = {"subranges": subs, "short_subranges": sum(s["pools"] < per_sub for s in subs),
                           "sampled_age_h": [round(lo, 2), round(OPEN_BUCKET_MAX_H if hi is None else hi, 2)]}
        log.info("k bucket %s (live, %d sub-ranges): n=%d", label, n_sub, len(ratios[label]))
    buckets = merge_thin_buckets(ratios)
    for lb in buckets:
        buckets[lb]["by_dex"] = by_dex.get(lb, {})
        buckets[lb]["coverage"] = coverage.get(lb, {})
    return {"version": "v2.3", "buckets": buckets, "at": pd.Timestamp.now(tz="UTC").isoformat(),
            "method": (f"prereg §13.1: live pools (reserve >= ${LIVE_MIN_RESERVE_USD:.0f}, h1 or h6 volume > 0), "
                       f"{n_sub} equal-width age sub-ranges per bucket, first {per_sub} live pools of each, "
                       f"<= {max_pages} pages per sub-range; 30 d+ sampled up to {OPEN_BUCKET_MAX_H} h"),
            "calls": int(f.client.calls_made - calls0), "thin_bucket_min": THIN_BUCKET_MIN}


def with_v22_sensitivity(new: dict, v22: dict) -> dict:
    """calibration_age.json layout after prereg §13.3: v2.3 primary + the as-registered v2.2 calibration."""
    old = {k: v for k, v in v22.items() if k != "sensitivity_v2_2"}
    return {**new, "sensitivity_v2_2": old}


def calibrate_by_age(f: Fetcher, min_pools: int = 200, max_pages: int = 50) -> dict:
    """Prereg §11.2 / §12.5: k = reserve / 24h volume per pool-age bucket, from megafilter's age filter.

    Megafilter (all stratum DEX ids, sort=pool_created_at_desc), paging until >= min_pools in-scope pools with
    24h volume > 0, or max_pages. q25/q50/q75 per bucket after the thin-bucket merge rule.
    """
    dexes = ",".join(d for ds in U.STRATA.values() for d in ds)
    ratios, by_dex = {}, {}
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
        ratios[label] = (d["reserve_usd"] / d["volume_h24_usd"]).tolist() if len(d) else []
        by_dex[label] = d.groupby("dex").size().to_dict() if len(d) else {}
        log.info("k bucket %s: n=%d", label, len(ratios[label]))
    buckets = merge_thin_buckets(ratios)
    for lb in buckets:
        buckets[lb]["by_dex"] = by_dex.get(lb, {})
    return {"buckets": buckets, "at": pd.Timestamp.now(tz="UTC").isoformat(), "min_pools": min_pools,
            "thin_bucket_min": THIN_BUCKET_MIN}
