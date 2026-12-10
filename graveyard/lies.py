"""'Backtest Lie Detector' statistics (prereg §10 as amended by §11, v2.1).

All statistics are over trades (one trade per pool per rule), resampled by sampling CLUSTER (stratum x
sampling window) within stratum, or by pool (secondary). One resample matrix is shared by every statistic,
so every comparison (waterfall steps, survivors vs all, Shapley shares) is paired.

Corrections (switches): dead pools (survivorship), fees & slippage (costs), 1 h late (execution lag).
"After all three corrections (pre-registered)" = all three applied (formerly "honest", renamed in D3). Removing top trades is a FRAGILITY check, not a correction (§11.3).
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

SEED = 20261209
MIN_N = 30            # §10.4 / §11.5 reporting floor -> "not estimable"
INDICATIVE_N = 100    # §11.5: mean gaps with n < 100 are "indicative"
TOP_K = 5             # §10.1 / §11.3 fragility bar
CORRECTIONS = ("dead_pools", "costs", "late_1h")
CORRECTION_LABELS = {"dead_pools": "+ dead pools", "costs": "+ fees & slippage", "late_1h": "+ 1 h late"}


class Resampler:
    """Integer multiplicity matrix W (n_boot x n_pools) from a stratified cluster (or pool) bootstrap."""

    def __init__(self, universe: pd.DataFrame, n_boot: int = 2000, seed: int = SEED, unit: str = "cluster"):
        u = universe.reset_index(drop=True)
        self.pools = u["pool_address"].tolist()
        self.pos = {a: i for i, a in enumerate(self.pools)}
        self.n_boot, self.unit = n_boot, unit
        rng = np.random.default_rng(seed)
        W = np.zeros((n_boot, len(u)), dtype=np.int32)
        groups = u["cluster"] if unit == "cluster" and "cluster" in u else u["pool_address"]
        for _, sub in u.groupby("stratum"):
            ids = groups.loc[sub.index]
            cl_names = ids.unique()
            members = [sub.index[ids.to_numpy() == c].to_numpy() for c in cl_names]
            draws = rng.integers(0, len(cl_names), size=(n_boot, len(cl_names)))
            for ci, mem in enumerate(members):
                cnt = (draws == ci).sum(axis=1)  # times cluster ci drawn in each resample
                W[:, mem] += cnt[:, None].astype(np.int32)
        self.W = W

    def weights_for(self, pool_addresses) -> np.ndarray:
        idx = np.array([self.pos[a] for a in pool_addresses], dtype=int)
        return self.W[:, idx] if idx.size else np.zeros((self.n_boot, 0), dtype=np.int32)


# ---------------------------------------------------------------- core weighted statistics

def drop_count(n, drop) -> np.ndarray | int:
    """Number of top trades to remove: an int, or '1pct' = ceil(1% of n) (§11.3)."""
    if drop == "1pct":
        return np.ceil(0.01 * np.asarray(n, dtype=float)).astype(int)
    return drop


def _mean_drop_top(x: np.ndarray, r: np.ndarray, w: np.ndarray, drop) -> np.ndarray:
    """Weighted mean of x after removing the `drop` highest-r units (respecting multiplicity), per weight row.
    `drop` is an int, '1pct', or an int array (one per row). Returns (B,), NaN where nothing is left."""
    if x.size == 0:
        return np.full(w.shape[0], np.nan)
    tot_n = w.sum(axis=1).astype(float)
    tot_s = (w * x).sum(axis=1).astype(float)
    k = drop_count(tot_n, drop)
    k = np.broadcast_to(np.asarray(k), tot_n.shape)
    if np.any(k > 0):
        order = np.argsort(-r, kind="stable")
        ws, xs = w[:, order], x[order]
        cw = np.cumsum(ws, axis=1)
        prev = np.concatenate([np.zeros((w.shape[0], 1)), cw[:, :-1]], axis=1)
        kk = k[:, None]
        removed = np.clip(np.minimum(cw, kk) - np.minimum(prev, kk), 0, None)
        tot_s = tot_s - (removed * xs).sum(axis=1)
        tot_n = tot_n - removed.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(tot_n > 0, tot_s / tot_n, np.nan)


def _weighted_median(x: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Lower weighted median per row of integer weights w (B, n)."""
    if x.size == 0:
        return np.full(w.shape[0], np.nan)
    order = np.argsort(x, kind="stable")
    xs, cw = x[order], np.cumsum(w[:, order], axis=1)
    tot = cw[:, -1]
    idx = np.argmax(cw >= (tot[:, None] + 1) // 2, axis=1)
    return np.where(tot > 0, xs[idx], np.nan)


@dataclass
class Est:
    estimate: float
    ci_low: float
    ci_high: float
    n: int
    estimable: bool
    indicative: bool

    def as_dict(self, prefix: str = "") -> dict:
        return {f"{prefix}estimate": self.estimate, f"{prefix}ci_low": self.ci_low, f"{prefix}ci_high": self.ci_high,
                f"{prefix}n": self.n, f"{prefix}estimable": self.estimable, f"{prefix}indicative": self.indicative}


def _ci(boot: np.ndarray, point: float, n: int, ci: float = 0.95) -> Est:
    b = boot[~np.isnan(boot)]
    lo, hi = (np.quantile(b, [(1 - ci) / 2, 1 - (1 - ci) / 2]) if b.size else (np.nan, np.nan))
    ok = n >= MIN_N
    return Est(point if ok else np.nan, float(lo) if ok else np.nan, float(hi) if ok else np.nan, int(n), ok,
               bool(ok and n < INDICATIVE_N))


def stat(trades: pd.DataFrame, rs: Resampler, col: str = "ret_net", survivors_only: bool = False,
         drop=0, alive_col: str = "alive", value: str = "mean") -> tuple[float, np.ndarray, int]:
    """Point estimate, bootstrap draws and n for mean / hit rate / median over a trade subset."""
    t = trades[trades[alive_col]] if survivors_only else trades
    r = t[col].to_numpy(float)
    w = rs.weights_for(t["pool_address"])
    pw = getattr(rs, "point_w", None)
    ones = (pw[[rs.pos[a] for a in t["pool_address"]]][None, :] if pw is not None
            else np.ones((1, len(t)), dtype=np.int32))
    if value == "median":
        point = float(_weighted_median(r, ones)[0]) if len(t) else np.nan
        return point, _weighted_median(r, w), len(t)
    x = (r > 0).astype(float) if value == "hit" else r
    point = float(_mean_drop_top(x, r, ones, drop)[0]) if len(t) else np.nan
    n = max(0, len(t) - int(drop_count(len(t), drop)))
    return point, _mean_drop_top(x, r, w, drop), n


mean_stat = stat  # backwards-compatible name


# ---------------------------------------------------------------- executability (§11.7)

def executable_pairs(trades_by_lag: dict[int, pd.DataFrame]) -> tuple[dict[int, pd.DataFrame], dict]:
    """§11.7 + §12.10: drop pools whose entry is not executable in ANY lag run, then keep only pools that trade
    under every lag, so every waterfall step uses the same pools. Returns the filtered runs and counts."""
    any_entry, bad = set(), set()
    for t in trades_by_lag.values():
        if len(t):
            any_entry |= set(t["pool_address"])
            if "executable" in t:
                bad |= set(t.loc[~t["executable"], "pool_address"])
    keep = None
    for t in trades_by_lag.values():
        ids = set(t["pool_address"]) if len(t) else set()
        keep = ids if keep is None else keep & ids
    keep = (keep or set()) - bad
    out = {lag: (t[t["pool_address"].isin(keep)].copy() if len(t) else t) for lag, t in trades_by_lag.items()}
    n_any = len(any_entry)
    counts = {"pools_with_entry": n_any, "not_executable_pools": len(bad),
              "not_executable_share": (len(bad) / n_any) if n_any else float("nan"),
              "one_lag_only_pools": len(any_entry - bad - keep), "waterfall_pools": len(keep),
              **{f"trades_lag{lag}": int(len(t)) for lag, t in out.items()}}
    return out, counts


def with_pool_weights(rs: "Resampler", w_by_pool: dict) -> "Resampler":
    """Copy of a resampler whose multiplicities are scaled by per-pool weights (§12.4 IPW secondary).
    Use only for means without top-trade removal."""
    new = object.__new__(Resampler)
    new.__dict__.update(rs.__dict__)
    wv = np.array([w_by_pool.get(a, 1.0) for a in rs.pools], dtype=float)
    new.W = rs.W * wv[None, :]
    new.point_w = wv
    return new


def share_ci(universe: pd.DataFrame, rs: "Resampler", col: str, mask: pd.Series) -> dict:
    """Share of `col` (bool) within the masked pools, with a cluster-bootstrap CI (§12.13)."""
    u = universe[mask.to_numpy()]
    x = u[col].to_numpy(float)
    w = rs.weights_for(u["pool_address"])
    with np.errstate(invalid="ignore", divide="ignore"):
        b = (w * x).sum(axis=1) / w.sum(axis=1)
    lo, hi = np.nanquantile(b, [0.025, 0.975]) if len(u) else (np.nan, np.nan)
    return {"k": int(x.sum()), "n": int(len(u)), "share": float(x.mean()) if len(u) else np.nan,
            "ci_low": float(lo), "ci_high": float(hi)}


NAIVE_ORDER = (("alive", "Alive today (D1)"), ("in_megafilter", "Returned by megafilter today"),
               ("alive_t90", "Alive at t0 + 90 d"))


def choose_naive_universe(n_by_col: dict) -> str | None:
    """§12.3: first definition (in fixed order) with >= 30 survivors in the headline waterfall; None = fallback."""
    for col, _ in NAIVE_ORDER:
        if n_by_col.get(col, 0) >= MIN_N:
            return col
    return None


# ---------------------------------------------------------------- switch combinations, waterfall, Shapley

def _combo_key(applied: frozenset) -> tuple[int, bool, str]:
    """Applied corrections -> (lag, survivors_only, column)."""
    return (1 if "late_1h" in applied else 0, "dead_pools" not in applied,
            "ret_net" if "costs" in applied else "ret_gross")


def combo_values(trades_by_lag: dict[int, pd.DataFrame], rs: Resampler, alive_col: str = "alive",
                 drop=0) -> dict[frozenset, tuple[float, np.ndarray, int]]:
    """Mean return for all 8 on/off combinations of the three corrections (paired draws)."""
    out = {}
    for k in range(4):
        for applied in itertools.combinations(CORRECTIONS, k):
            fs = frozenset(applied)
            lag, surv, col = _combo_key(fs)
            out[fs] = stat(trades_by_lag[lag], rs, col, surv, drop, alive_col)
    return out


def attribution(vals: dict[frozenset, tuple[float, np.ndarray, int]]) -> pd.DataFrame:
    """Shapley share of each correction (average contribution over the 6 orderings, computed per resample ->
    paired CIs) and the min-max whisker of its point contribution across orderings (§11.11)."""
    rows = []
    perms = list(itertools.permutations(CORRECTIONS))
    n_min = min(v[2] for v in vals.values())
    for c in CORRECTIONS:
        pts, boots = [], []
        for perm in perms:
            before = frozenset(perm[:perm.index(c)])
            after = before | {c}
            pts.append(vals[after][0] - vals[before][0])
            boots.append(vals[after][1] - vals[before][1])
        shap = _ci(np.mean(boots, axis=0), float(np.mean(pts)), n_min)
        rows.append({"correction": c, "label": CORRECTION_LABELS[c], **shap.as_dict("shapley_"),
                     "whisker_min": float(np.min(pts)), "whisker_max": float(np.max(pts))})
    return pd.DataFrame(rows)


WATERFALL_ORDER = ("dead_pools", "costs", "late_1h")  # fixed display order (§11.3)


def waterfall(trades_by_lag: dict[int, pd.DataFrame], rs: Resampler, alive_col: str = "alive",
              fragility: bool = True) -> pd.DataFrame:
    """Naive -> + dead pools -> + fees & slippage -> + 1 h late = after all three corrections, then fragility bars (that level minus
    top-5 / top-1% trades). Levels and step changes with paired bootstrap CIs; whiskers from all orderings."""
    vals = combo_values(trades_by_lag, rs, alive_col)
    attr = attribution(vals).set_index("correction")
    rows, applied = [], frozenset()
    labels = ["Naive: survivors only, no costs, on time"] + [CORRECTION_LABELS[c] for c in WATERFALL_ORDER]
    seq = [None, *WATERFALL_ORDER]
    for i, c in enumerate(seq):
        prev = applied
        if c is not None:
            applied = applied | {c}
        p, b, n = vals[applied]
        row = {"step": i, "kind": "level", "label": labels[i] + (" = after all three corrections (pre-registered)" if i == 3 else ""),
               "correction": c, **_ci(b, p, n).as_dict()}
        if c is not None:
            pp, pb, pn = vals[prev]
            row.update(_ci(b - pb, p - pp, min(n, pn)).as_dict("delta_"))
            row.update({"whisker_min": attr.loc[c, "whisker_min"], "whisker_max": attr.loc[c, "whisker_max"]})
        rows.append(row)
    honest = frozenset(CORRECTIONS)
    hp, hb, hn = vals[honest]
    frag = ((TOP_K, "Fragility: after all three corrections, without the top-5 trades"),
            ("1pct", "Fragility: after all three corrections, without the top 1% of trades")) if fragility else ()
    for drop, label in frag:
        p, b, n = stat(trades_by_lag[1], rs, "ret_net", False, drop, alive_col)
        rows.append({"step": len(rows), "kind": "fragility", "label": label, "correction": None,
                     **_ci(b, p, n).as_dict(), **_ci(b - hb, p - hp, n).as_dict("delta_")})
    return pd.DataFrame(rows)


def shapley_table(trades_by_lag: dict[int, pd.DataFrame], rs: Resampler, alive_col: str = "alive") -> pd.DataFrame:
    return attribution(combo_values(trades_by_lag, rs, alive_col))


# ---------------------------------------------------------------- grid

DROPS = (0, TOP_K, "1pct")


def grid_cells(trades: pd.DataFrame, rs: Resampler, keys: dict, alive_col: str = "alive") -> list[dict]:
    """For one (rule, size, lag, k) run: costs {gross, net} x top-trade removal {none, 5, 1%} x universe
    {survivors, all, gap} x metric {mean, hit, median (no removal only)}."""
    out = []
    for col in ("ret_gross", "ret_net"):
        for drop in DROPS:
            metrics = ("mean", "hit", "median") if drop == 0 else ("mean", "hit")
            for value in metrics:
                res = {}
                for surv in (True, False):
                    p, b, n = stat(trades, rs, col, surv, drop, alive_col, value)
                    res[surv] = (p, b, n)
                    out.append({**keys, "costs": col == "ret_net", "drop": str(drop),
                                "universe": "survivors" if surv else "all", "metric": value,
                                **_ci(b, p, n).as_dict()})
                (ps, bs, ns), (pa, ba, na) = res[True], res[False]
                out.append({**keys, "costs": col == "ret_net", "drop": str(drop), "universe": "gap",
                            "metric": value, **_ci(bs - ba, ps - pa, min(ns, na)).as_dict()})
    return out


# ---------------------------------------------------------------- headline helpers

def fallback_headline(trades: pd.DataFrame) -> dict:
    """Prereg §10.7 statements, computed regardless of the gap result."""
    n = len(trades)
    if n == 0:
        return {"n": 0}
    stopped = float(trades["stopped_trading_before_exit"].mean()) if "stopped_trading_before_exit" in trades else np.nan
    r = np.sort(trades["ret_net"].to_numpy(float))[::-1]
    return {"n": int(n), "share_stopped_before_exit": stopped, "mean_all": float(r.mean()),
            "mean_without_top5": float(r[TOP_K:].mean()) if n > TOP_K else np.nan,
            "top5_share_of_total_pnl": float(r[:TOP_K].sum() / r.sum()) if r.sum() != 0 else np.nan}


VIEWS = (("gross_on_time", False, 0), ("after_corrections", True, 1))


def win_rate_table(grid: pd.DataFrame) -> pd.DataFrame:
    """R4 FIX 3 (replaces the mean-based haircut table): hit rate and median by rule and size, survivors vs all,
    gross on time and after all three corrections (fees + impact + 1 h late), k q50, no trades dropped.
    Gaps are survivors minus all within the same view, with their cluster-bootstrap CIs from the grid."""
    g = grid[(grid.k_q == "q50") & (grid["drop"] == "0") & grid.metric.isin(["hit", "median"])]
    rows = []
    for (rule, size, metric), sub in g.groupby(["rule", "size_usd", "metric"]):
        row = {"rule": rule, "size_usd": size, "metric": metric}
        for view, costs, lag in VIEWS:
            v = sub[(sub.costs == costs) & (sub.lag_bars == lag)]
            for uni in ("survivors", "all", "gap"):
                c = v[v.universe == uni]
                if not len(c):
                    continue
                c = c.iloc[0]
                key = f"{uni}_{view}"
                row[key] = c.estimate if c.estimable else np.nan
                if uni == "gap":
                    row[f"{key}_ci_low"], row[f"{key}_ci_high"] = c.ci_low, c.ci_high
                    row[f"{key}_flag"] = ("not estimable (n < 30)" if not c.estimable
                                          else "indicative (n < 100)" if c.indicative else "")
                else:
                    row[f"n_{uni}"] = int(c.n)
        rows.append(row)
    return pd.DataFrame(rows)


def sol_relative(trades: pd.DataFrame, sol: pd.DataFrame) -> pd.DataFrame:
    """§11.10(b): (1 + r) / (1 + r_SOL) - 1 over each trade's entry->exit, with r_SOL from SOL/USD hourly candles
    (open of the candle at/after entry, open of the candle at/after exit; close of the last candle if none)."""
    if trades.empty:
        return trades.copy()
    s = sol.sort_values("ts")
    ts = s["ts"].to_numpy("int64")
    o, c = s["open"].to_numpy(float), s["close"].to_numpy(float)

    def px(t) -> float:
        sec = int(pd.Timestamp(t).timestamp())
        j = int(np.searchsorted(ts, sec, side="left"))
        return o[j] if j < len(ts) else c[-1]

    r_sol = np.array([px(b) / px(a) - 1 for a, b in zip(trades["entry_ts"], trades["exit_ts"])])
    out = trades.copy()
    out["r_sol"] = r_sol
    for col in ("ret_gross", "ret_net"):
        out[col] = (1 + out[col]) / (1 + r_sol) - 1
    return out


def ci_text(est: float, lo: float, hi: float, n: int) -> str:  # small helper for logs
    if n < MIN_N or est is None or math.isnan(est):
        return "not estimable"
    return f"{est:+.3f} [{lo:+.3f}, {hi:+.3f}]" + (" (indicative)" if n < INDICATIVE_N else "")
