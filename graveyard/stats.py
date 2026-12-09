"""Metrics, survivor-bias gap and pool-bootstrap CIs (prereg §7)."""
from __future__ import annotations

import numpy as np
import pandas as pd

SEED = 20261209
METRICS = ["n", "mean_ret", "median_ret", "hit_rate", "worst_ret", "total_pnl_units", "max_dd_units"]
GAP_METRICS = ["mean_ret", "hit_rate", "worst_ret", "max_dd_units"]


def max_drawdown_units(rets_in_exit_order: np.ndarray) -> float:
    """Max drawdown of cumulative PnL (in trade-size units), starting from 0. Returned as a positive number."""
    if rets_in_exit_order.size == 0:
        return 0.0
    cum = np.concatenate([[0.0], np.cumsum(rets_in_exit_order)])
    return float(np.max(np.maximum.accumulate(cum) - cum))


def metrics(trades: pd.DataFrame) -> dict:
    if trades is None or trades.empty:
        return {m: (0 if m == "n" else np.nan) for m in METRICS}
    t = trades.sort_values("exit_ts")
    r = t["ret_net"].to_numpy(float)
    return {
        "n": int(r.size), "mean_ret": float(r.mean()), "median_ret": float(np.median(r)),
        "hit_rate": float((r > 0).mean()), "worst_ret": float(r.min()),
        "total_pnl_units": float(r.sum()), "max_dd_units": max_drawdown_units(r),
    }


def equity_curve(trades: pd.DataFrame) -> pd.DataFrame:
    t = trades.sort_values("exit_ts")
    return pd.DataFrame({"exit_ts": t["exit_ts"].to_numpy(), "cum_pnl_units": t["ret_net"].cumsum().to_numpy()})


def _weighted_metrics(r: np.ndarray, order: np.ndarray, w: np.ndarray) -> dict:
    """Metrics on trades r with integer multiplicities w (bootstrap). `order` sorts by exit time."""
    m = w > 0
    n = int(w.sum())
    if n == 0:
        return {k: np.nan for k in GAP_METRICS}
    rr = np.repeat(r[order], w[order])
    return {"mean_ret": float((r * w).sum() / n), "hit_rate": float(((r > 0) * w).sum() / n),
            "worst_ret": float(r[m].min()), "max_dd_units": max_drawdown_units(rr)}


def survivor_gap(universe: pd.DataFrame, trades: pd.DataFrame, n_boot: int = 2000, seed: int = SEED,
                 ci: float = 0.95) -> pd.DataFrame:
    """Point estimates + paired, stratified pool-bootstrap CIs for All, Survivors and gap (Surv - All).

    Resampling unit = pool in the eligible universe (pools without a trade still count toward the draw).
    """
    uni = universe[["pool_address", "stratum", "alive"]].reset_index(drop=True)
    pos = {a: i for i, a in enumerate(uni["pool_address"])}
    t = trades.copy()
    t["_i"] = t["pool_address"].map(pos)
    t = t.dropna(subset=["_i"]).astype({"_i": int})
    r = t["ret_net"].to_numpy(float)
    alive_t = t["alive"].to_numpy(bool)
    order = np.argsort(t["exit_ts"].to_numpy())
    pool_idx = t["_i"].to_numpy()

    point_all, point_surv = metrics(t), metrics(t[t["alive"]])
    rng = np.random.default_rng(seed)
    strata = [np.where(uni["stratum"].to_numpy() == s)[0] for s in uni["stratum"].unique()]
    boot = {k: np.full((n_boot, 3), np.nan) for k in GAP_METRICS}  # cols: all, surv, gap
    for b in range(n_boot):
        counts = np.zeros(len(uni), dtype=int)
        for idx in strata:
            draw = rng.integers(0, len(idx), size=len(idx))
            np.add.at(counts, idx[draw], 1)
        w = counts[pool_idx]
        ma = _weighted_metrics(r, order, w)
        ms = _weighted_metrics(r, order, np.where(alive_t, w, 0))
        for k in GAP_METRICS:
            boot[k][b] = (ma[k], ms[k], ms[k] - ma[k])
    lo_q, hi_q = (1 - ci) / 2, 1 - (1 - ci) / 2
    rows = []
    for k in GAP_METRICS:
        pa, ps = point_all[k], point_surv[k]
        for j, (label, pt) in enumerate([("all", pa), ("survivors", ps), ("gap", ps - pa)]):
            col = boot[k][:, j]
            col = col[~np.isnan(col)]
            rows.append({"metric": k, "universe": label, "estimate": pt,
                         "ci_low": float(np.quantile(col, lo_q)) if col.size else np.nan,
                         "ci_high": float(np.quantile(col, hi_q)) if col.size else np.nan})
    out = pd.DataFrame(rows)
    out.attrs.update({"n_all": point_all["n"], "n_survivors": point_surv["n"], "n_boot": n_boot, "seed": seed})
    return out
