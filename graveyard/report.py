"""Build all PUBLIC result files (prereg v1 + §10 + §11 + §12). Used by scripts/run_backtests.py and the app tests.

Public files contain aggregates and per-trade returns/costs only — never prices or candles (API terms).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from .costs import AGE_BUCKETS, CostModel
from .derived import derive_r4
from .engine import RULES, run_rule
from .lies import (INDICATIVE_N, MIN_N, NAIVE_ORDER, Resampler, choose_naive_universe, executable_pairs,
                   fallback_headline, grid_cells, win_rate_table, share_ci, shapley_table, sol_relative, stat,
                   waterfall, with_pool_weights, _ci)
from .stats import survivor_gap
from .universe import D1_SENSITIVITY_USD, ipw_weights

SIZES = (100.0, 500.0, 1000.0, 5000.0)
LAGS = (0, 1)
KQ = ("q50", "q25", "q75")  # q50 first: it defines executability (§11.7)
HEADLINE_RULE, HEADLINE_SIZE, FALLBACK_SIZE = "R4", 500.0, 100.0
PUBLIC_TRADE_COLS = ["pool_address", "stratum", "alive", "alive_t90", "cluster", "rule", "lag_bars", "size_usd",
                     "signal_ts", "entry_ts", "exit_trigger_ts", "exit_ts", "exit_reason",
                     "stopped_trading_before_exit", "executable", "ret_gross", "ret_net", "fee_pct",
                     "age_entry_h", "age_exit_h", "v24_entry_usd", "v24_exit_usd", "q_entry_usd", "q_exit_usd",
                     "fee_usd", "slippage_usd"]
LABEL_COLS = ("in_megafilter", "alive_v1_literal", "alive_100", "alive_1000", "alive_10000", "launch_volume_usd",
              "active_minutes_pre_td", "windows_drawn")
D1_DISCLOSURE = (
    '"Alive" means at least $1,000 traded in the 30 days before the snapshot and at least $1,000 of reserves. The '
    'first written rule was "any trade in the last 30 days". Before any backtest was run, a data check showed that '
    'rule counts abandoned pools as alive, because bots still send trades of a few cents to them. We changed the rule '
    'on 9 Dec 2026, recorded the change in the pre-registration (D1), and show results under the original rule and '
    'under stricter and looser thresholds below. No strategy result had been seen when the rule changed.')
D1_TOOLTIP = ("Alive = ≥ $1k volume in the last 30 days and ≥ $1k reserves. Rule revised once before any backtest; "
              "see Method.")
STATEMENTS = {
    "d1_data_informed": D1_DISCLOSURE,
    "estimand": "The cohort is young Solana pools weighted by their early (pre-entry) trading activity, i.e. pools "
                "as a trader meets them on the tape, not all launches.",
    "scope_wsol": "Pools are found through wSOL trades, so the cohort is wSOL-quoted in practice; USDC/USDT-quoted "
                  "pools number zero by design.",
    "ci_scope": "Confidence intervals are conditional on one launch quarter (Q2 2025) and do not cover other regimes.",
    "fees": "CoinGecko returned no pool fee for any of the 22,612 pools, so every swap is charged a flat 0.25% plus "
            "a $0.05 network fee. Real fees in 2025 varied by DEX and are not known here.",
    "fee_materiality": "A fee of 1% instead of 0.25% would move a round trip by about 1.5 points, small beside the "
                       "losses shown.",
    "proxy": "Reserve proxy R = k(age) x 24h volume: understates rug losses, overstates impact on CLMM/DLMM pools.",
    "k_not_monotone": "The reserve factor k is lower for pools aged 6–24 hours (0.046) than for 0–6 hours (0.18). For "
                      "pools under a day old the volume figure is volume since launch, which is smallest for the "
                      "youngest pools. The values are as sampled; nothing was smoothed.",
    "k_sensitivity": "The mean swings from +276% to +14,421% across the k quartiles. That swing measures how much "
                     "liquidity the model assumes behind impossible prints. It is not uncertainty about a real return.",
    "truncated_windows": "Every one of the 800 sampled minutes held more wSOL trades than the 600 we read. Which 600 the "
                         "API returns is not documented. The cohort is therefore pools that appear in that slice, and "
                         "inclusion probabilities are approximate.",
    "ipw": "The weighted result (+1,137%) assumes whole minutes were read. They were not, so treat it as indicative "
           "only.",
    "not_estimable": "Not estimable: fewer than 30 survivors (10 in the low-activity third; 21 at the $10k "
                     "threshold).",
    "run_once": "Results were run once, as pre-registered, and not rerun (run at commit 7972fd9, results commit "
                "442d8e7).",
}


def cost_model(cal_age: dict, q: str, **kw) -> CostModel:
    """CostModel with k by pool-age bucket for quantile q (thin buckets already merged, prereg §12.5)."""
    buckets = cal_age.get("buckets") or {}
    pairs = [(lb, buckets[lb][q]) for lb, _, _ in AGE_BUCKETS if q in buckets.get(lb, {})]
    if not pairs:
        raise ValueError("no age bucket has a calibrated k")
    return CostModel(k=pairs[0][1], k_by_age=tuple(pairs), **kw)


def public_trade_subset(trades: pd.DataFrame, rule: str = HEADLINE_RULE, size_usd: float = HEADLINE_SIZE) -> pd.DataFrame:
    """D3 / R4 FIX 8: only the headline configuration is published per trade (keeps the file < 5 MB); the full
    per-trade table stays in the private work dir."""
    if not len(trades):
        return trades
    return trades[(trades["rule"] == rule) & (trades["size_usd"] == size_usd)].reset_index(drop=True)


def _cat(frames: list) -> pd.DataFrame:
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _restrict(by_lag: dict, keep: set) -> dict:
    return {lag: (t[t["pool_address"].isin(keep)].copy() if len(t) else t) for lag, t in by_lag.items()}


def _keep(by_lag: dict) -> set:
    return set(by_lag[0]["pool_address"]) if len(by_lag[0]) else set()


def _gap(trades: pd.DataFrame, rs: Resampler, col: str, alive_col: str, value: str) -> dict:
    ps, bs, ns = stat(trades, rs, col, True, 0, alive_col, value)
    pa, ba, na = stat(trades, rs, col, False, 0, alive_col, value)
    e = _ci(bs - ba, ps - pa, min(ns, na))
    return {"estimate": e.estimate, "ci_low": e.ci_low, "ci_high": e.ci_high, "n_survivors": ns, "n_all": na,
            "estimable": e.estimable, "indicative": e.indicative}


def build_report(uni_full: pd.DataFrame, load: Callable[[dict], pd.DataFrame], cal_age: dict, res: Path,
                 n_boot: int = 2000, quick: bool = False, provenance: dict | None = None,
                 sol_ohlcv: pd.DataFrame | None = None, sol_pool: str | None = None,
                 ulog: pd.DataFrame | None = None, sampling: dict | None = None,
                 private_dir: Path | None = None) -> dict:
    res.mkdir(parents=True, exist_ok=True)
    full = uni_full
    uni = uni_full[~uni_full["missing"]].reset_index(drop=True) if "missing" in uni_full else uni_full
    labels = [c for c in LABEL_COLS if c in uni]
    rs = Resampler(uni, n_boot, unit="cluster")
    rs_pool = Resampler(uni, n_boot, unit="pool")
    sizes = (FALLBACK_SIZE, HEADLINE_SIZE) if quick else SIZES
    kqs = ("q50",) if quick else KQ

    def run(rule, cm, size, dead_exit="last_price") -> dict:
        out = {}
        for lag in LAGS:
            t = run_rule(uni, load, rule, cm, size, dead_exit, lag)
            if len(t) and labels:
                t = t.merge(uni[["pool_address", *labels]], on="pool_address", how="left")
                for c in (c for c in t.columns if c.startswith("alive") or c == "in_megafilter"):
                    t[c] = t[c].fillna(False).astype(bool)
            out[lag] = t
        return out

    # ---- pass 1: q50 runs, executability and both-lag pairing (§11.7, §12.10) ----
    cm50 = cost_model(cal_age, "q50")
    paired, exec_rows = {}, []
    for rule in RULES.values():
        for size in sizes:
            by_lag, counts = executable_pairs(run(rule, cm50, size))
            paired[(rule.id, size)] = by_lag
            exec_rows.append({"rule": rule.id, "size_usd": size, **counts})
    exec_df = pd.DataFrame(exec_rows)

    # ---- headline size (§12.9) and naive universe (§12.3), applied mechanically ----
    r4 = exec_df[(exec_df.rule == HEADLINE_RULE) & (exec_df.size_usd == HEADLINE_SIZE)]
    ne_share = float(r4["not_executable_share"].iloc[0]) if len(r4) else float("nan")
    headline_size = FALLBACK_SIZE if (not np.isnan(ne_share) and ne_share > 0.5) else HEADLINE_SIZE
    hl = paired.get((HEADLINE_RULE, headline_size), {0: pd.DataFrame(), 1: pd.DataFrame()})
    n_by_col = {c: int(hl[0][c].fillna(False).astype(bool).sum()) if len(hl[0]) and c in hl[0] else 0
                for c, _ in NAIVE_ORDER}
    naive_col = choose_naive_universe(n_by_col)
    alive_col = naive_col or "alive"

    # ---- pass 2: grid, waterfalls, Shapley, bracket ----
    grid, wfs, shaps, brackets, public_trades = [], [], [], [], []
    for rule in RULES.values():
        for size in sizes:
            by50 = paired[(rule.id, size)]
            keep = _keep(by50)
            keys = {"rule": rule.id, "size_usd": size}
            ex = exec_df[(exec_df.rule == rule.id) & (exec_df.size_usd == size)].iloc[0]
            exk = {"not_executable_share": ex.not_executable_share, "one_lag_only_pools": ex.one_lag_only_pools}
            for kname in kqs:
                by_lag = by50 if kname == "q50" else _restrict(run(rule, cost_model(cal_age, kname), size), keep)
                for lag, tr in by_lag.items():
                    if len(tr):
                        grid += grid_cells(tr, rs, {**keys, "lag_bars": lag, "k_q": kname}, alive_col)
                if not keep:
                    continue
                if kname == "q50":
                    wfs.append(waterfall(by_lag, rs, alive_col).assign(**keys, **exk, variant="primary"))
                    shaps.append(shapley_table(by_lag, rs, alive_col).assign(**keys, variant="primary"))
                    for t in by_lag.values():
                        public_trades.append(t[PUBLIC_TRADE_COLS])
                    tl = _restrict(run(rule, cm50, size, "total_loss"), keep)
                    for label, trades, col in (("gross", by_lag[1], "ret_gross"), ("net", by_lag[1], "ret_net"),
                                               ("net_dead_minus_100", tl[1], "ret_net")):
                        p, b, n = stat(trades, rs, col, False, 0, alive_col)
                        lo, hi = (np.nanquantile(b, [0.025, 0.975]) if n >= MIN_N else (np.nan, np.nan))
                        brackets.append({**keys, "bound": label, "estimate": p if n >= MIN_N else np.nan,
                                         "ci_low": lo, "ci_high": hi, "n": n, "indicative": MIN_N <= n < INDICATIVE_N})
                    if rule.id == HEADLINE_RULE and size == headline_size:
                        wfs.append(waterfall(tl, rs, alive_col).assign(**keys, **exk, variant="dead_exit_total_loss"))
                elif rule.id == HEADLINE_RULE and size == headline_size:
                    wfs.append(waterfall(by_lag, rs, alive_col).assign(**keys, **exk, variant=f"k_{kname}"))
            print(f"{rule.id} ${size:.0f}: waterfall pools={len(keep)}", flush=True)

    # ---- secondaries at the headline size ----
    hs = headline_size
    hk = {"rule": HEADLINE_RULE, "size_usd": hs}
    d1_rows, tercile_rows = [], []
    if _keep(hl):
        ex = exec_df[(exec_df.rule == HEADLINE_RULE) & (exec_df.size_usd == hs)].iloc[0]
        exk = {"not_executable_share": ex.not_executable_share, "one_lag_only_pools": ex.one_lag_only_pools}
        for c, _ in NAIVE_ORDER:  # §12.3: every naive universe reported
            if c in hl[0] and c != alive_col:
                wfs.append(waterfall(hl, rs, c).assign(**hk, **exk, variant=f"naive_{c}"))
        wfs.append(waterfall(hl, rs_pool, alive_col).assign(**hk, **exk, variant="pool_bootstrap"))
        # §12.8 D1 sensitivity: survivor count and R4 gap under each definition
        for c in ("alive_v1_literal", *[f"alive_{int(t)}" for t in D1_SENSITIVITY_USD], "alive_t90", "in_megafilter"):
            if c not in hl[0]:
                continue
            bl = hl
            for view, lag, col in (("gross_on_time", 0, "ret_gross"), ("honest", 1, "ret_net")):
                for value in ("mean", "median"):
                    d1_rows.append({"definition": c, "view": view, "metric": value,
                                    **_gap(bl[lag], rs, col, c, value)})
        # §12.4 secondaries: IPW-weighted waterfall levels, gap by tercile of pre-T_d volume
        if "active_minutes_pre_td" in uni and "windows_drawn" in uni and uni["active_minutes_pre_td"].notna().any():
            w = ipw_weights(uni["active_minutes_pre_td"].fillna(1), int(uni["windows_drawn"].iloc[0]))
            rs_w = with_pool_weights(rs, dict(zip(uni["pool_address"], w)))
            wfs.append(waterfall(hl, rs_w, alive_col, fragility=False).assign(**hk, **exk, variant="ipw"))
        if "launch_volume_usd" in hl[1]:
            vol = uni.set_index("pool_address")["launch_volume_usd"]
            terc = pd.qcut(vol.rank(method="first"), 3, labels=["low", "mid", "high"])
            for tname in ("low", "mid", "high"):
                pools = set(terc[terc == tname].index)
                for view, lag, col in (("gross_on_time", 0, "ret_gross"), ("honest", 1, "ret_net")):
                    t = hl[lag][hl[lag]["pool_address"].isin(pools)]
                    for value in ("mean", "median"):
                        tercile_rows.append({"tercile": tname, "view": view, "metric": value,
                                             **_gap(t, rs, col, alive_col, value)})
    for rule in RULES.values():
        bl = paired.get((rule.id, hs))
        if not bl or not _keep(bl):
            continue
        # D3: the flat-0.25% fee sensitivity is withdrawn (every pool's fee is null -> identical by construction)
        v22 = cal_age.get("sensitivity_v2_2") or {}
        if v22.get("buckets"):  # prereg §13.3: as-registered v2.2 k, same pools as the primary
            kv = _restrict(run(rule, cost_model(v22, "q50"), hs), _keep(bl))
            if all(len(t) for t in kv.values()):
                wfs.append(waterfall(kv, rs, alive_col).assign(rule=rule.id, size_usd=hs, variant="k_v2_2"))
        if sol_ohlcv is not None and len(sol_ohlcv):
            sr = {lag: sol_relative(t, sol_ohlcv) for lag, t in bl.items()}
            wfs.append(waterfall(sr, rs, alive_col).assign(rule=rule.id, size_usd=hs, variant="sol_relative"))

    grid_df = pd.DataFrame(grid)
    _cat(wfs).to_parquet(res / "waterfall.parquet", index=False)
    _cat(shaps).to_parquet(res / "shapley.parquet", index=False)
    grid_df.to_parquet(res / "grid.parquet", index=False)
    pd.DataFrame(brackets).to_parquet(res / "bracket.parquet", index=False)
    exec_df.to_csv(res / "executability.csv", index=False)
    pd.DataFrame(d1_rows).to_csv(res / "d1_sensitivity.csv", index=False)
    pd.DataFrame(tercile_rows).to_csv(res / "activity_terciles.csv", index=False)
    allt = _cat(public_trades)
    if private_dir is not None:  # private: every rule x size
        allt.to_parquet(Path(private_dir) / "trades_full.parquet", index=False)
    public_trade_subset(allt, HEADLINE_RULE, headline_size).to_parquet(res / "trades_public.parquet", index=False)
    if len(grid_df):
        win_rate_table(grid_df).to_csv(res / "win_rate_table.csv", index=False)  # R4 FIX 3

    v1 = []
    for (rid, size), bl in paired.items():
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
    cols += [c for c in ("alive_100", "alive_10000", "in_megafilter") if c in uni]
    pub = uni[cols].assign(days_to_last_trade=days_active.round(1))
    pub.to_parquet(res / "universe_public.parquet", index=False)
    pub.drop(columns=["days_to_last_trade"]).to_csv(res / "cohort.csv", index=False)

    headline = fallback_headline(hl[1]) if _keep(hl) else {"n": 0}
    headline.update({"headline_rule": HEADLINE_RULE, "headline_size_usd": headline_size,
                     "not_executable_share_at_500": ne_share,
                     "headline_size_rule": "prereg §12.9: $100 if more than 50% of R4 trades are not executable at $500",
                     "naive_universe": naive_col, "naive_universe_n": n_by_col,
                     "naive_universe_rule": "prereg §12.3: D1, then megafilter-visible, then t0+90d, then fallback"})
    # §12.12 missing pools from the sampling log
    lg = ulog if ulog is not None else pd.DataFrame(columns=["status", "stratum"])
    miss = lg[lg["status"].astype(str).str.match(r"^(no_ohlcv|ohlcv_error_)")] if len(lg) else lg
    headline["missing_pools_lower_bound"] = int(len(miss)) + (int(full["missing"].sum()) if "missing" in full else 0)
    headline["missing_by_stratum"] = miss.groupby("stratum").size().astype(int).to_dict() if len(miss) else {}
    headline["unresolved_discovered_pools"] = int((sampling or {}).get("unresolved_pools", 0))
    if "in_megafilter" in uni:  # §12.13, cluster-bootstrap CIs on the full cohort
        mf = uni.assign(in_megafilter=uni["in_megafilter"].fillna(False).astype(bool))
        dead, alive = share_ci(mf, rs, "in_megafilter", ~mf["alive"]), share_ci(mf, rs, "in_megafilter", mf["alive"])
        headline["naive_universe_share"] = float(mf["in_megafilter"].mean())
        headline["naive_share_dead"], headline["naive_share_alive"] = dead["share"], alive["share"]
        headline["megafilter_finding"] = {"dead": dead, "alive": alive, "queried": str(uni["snapshot_at"].iloc[0])[:10],
                                          "text": (f"Of {dead['n']:,} Solana pools from Q2 2025 that no longer trade, "
                                                   f"a megafilter query for their launch hour returned {dead['k']:,} "
                                                   f"({dead['share']:.1%}). Of {alive['n']:,} that still trade, it "
                                                   f"returned {alive['k']:,}. Queried "
                                                   f"{str(uni['snapshot_at'].iloc[0])[:10]}; pools found through "
                                                   "CoinGecko's historical trades endpoint.")}
    headline["statements"] = STATEMENTS
    headline["d1_tooltip"] = D1_TOOLTIP
    if sampling:
        headline["sampling"] = {k: sampling.get(k) for k in ("windows_drawn", "stopped", "truncated_windows",
                                                             "usdc_usdt_quoted_pools", "snapshot_S")}
    (res / "headline.json").write_text(json.dumps(headline, indent=2, default=float))

    meta = {**(provenance or {}), "k_by_age": cal_age, "sol_reference_pool": sol_pool, "n_pools": int(len(uni)),
            "n_alive": int(uni["alive"].sum()), "n_alive_t90": int(uni["alive_t90"].sum()),
            "n_clusters": int(uni["cluster"].nunique()), "snapshot_at": str(uni["snapshot_at"].iloc[0]),
            "headline_size_usd": headline_size, "naive_universe": naive_col,
            "n_boot": n_boot, "quick": quick, "run_at": pd.Timestamp.now(tz="UTC").isoformat()}
    (res / "run_meta.json").write_text(json.dumps(meta, indent=2, default=str))
    if (res / "trades_public.parquet").exists() and len(pd.read_parquet(res / "trades_public.parquet")):
        derive_r4(res)  # R4 / D3 derived tables (win rates, artefact counts); no new numbers
    return meta
