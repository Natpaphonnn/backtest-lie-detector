"""Backtest engine (prereg §5–§6). One trade per pool per rule, hourly bars.

Timing conventions (no look-ahead):
- Candle j covers [ts_j, ts_j + 1h). Its close is known at ts_j + 1h.
- Signals use closes; fills happen at the open of the next available candle (ts >= signal time + lag).
- `lag_bars` (prereg §10.1) delays every fill (entry, TP/SL, time exit) by that many hourly bars.
- TP/SL are checked on closes; their fill is at the next candle's open.
- Time exits fill at the open of the first candle with ts >= exit time.
- If no later candle exists (pool stopped trading), exit at close of the last candle L with fee+slippage at L;
  "stopped trading before exit" is defined from candles only (prereg §12.11). Variant `dead_exit="total_loss"`
  books -100% when the pool is dead at snapshot and there was no later candle (§10).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from .costs import CostModel, execute_buy, execute_sell
from .universe import decision_time

H = 3600


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    description: str
    tp: float | None                  # +1.0 = +100%
    sl: float | None                  # -0.5 = -50%
    hold_hours: float | None          # time exit after entry; None -> use exit_at_days_after_launch
    exit_at_days_after_launch: float | None = None
    params: dict = field(default_factory=dict)


# Pre-registered defaults (notes/prereg.md §6). The app may vary params; prereg results use these.
RULES: dict[str, Rule] = {
    "R1": Rule("R1", "Launch momentum", "At T_d, buy if last close >= 1.25x first open.",
               tp=1.0, sl=-0.5, hold_hours=72, params={"min_launch_gain": 0.25}),
    "R2": Rule("R2", "Volume breakout", "First close in [T_d, t0+7d] with trailing-24h volume >= $100k.",
               tp=0.5, sl=-0.3, hold_hours=24 * 7, params={"min_v24_usd": 100_000.0, "window_days": 7}),
    "R3": Rule("R3", "Dip buy", "First close in [T_d, t0+7d] at <= 0.4x running max high since launch.",
               tp=0.5, sl=-0.4, hold_hours=48, params={"max_frac_of_peak": 0.4, "window_days": 7}),
    "R4": Rule("R4", "Hold baseline", "Buy at T_d unconditionally, sell at t0+30d.",
               tp=None, sl=None, hold_hours=None, exit_at_days_after_launch=30),
}


def with_params(rule: Rule, **changes) -> Rule:
    """Copy of a rule with top-level fields or params overridden (used by the strategy builder)."""
    d = asdict(rule)
    p = dict(d.pop("params"))
    for k, v in changes.items():
        if k in d:
            d[k] = v
        else:
            p[k] = v
    return Rule(**d, params=p)


def _v24_before(ts: np.ndarray, vol_cum: np.ndarray, t: int) -> float:
    """USD volume of candles starting in [t-24h, t)."""
    hi = np.searchsorted(ts, t, side="left")
    lo = np.searchsorted(ts, t - 24 * H, side="left")
    return float(vol_cum[hi] - vol_cum[lo])


def _signal_time(rule: Rule, ts, o, h, c, vol_cum, t0s: int, tds: int) -> int | None:
    """Return the time (unix s) at which the entry signal is known, or None."""
    before = ts < tds
    if rule.id == "R4" or rule.params.get("kind") == "hold":
        return tds if ts.size else None
    if rule.id == "R1":
        if not before.any():
            return None
        first_open, last_close = o[0], c[before][-1]
        return tds if last_close >= (1 + rule.params["min_launch_gain"]) * first_open else None
    win_end = t0s + int(rule.params.get("window_days", 7) * 86400)
    close_t = ts + H
    idx = np.where((close_t >= tds) & (close_t <= win_end))[0]
    if rule.id == "R2":
        for j in idx:
            if _v24_before(ts, vol_cum, int(close_t[j])) >= rule.params["min_v24_usd"]:
                return int(close_t[j])
        return None
    if rule.id == "R3":
        runmax = np.maximum.accumulate(h)
        for j in idx:
            if c[j] <= rule.params["max_frac_of_peak"] * runmax[j]:
                return int(close_t[j])
        return None
    raise ValueError(f"unknown rule {rule.id}")


def _arrays(ohlcv: pd.DataFrame):
    df = ohlcv.sort_values("ts")
    ts = df["ts"].to_numpy(dtype="int64")
    o, h, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "close"))
    vol_cum = np.concatenate([[0.0], np.cumsum(df["volume_usd"].to_numpy(float))])
    return ts, o, h, c, vol_cum


def _entry(pool: dict, ts, o, h, c, vol_cum, rule: Rule, lag_bars: int):
    """Entry fill index, signal time, V24 and pool age at the fill; None if the rule never enters."""
    t0 = pd.Timestamp(pool["pool_created_at"])
    t0s, tds = int(t0.timestamp()), int(decision_time(t0).timestamp())
    sig_t = _signal_time(rule, ts, o, h, c, vol_cum, t0s, tds)
    if sig_t is None:
        return None
    f = int(np.searchsorted(ts, sig_t + int(lag_bars) * H, side="left"))
    if f >= len(ts) or not o[f] > 0:
        return None  # signal but no trade after (lagged) signal time -> no entry possible
    return f, sig_t, t0s, _v24_before(ts, vol_cum, int(ts[f])), (int(ts[f]) - t0s) / H


def entry_check(pool: dict, ohlcv: pd.DataFrame, rule: Rule, cm: CostModel, size_usd: float = 500.0,
                lag_bars: int = 0) -> dict | None:
    """Entry-time fields only (prereg §12.2 stopping count): does the rule enter, and is the order executable?
    No exit is simulated and no return is computed."""
    if ohlcv is None or ohlcv.empty:
        return None
    ts, o, h, c, vol_cum = _arrays(ohlcv)
    e = _entry(pool, ts, o, h, c, vol_cum, rule, lag_bars)
    if e is None:
        return None
    _, _, _, v24_in, age_in = e
    q_in = cm.quote_reserve(v24_in, age_in)
    return {"entered": True, "q_entry_usd": q_in, "executable": bool(size_usd <= q_in)}


def backtest_pool(pool: dict, ohlcv: pd.DataFrame, rule: Rule, cm: CostModel, size_usd: float = 500.0,
                  dead_exit: str = "last_price", lag_bars: int = 0) -> dict | None:
    """Run one rule on one pool. Returns a trade record, or None if the rule never entered."""
    if ohlcv is None or ohlcv.empty:
        return None
    ts, o, h, c, vol_cum = _arrays(ohlcv)
    fee_pct = pool.get("pool_fee_pct")
    e = _entry(pool, ts, o, h, c, vol_cum, rule, lag_bars)
    if e is None:
        return None
    f, sig_t, t0s, v24_in, age_in = e
    lag_s = int(lag_bars) * H  # prereg §10.1: fills delayed by `lag_bars` hourly bars
    entry_mid = o[f]
    buy = execute_buy(size_usd, entry_mid, v24_in, fee_pct, cm, age_in)
    q_in = cm.quote_reserve(v24_in, age_in)

    if rule.exit_at_days_after_launch is not None:
        exit_time = t0s + int(rule.exit_at_days_after_launch * 86400)
    else:
        exit_time = int(ts[f]) + int(rule.hold_hours * H)

    exit_idx, exit_reason, exit_at_open, trigger_t = None, None, True, None
    for j in range(f, len(ts)):
        if j > f and ts[j] >= exit_time:
            trigger_t = exit_time
            k = int(np.searchsorted(ts, exit_time + lag_s, side="left"))
            if k < len(ts):
                exit_idx, exit_reason = k, "time"
            else:
                exit_idx, exit_reason, exit_at_open = len(ts) - 1, "time_no_next_trade", False
            break
        ret = c[j] / entry_mid - 1
        hit = ("tp" if rule.tp is not None and ret >= rule.tp else
               "sl" if rule.sl is not None and ret <= rule.sl else None)
        if hit:
            trigger_t = int(ts[j]) + H
            k = int(np.searchsorted(ts, trigger_t + lag_s, side="left"))
            if k < len(ts):
                exit_idx, exit_reason = k, hit
            else:
                exit_idx, exit_reason, exit_at_open = len(ts) - 1, hit + "_no_next_trade", False
            break
    if exit_idx is None:  # no candle at or after the planned exit: the pool stopped trading while held
        exit_idx, exit_at_open, exit_reason = len(ts) - 1, False, "stopped_trading"

    if exit_at_open:
        exit_mid, fill_t = o[exit_idx], int(ts[exit_idx])
    else:
        exit_mid, fill_t = c[exit_idx], int(ts[exit_idx]) + H
    v24_out = _v24_before(ts, vol_cum, fill_t)
    age_out = (fill_t - t0s) / H
    sell = execute_sell(buy.tokens, exit_mid, v24_out, fee_pct, cm, age_out)
    proceeds = sell.usd
    ret_gross = exit_mid / entry_mid - 1.0
    # Pessimistic variant: a pool that is dead at snapshot and had no later trade to exit into -> -100%.
    if dead_exit == "total_loss" and not exit_at_open and not pool.get("alive", True):
        proceeds, ret_gross = 0.0, -1.0

    to_ts = lambda x: pd.to_datetime(int(x), unit="s", utc=True)  # noqa: E731
    return {
        "pool_address": pool["pool_address"], "stratum": pool.get("stratum"), "alive": bool(pool.get("alive", True)),
        "alive_t90": bool(pool.get("alive_t90", pool.get("alive", True))), "cluster": pool.get("cluster"),
        "rule": rule.id, "lag_bars": int(lag_bars), "signal_ts": to_ts(sig_t), "entry_ts": to_ts(ts[f]),
        "entry_mid": entry_mid, "exit_trigger_ts": to_ts(trigger_t) if trigger_t is not None else pd.NaT,
        "exit_ts": to_ts(fill_t), "exit_mid": exit_mid, "exit_reason": exit_reason,
        # prereg §12.11: candles only -- no candle at or after the planned exit (time exit or TP/SL trigger)
        "stopped_trading_before_exit": not exit_at_open,
        "size_usd": size_usd, "proceeds_usd": proceeds, "ret_net": proceeds / size_usd - 1.0, "ret_gross": ret_gross,
        "fee_pct": cm.fee_frac(fee_pct) * 100, "v24_entry_usd": v24_in, "v24_exit_usd": v24_out,
        "q_entry_usd": q_in, "q_exit_usd": cm.quote_reserve(v24_out, age_out),
        "age_entry_h": age_in, "age_exit_h": age_out,
        # prereg §11.7: an order larger than the modelled quote reserve at entry is not executable
        "executable": bool(size_usd <= q_in),
        "tokens": buy.tokens, "fee_usd": buy.fee_usd + sell.fee_usd,
        "slippage_usd": buy.slippage_usd + sell.slippage_usd,
    }


def run_rule(universe: pd.DataFrame, load_ohlcv: Callable[[dict], pd.DataFrame], rule: Rule, cm: CostModel,
             size_usd: float = 500.0, dead_exit: str = "last_price", lag_bars: int = 0) -> pd.DataFrame:
    rows = []
    for pool in universe.to_dict("records"):
        tr = backtest_pool(pool, load_ohlcv(pool), rule, cm, size_usd, dead_exit, lag_bars)
        if tr is not None:
            rows.append(tr)
    return pd.DataFrame(rows)
