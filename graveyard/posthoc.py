"""POST-HOC (prereg §9 D3, 10 Dec 2026, written after the pre-registered results were seen): "tradable-print exit".

Not part of the pre-registration. The pre-registered engine (engine.backtest_pool) is not changed; this module is a
separate exit rule, run once under the `posthoc-v1` tag, writing only `*_posthoc` files.

The rule, verbatim from D3 (applied only to candles after the entry fill):
- A candle is tradable if its USD volume is at least the trade size.
- Take-profit and stop-loss triggers are read from tradable candles only.
- Every exit fills on a tradable candle: the open of the first tradable candle at or after the exit time (plus lag).
- If no tradable candle exists at or after the planned exit inside the data window, the position is stranded.
- Stranded positions are reported two ways, as a bracket: low = total loss (-100%); high = sold at the close of
  the last tradable candle with the usual cost model.
- Entries, eligibility, the executability cap, k, the cohort and the bootstrap are unchanged.

Implementation readings (fixed here, before the run, not tuned):
- "Candles after the entry fill" = the entry candle (its close comes after the fill at its open) and later ones,
  exactly the candles the pre-registered engine scans for TP/SL; exit fills are on candles after the entry candle.
- Stranded "high" with no tradable candle after the entry fill at all: there is no price to sell at, so high =
  low = -100%.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from .costs import CostModel, execute_buy, execute_sell
from .engine import H, Rule, _arrays, _entry, _v24_before

POSTHOC_TAG = "posthoc-v1"
WORDING = ("After seeing the result we added one rule: an exit only counts on a candle where at least the trade "
           "size was traded. This is a post-hoc correction, not part of the pre-registration.")


def is_tradable_candle(volume_usd, size_usd: float):
    """The D3 rule on its own (same comparison as `tradable` inside backtest_pool_tradable): a candle is tradable if
    its USD volume is at least the trade size. Used by the "Check your backtest" tool; the run above is unchanged."""
    return volume_usd >= size_usd


def backtest_pool_tradable(pool: dict, ohlcv: pd.DataFrame, rule: Rule, cm: CostModel, size_usd: float = 500.0,
                           lag_bars: int = 0) -> dict | None:
    """One rule on one pool under the tradable-print exit. Returns a record with a low/high bracket for stranded
    positions (identical when not stranded), or None if the rule never entered (same entries as the engine)."""
    if ohlcv is None or ohlcv.empty:
        return None
    ts, o, h, c, vol_cum = _arrays(ohlcv)
    vol = np.diff(vol_cum)
    fee_pct = pool.get("pool_fee_pct")
    e = _entry(pool, ts, o, h, c, vol_cum, rule, lag_bars)
    if e is None:
        return None
    f, sig_t, t0s, v24_in, age_in = e
    lag_s = int(lag_bars) * H
    entry_mid = o[f]
    buy = execute_buy(size_usd, entry_mid, v24_in, fee_pct, cm, age_in)
    q_in = cm.quote_reserve(v24_in, age_in)
    tradable = vol >= size_usd
    tradable[:f] = False  # only candles from the entry candle on

    exit_time = (t0s + int(rule.exit_at_days_after_launch * 86400) if rule.exit_at_days_after_launch is not None
                 else int(ts[f]) + int(rule.hold_hours * H))

    def first_tradable_at_or_after(t: int) -> int | None:
        k = int(np.searchsorted(ts, t, side="left"))
        k = max(k, f + 1)
        idx = np.flatnonzero(tradable[k:])
        return int(k + idx[0]) if idx.size else None

    exit_idx, reason, trigger_t = None, None, exit_time
    for j in range(f, len(ts)):
        if j > f and ts[j] >= exit_time:
            break
        if not tradable[j]:
            continue
        ret = c[j] / entry_mid - 1
        hit = ("tp" if rule.tp is not None and ret >= rule.tp else
               "sl" if rule.sl is not None and ret <= rule.sl else None)
        if hit:
            trigger_t, reason = int(ts[j]) + H, hit
            break
    reason = reason or "time"
    exit_idx = first_tradable_at_or_after(trigger_t + lag_s)
    stranded = exit_idx is None

    def sell_at(mid: float, fill_t: int):
        v24 = _v24_before(ts, vol_cum, fill_t)
        age = (fill_t - t0s) / H
        return execute_sell(buy.tokens, mid, v24, fee_pct, cm, age), v24, age

    if not stranded:
        mid, fill_t = o[exit_idx], int(ts[exit_idx])
        sell, v24_out, age_out = sell_at(mid, fill_t)
        r_net = sell.usd / size_usd - 1.0
        r_gross = mid / entry_mid - 1.0
        lo_net = hi_net = r_net
        lo_gross = hi_gross = r_gross
        fees, slip = buy.fee_usd + sell.fee_usd, buy.slippage_usd + sell.slippage_usd
    else:
        lo_net = lo_gross = -1.0
        last = np.flatnonzero(tradable)
        if last.size:
            L = int(last[-1])
            mid, fill_t = c[L], int(ts[L]) + H
            sell, v24_out, age_out = sell_at(mid, fill_t)
            hi_net, hi_gross = sell.usd / size_usd - 1.0, mid / entry_mid - 1.0
            fees, slip = buy.fee_usd + sell.fee_usd, buy.slippage_usd + sell.slippage_usd
        else:
            fill_t, v24_out, age_out = int(ts[-1]) + H, float("nan"), float("nan")
            hi_net = hi_gross = -1.0
            fees, slip = buy.fee_usd, buy.slippage_usd

    to_ts = lambda x: pd.to_datetime(int(x), unit="s", utc=True)  # noqa: E731
    return {
        "pool_address": pool["pool_address"], "stratum": pool.get("stratum"), "alive": bool(pool.get("alive", True)),
        "cluster": pool.get("cluster"), "rule": rule.id, "lag_bars": int(lag_bars), "size_usd": size_usd,
        "signal_ts": to_ts(sig_t), "entry_ts": to_ts(ts[f]), "exit_ts": to_ts(fill_t),
        "exit_reason": ("stranded" if stranded else reason), "stranded": stranded,
        "ret_net_low": lo_net, "ret_net_high": hi_net, "ret_gross_low": lo_gross, "ret_gross_high": hi_gross,
        "executable": bool(size_usd <= q_in), "q_entry_usd": q_in, "age_entry_h": age_in, "age_exit_h": age_out,
        "v24_exit_usd": v24_out, "fee_usd": fees, "slippage_usd": slip,
    }


def run_rule_tradable(universe: pd.DataFrame, load_ohlcv: Callable[[dict], pd.DataFrame], rule: Rule,
                      cm: CostModel, size_usd: float = 500.0, lag_bars: int = 0) -> pd.DataFrame:
    rows = [backtest_pool_tradable(p, load_ohlcv(p), rule, cm, size_usd, lag_bars) for p in universe.to_dict("records")]
    return pd.DataFrame([r for r in rows if r is not None])


def bracket_view(trades: pd.DataFrame, end: str) -> pd.DataFrame:
    """Trades with ret_net / ret_gross set to the `low` or `high` end of the stranded bracket, so the
    pre-registered summary functions (waterfall, grid_cells) apply unchanged."""
    return trades.assign(ret_net=trades[f"ret_net_{end}"], ret_gross=trades[f"ret_gross_{end}"])


OUT = ("waterfall_posthoc.parquet", "grid_posthoc.parquet", "headline_posthoc.json")


def build_posthoc(uni_full: pd.DataFrame, load: Callable[[dict], pd.DataFrame], cal: dict, res: Path,
                  n_boot: int = 2000, provenance: dict | None = None) -> dict:
    """The one post-hoc run: R4 at the headline size, k q50, both lags, on the pre-registered paired executable
    trades. Writes only the three *_posthoc files in `res`."""
    import json

    from .engine import RULES
    from .lies import Resampler, executable_pairs, grid_cells, waterfall
    from .report import LABEL_COLS, cost_model
    hl = json.loads((res / "headline.json").read_text())
    size, alive_col = float(hl["headline_size_usd"]), "alive"
    uni = uni_full[~uni_full["missing"]].reset_index(drop=True) if "missing" in uni_full else uni_full
    labels = [c for c in LABEL_COLS if c in uni]
    rs = Resampler(uni, n_boot, unit="cluster")

    cm = cost_model(cal, "q50")
    by_lag = {}
    for lag in (0, 1):
        t = run_rule_tradable(uni, load, RULES["R4"], cm, size, lag)
        t = t.merge(uni[["pool_address", *labels]], on="pool_address", how="left", suffixes=("", "_u"))
        t[alive_col] = t[alive_col].fillna(False).astype(bool)
        by_lag[lag] = t
    by_lag, counts = executable_pairs(by_lag)
    pre = pd.read_parquet(res / "trades_public.parquet")
    pre_pools = set(pre[(pre.rule == "R4") & (pre.size_usd == size) & (pre.lag_bars == 0)].pool_address)
    same_pools = set(by_lag[0].pool_address) == pre_pools

    wfs, grid, panel = [], [], []
    for end in ("low", "high"):
        v = {lag: bracket_view(t, end) for lag, t in by_lag.items()}
        wfs.append(waterfall(v, rs, alive_col, fragility=True).assign(rule="R4", size_usd=size,
                                                                        variant=f"posthoc_{end}"))
        for lag, t in v.items():
            grid += [{**c, "bracket_end": end} for c in grid_cells(t, rs, {"rule": "R4", "size_usd": size,
                                                                         "lag_bars": lag, "k_q": "q50"}, alive_col)]
    g = pd.DataFrame(grid)
    w = pd.concat(wfs, ignore_index=True)

    def cell(end, universe, costs, lag, metric):
        c = g[(g.bracket_end == end) & (g.universe == universe) & (g.costs == costs) & (g.lag_bars == lag)
              & (g.metric == metric) & (g["drop"] == "0")].iloc[0]
        return {"estimate": float(c.estimate), "ci_low": float(c.ci_low), "ci_high": float(c.ci_high), "n": int(c.n)}

    for end in ("low", "high"):
        panel.append({"bracket_end": end,
                      "share winning, alive today, gross on time": cell(end, "survivors", False, 0, "hit"),
                      "share winning, all pools, gross on time": cell(end, "all", False, 0, "hit"),
                      "share winning, all pools, after all three corrections": cell(end, "all", True, 1, "hit"),
                      "median, all pools, after all three corrections": cell(end, "all", True, 1, "median"),
                      "mean, all pools, after all three corrections": cell(end, "all", True, 1, "mean"),
                      "mean, alive today, gross on time": cell(end, "survivors", False, 0, "mean")})
    stranded = {lag: float(t.stranded.mean()) for lag, t in by_lag.items()}
    hi_mean = panel[1]["mean, all pools, after all three corrections"]["estimate"]
    lo_mean = panel[0]["mean, all pools, after all three corrections"]["estimate"]
    out = {"badge": "post-hoc, 10 Dec", "wording": WORDING, "rule": "tradable-print exit (prereg §9 D3)",
           "scope": f"R4, ${size:,.0f}, k q50, both lags, the pre-registered paired executable trades",
           "tag": POSTHOC_TAG, **(provenance or {}),
           "same_trades_as_preregistered": same_pools, "n_trades": int(len(by_lag[0])),
           "executable_counts": counts, "stranded_share": stranded,
           "rows": [{"bracket_end": r["bracket_end"], **{k: v["estimate"] for k, v in r.items() if k != "bracket_end"}}
                    for r in panel],
           "cells": panel,
           "mean_plausible": bool(np.isfinite(hi_mean) and hi_mean < 10.0),
           "note": ("Stranded = no candle with at least the trade size traded at or after the planned exit. Low end: "
                    "stranded positions are a total loss. High end: sold at the close of the last tradable candle "
                    "with the usual cost model; generous for drained pools. The truth lies between the two ends."),
           "demo_line": (f'"Post-hoc, not pre-registered: count an exit only where $500 actually traded and the mean '
                         f'trade after all three corrections is between {100 * lo_mean:+.0f}% and {100 * hi_mean:+.0f}%."'
                         ).replace("-", "−").replace("pre−registered", "pre-registered").replace("Post−hoc",
                                                                                                "Post-hoc")}
    if not out["mean_plausible"]:
        out["note"] += (" The high-end mean is still implausible: the remaining cause is the reserve proxy, which "
                        "prices exits from 24 h volume that still includes trading before the drain.")
    w.to_parquet(res / OUT[0], index=False)
    g.to_parquet(res / OUT[1], index=False)
    (res / OUT[2]).write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps({k: out[k] for k in ("same_trades_as_preregistered", "n_trades", "stranded_share", "rows",
                                          "mean_plausible")}, indent=2, default=str))

    return out
