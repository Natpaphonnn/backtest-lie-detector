"""Build all PUBLIC result files (prereg v1 + §10 + §11). Used by scripts/run_backtests.py and the app tests.

Public files contain aggregates and per-trade returns/costs only — never prices or candles (API terms).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from .costs import AGE_BUCKETS, CostModel
from .engine import RULES, run_rule
from .lies import (INDICATIVE_N, MIN_N, Resampler, executable_pairs, fallback_headline, grid_cells, haircut_table,
                   shapley_table, sol_relative, stat, waterfall)
from .stats import survivor_gap

SIZES = (100.0, 500.0, 1000.0, 5000.0)
LAGS = (0, 1)
KQ = ("q50", "q25", "q75")  # q50 first: it defines executability (§11.7)
PUBLIC_TRADE_COLS = ["pool_address", "stratum", "alive", "alive_t90", "cluster", "rule", "lag_bars", "size_usd",
                     "signal_ts", "entry_ts", "exit_trigger_ts", "exit_ts", "exit_reason",
                     "stopped_trading_before_exit", "executable", "ret_gross", "ret_net", "fee_pct",
                     "age_entry_h", "age_exit_h", "v24_entry_usd", "v24_exit_usd", "q_entry_usd", "q_exit_usd",
                     "fee_usd", "slippage_usd"]
STATEMENTS = {
    "d1_data_informed": "The alive/dead rule (D1) was changed after a pre-backtest probe showed dust trades keep dead "
                        "pools 'trading'; it was fixed before any backtest was run.",
    "ci_scope": "Confidence intervals are conditional on one launch quarter (Q2 2025) and do not cover other regimes.",
    "fees": "pool_fee_percentage is today's fee, not the 2025 fee; a flat 0.25% fee rerun is shown as sensitivity.",
    "proxy": "Reserve proxy R = k(age) x 24h volume: understates rug losses, overstates impact on CLMM/DLMM pools.",
}


def cost_model(cal_age: dict, q: str, **kw) -> CostModel:
    """CostModel with k by pool-age bucket for quantile q. A bucket with < MIN_N calibration pools borrows the
    nearest younger bucket that has enough; the scalar fallback is the youngest usable bucket."""
    pairs, last = [], None
    for label, _, _ in AGE_BUCKETS:
        b = (cal_age.get("buckets") or {}).get(label, {})
        if b.get("n", 0) >= MIN_N:
            last = b[q]
        if last is not None:
            pairs.append((label, last))
    if not pairs:
        raise ValueError("no age bucket has enough pools to calibrate k")
    return CostModel(k=pairs[0][1], k_by_age=tuple(pairs), **kw)


def _shap(by_lag, rs, **keys) -> pd.DataFrame:
    return shapley_table(by_lag, rs).assign(**keys)


def build_report(uni_full: pd.DataFrame, load: Callable[[dict], pd.DataFrame], cal_age: dict, res: Path,
                 n_boot: int = 2000, quick: bool = False, provenance: dict | None = None,
                 sol_ohlcv: pd.DataFrame | None = None, sol_pool: str | None = None) -> dict:
    res.mkdir(parents=True, exist_ok=True)
    full = uni_full
    uni = uni_full[~uni_full["missing"]].reset_index(drop=True) if "missing" in uni_full else uni_full
    rs = Resampler(uni, n_boot, unit="cluster")
    rs_pool = Resampler(uni, n_boot, unit="pool")
    sizes = (500.0,) if quick else SIZES
    kqs = ("q50",) if quick else KQ

    grid, wfs, shaps, brackets, public_trades, exec_rows = [], [], [], [], [], []
    primary: dict = {}
    for rule in RULES.values():
        for size in sizes:
            bad: set | None = None
            for kname in kqs:
                cm = cost_model(cal_age, kname)
                raw = {lag: run_rule(uni, load, rule, cm, size, "last_price", lag) for lag in LAGS}
                if kname == "q50":
                    by_lag, counts = executable_pairs(raw)
                    bad = {a for t in raw.values() if len(t) for a in t.loc[~t["executable"], "pool_address"]}
                    exec_rows.append({"rule": rule.id, "size_usd": size, **counts})
                else:  # same pools as q50 so the k sensitivity changes k only
                    by_lag = {lag: t[~t["pool_address"].isin(bad or set())] if len(t) else t for lag, t in raw.items()}
                for lag, tr in by_lag.items():
                    if len(tr):
                        grid += grid_cells(tr, rs, {"rule": rule.id, "size_usd": size, "lag_bars": lag, "k_q": kname})
                if any(len(t) == 0 for t in by_lag.values()):
                    print(f"{rule.id} ${size:.0f} {kname}: a lag variant has no trades; waterfall skipped")
                    continue
                keys = {"rule": rule.id, "size_usd": size}
                if kname == "q50":
                    wfs.append(waterfall(by_lag, rs).assign(**keys, variant="primary"))
                    shaps.append(_shap(by_lag, rs, **keys, variant="primary"))
                    for t in by_lag.values():
                        public_trades.append(t[PUBLIC_TRADE_COLS])
                    primary[(rule.id, size)] = by_lag
                    # bracket (§11.4): honest under gross / net / dead exit = -100%
                    tl_raw = {lag: run_rule(uni, load, rule, cm, size, "total_loss", lag) for lag in LAGS}
                    tl = {lag: t[~t["pool_address"].isin(bad or set())] if len(t) else t for lag, t in tl_raw.items()}
                    for label, trades, col in (("gross", by_lag[1], "ret_gross"), ("net", by_lag[1], "ret_net"),
                                               ("net_dead_minus_100", tl[1], "ret_net")):
                        p, b, n = stat(trades, rs, col)
                        lo, hi = (np.nanquantile(b, [0.025, 0.975]) if n >= MIN_N else (np.nan, np.nan))
                        brackets.append({**keys, "bound": label, "estimate": p if n >= MIN_N else np.nan,
                                         "ci_low": lo, "ci_high": hi, "n": n, "indicative": MIN_N <= n < INDICATIVE_N})
                    if rule.id == "R4" and size == 500.0:
                        wfs.append(waterfall(tl, rs).assign(**keys, variant="dead_exit_total_loss"))
                elif rule.id == "R4" and size == 500.0:
                    wfs.append(waterfall(by_lag, rs).assign(**keys, variant=f"k_{kname}"))
                print(f"{rule.id} ${size:.0f} {kname}: trades lag0={len(by_lag[0])} lag1={len(by_lag[1])}", flush=True)

    # secondaries (§10.4, §10.5, §11.9, §11.10b)
    if ("R4", 500.0) in primary:
        bl = primary[("R4", 500.0)]
        k = {"rule": "R4", "size_usd": 500.0}
        wfs.append(waterfall(bl, rs, alive_col="alive_t90").assign(**k, variant="alive_t90"))
        wfs.append(waterfall(bl, rs_pool).assign(**k, variant="pool_bootstrap"))
    for rule in RULES.values():
        if (rule.id, 500.0) not in primary:
            continue
        keep = set(primary[(rule.id, 500.0)][0]["pool_address"]) | set(primary[(rule.id, 500.0)][1]["pool_address"])
        cm_flat = cost_model(cal_age, "q50", flat_fee_pct=0.25)
        ff = {lag: run_rule(uni, load, rule, cm_flat, 500.0, "last_price", lag) for lag in LAGS}
        ff = {lag: t[t["pool_address"].isin(keep)] if len(t) else t for lag, t in ff.items()}
        if all(len(t) for t in ff.values()):
            wfs.append(waterfall(ff, rs).assign(rule=rule.id, size_usd=500.0, variant="flat_fee_0.25"))
        if sol_ohlcv is not None and len(sol_ohlcv):
            sr = {lag: sol_relative(t, sol_ohlcv) for lag, t in primary[(rule.id, 500.0)].items()}
            wfs.append(waterfall(sr, rs).assign(rule=rule.id, size_usd=500.0, variant="sol_relative"))

    grid_df = pd.DataFrame(grid)
    pd.concat(wfs, ignore_index=True).to_parquet(res / "waterfall.parquet", index=False)
    pd.concat(shaps, ignore_index=True).to_parquet(res / "shapley.parquet", index=False)
    grid_df.to_parquet(res / "grid.parquet", index=False)
    pd.DataFrame(brackets).to_parquet(res / "bracket.parquet", index=False)
    pd.DataFrame(exec_rows).to_csv(res / "executability.csv", index=False)
    pd.concat(public_trades, ignore_index=True).to_parquet(res / "trades_public.parquet", index=False)
    haircut_table(grid_df).to_csv(res / "haircut.csv", index=False)

    v1 = []
    for (rid, size), bl in primary.items():
        if size == 500.0 and len(bl[0]):
            g = survivor_gap(uni, bl[0], n_boot=n_boot)
            g["rule"], g["n_all"], g["n_survivors"] = rid, g.attrs["n_all"], g.attrs["n_survivors"]
            v1.append(g)
    if v1:
        pd.concat(v1, ignore_index=True).to_parquet(res / "survivor_gap_v1.parquet", index=False)

    # public cohort list (addresses + status, no prices) and universe aggregates
    days_active = ((pd.to_datetime(uni["last_trade_day"], utc=True) - pd.to_datetime(uni["pool_created_at"], utc=True))
                   .dt.total_seconds() / 86400)
    cols = ["pool_address", "stratum", "dex", "cluster", "pool_created_at", "alive", "alive_t90", "alive_v1_literal"]
    cols += ["in_megafilter"] if "in_megafilter" in uni else []
    pub = uni[cols].assign(days_to_last_trade=days_active.round(1))
    pub.to_parquet(res / "universe_public.parquet", index=False)
    pub.drop(columns=["days_to_last_trade"]).to_csv(res / "cohort.csv", index=False)

    headline = fallback_headline(primary[("R4", 500.0)][0]) if ("R4", 500.0) in primary else {}
    headline["missing_pools_lower_bound"] = int(full["missing"].sum()) if "missing" in full else 0
    headline["missing_by_stratum"] = (full.groupby("stratum")["missing"].sum().astype(int).to_dict()
                                      if "missing" in full else {})
    if "in_megafilter" in uni:
        headline["naive_universe_share"] = float(uni["in_megafilter"].mean())
        headline["naive_share_alive"] = float(uni.loc[uni["alive"], "in_megafilter"].mean()) if uni["alive"].any() else None
        headline["naive_share_dead"] = float(uni.loc[~uni["alive"], "in_megafilter"].mean()) if (~uni["alive"]).any() else None
    headline["statements"] = STATEMENTS
    (res / "headline.json").write_text(json.dumps(headline, indent=2, default=float))

    meta = {**(provenance or {}), "k_by_age": cal_age, "sol_reference_pool": sol_pool, "n_pools": int(len(uni)),
            "n_alive": int(uni["alive"].sum()), "n_alive_t90": int(uni["alive_t90"].sum()),
            "n_clusters": int(uni["cluster"].nunique()), "snapshot_at": str(uni["snapshot_at"].iloc[0]),
            "n_boot": n_boot, "quick": quick, "run_at": pd.Timestamp.now(tz="UTC").isoformat()}
    (res / "run_meta.json").write_text(json.dumps(meta, indent=2, default=str))
    return meta
