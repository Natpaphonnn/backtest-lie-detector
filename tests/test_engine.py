import numpy as np
import pandas as pd
import pytest

from graveyard.costs import CostModel, execute_buy, execute_sell
from graveyard.engine import RULES, backtest_pool, with_params
from graveyard.stats import max_drawdown_units, metrics, survivor_gap

T0 = pd.Timestamp("2025-05-01T10:20:00Z")
BASE = int(T0.floor("h").timestamp())
H = 3600
NOFEE = CostModel(k=1e12, network_fee_usd=0.0, default_fee_pct=0.0)  # ~no costs, to test timing logic


def bars(closes, vol=10_000.0, start=BASE, gaps=()):
    """Hourly candles with open = previous close; `gaps` are hour offsets to drop."""
    rows, prev = [], closes[0]
    for i, cl in enumerate(closes):
        if i in gaps:
            prev = cl
            continue
        rows.append({"ts": start + i * H, "open": prev, "high": max(prev, cl), "low": min(prev, cl),
                     "close": cl, "volume_usd": vol})
        prev = cl
    return pd.DataFrame(rows)


def pool(alive=True, fee=0.0):
    return {"pool_address": "P", "pool_created_at": T0, "stratum": "pumpswap", "alive": alive, "pool_fee_pct": fee}


def test_hold_enters_at_decision_time_open():
    o = bars([1.0, 1.1, 1.2, 1.3, 1.4])
    tr = backtest_pool(pool(), o, RULES["R4"], NOFEE)
    # T_d = floor_hour(t0)+2h -> candle index 2, fill at its open (= close of candle 1 = 1.1)
    assert tr["entry_ts"] == pd.Timestamp(BASE + 2 * H, unit="s", tz="UTC")
    assert tr["entry_mid"] == pytest.approx(1.1)


def test_dead_pool_exit_at_last_price_minus_slippage():
    # pool trades 10 hours then stops forever; held by R4 (30-day hold) -> dies while held
    o = bars([1.0, 1.0, 1.0, 0.9, 0.8, 0.5, 0.3, 0.2, 0.1, 0.05], vol=2_000.0)
    cm = CostModel(k=2.0, network_fee_usd=0.05, default_fee_pct=0.25)
    tr = backtest_pool(pool(alive=False, fee=0.25), o, RULES["R4"], cm, size_usd=500)
    assert tr["exit_reason"] == "stopped_trading" and tr["stopped_trading_before_exit"]
    assert tr["exit_mid"] == pytest.approx(0.05)                       # last close
    assert tr["exit_ts"] == pd.Timestamp(BASE + 10 * H, unit="s", tz="UTC")  # close time of last candle
    # recompute expected proceeds by hand from the cost model
    v24_entry = 2 * 2_000.0          # candles 0,1 before entry at index 2
    buy = execute_buy(500, 1.0, v24_entry, 0.25, cm)
    v24_exit = 10 * 2_000.0          # all 10 candles within 24h before last close
    sell = execute_sell(buy.tokens, 0.05, v24_exit, 0.25, cm)
    assert tr["proceeds_usd"] == pytest.approx(sell.usd)
    assert tr["ret_net"] < tr["ret_gross"] < 0                          # costs make it worse than price move


def test_dead_pool_total_loss_variant():
    o = bars([1.0, 1.0, 1.0, 0.9, 0.5])
    tr = backtest_pool(pool(alive=False), o, RULES["R4"], NOFEE, dead_exit="total_loss")
    assert tr["proceeds_usd"] == 0.0 and tr["ret_net"] == -1.0


def test_stopped_trading_is_candle_only_but_total_loss_needs_dead_label():
    # prereg §12.11: an alive-today pool that went quiet before the planned exit still "stopped trading";
    # the -100% variant (§10) applies only to pools dead at snapshot
    o = bars([1.0, 1.0, 1.0, 1.2])
    tr = backtest_pool(pool(alive=True), o, RULES["R4"], NOFEE, dead_exit="total_loss")
    assert tr["exit_reason"] == "stopped_trading" and tr["stopped_trading_before_exit"]
    assert tr["proceeds_usd"] > 0


def test_tp_with_next_candle_is_not_stopped_even_if_dead_today():
    from graveyard.engine import with_params
    o = bars([1.0, 1.0, 1.0, 2.0, 2.1, 2.2])
    tr = backtest_pool(pool(alive=False), o, with_params(RULES["R4"], tp=0.5), NOFEE)
    assert tr["exit_reason"] == "tp" and not tr["stopped_trading_before_exit"]
    o2 = bars([1.0, 1.0, 1.0, 2.0])                       # TP triggered on the last candle: no fill after
    tr2 = backtest_pool(pool(alive=True), o2, with_params(RULES["R4"], tp=0.5), NOFEE)
    assert tr2["exit_reason"] == "tp_no_next_trade" and tr2["stopped_trading_before_exit"]


def test_entry_check_matches_backtest_entry_without_exit():
    from graveyard.engine import entry_check
    o = bars([1.0] * 10, vol=1_000.0)
    cm = CostModel(k=1.0)
    for lag in (0, 1):
        e = entry_check(pool(), o, RULES["R4"], cm, 500, lag)
        tr = backtest_pool(pool(), o, RULES["R4"], cm, 500, lag_bars=lag)
        assert e["q_entry_usd"] == pytest.approx(tr["q_entry_usd"]) and e["executable"] == tr["executable"]
        assert set(e) == {"entered", "q_entry_usd", "executable"}        # no price or return fields
    assert entry_check(pool(), o.iloc[:2], RULES["R4"], cm, 500, 1) is None  # no candle after T_d + 1 h


def test_take_profit_fills_next_open():
    # R1: launch gain >= 25% before T_d; TP +100% on close, filled at next open
    o = bars([1.0, 1.3, 1.5, 2.0, 3.1, 3.5, 3.6])
    tr = backtest_pool(pool(), o, RULES["R1"], NOFEE)
    assert tr["entry_mid"] == pytest.approx(1.3)          # open of candle 2 = close of candle 1
    assert tr["exit_reason"] == "tp"                       # close 3.1 >= 2*1.3 at candle 4
    assert tr["exit_mid"] == pytest.approx(3.1)            # open of candle 5 = close of candle 4
    assert tr["ret_net"] == pytest.approx(3.1 / 1.3 - 1, rel=1e-6)


def test_r1_no_entry_without_launch_gain():
    o = bars([1.0, 1.1, 1.1, 1.2])
    assert backtest_pool(pool(), o, RULES["R1"], NOFEE) is None


def test_stop_loss_and_time_exit():
    o = bars([1.0, 1.0, 1.0, 0.95, 0.5, 0.4])  # R3 not used; use hold with SL override
    rule = with_params(RULES["R4"], sl=-0.4, exit_at_days_after_launch=30)
    tr = backtest_pool(pool(), o, rule, NOFEE)
    assert tr["exit_reason"] == "sl" and tr["exit_mid"] == pytest.approx(0.5)
    # time exit: 3h hold -> first candle with ts >= entry+3h
    rule2 = with_params(RULES["R4"], exit_at_days_after_launch=None, hold_hours=3)
    o2 = bars([1.0] * 12, gaps=(5, 6))
    tr2 = backtest_pool(pool(), o2, rule2, NOFEE)
    assert tr2["exit_reason"] == "time"
    assert tr2["exit_ts"] == pd.Timestamp(BASE + 7 * H, unit="s", tz="UTC")  # 5,6 missing -> next is 7


def test_dip_buy_uses_only_past_highs():
    o = bars([1.0, 2.0, 4.0, 3.0, 1.5, 1.6, 1.7])
    tr = backtest_pool(pool(), o, RULES["R3"], NOFEE)
    # first close <= 0.4 * running max(4.0)=1.6 is candle 4 (close 1.5); fill at candle 5 open = 1.5
    assert tr["entry_ts"] == pd.Timestamp(BASE + 5 * H, unit="s", tz="UTC")
    assert tr["entry_mid"] == pytest.approx(1.5)


def test_volume_breakout_trailing_window():
    o = bars([1.0] * 30, vol=5_000.0)
    o.loc[o.index >= 10, "volume_usd"] = 30_000.0
    tr = backtest_pool(pool(), o, RULES["R2"], NOFEE)
    # V24 >= 100k first reached at close of candle 13 (4*30k + 10*5k = 170k? check: needs 100k)
    v = o["volume_usd"].cumsum()
    first = int(np.argmax(v.to_numpy() >= 100_000))
    assert tr["entry_ts"] == pd.Timestamp(BASE + (first + 1) * H, unit="s", tz="UTC")


def test_max_drawdown_units():
    assert max_drawdown_units(np.array([0.5, -1.0, -0.2, 0.3])) == pytest.approx(1.2)
    assert max_drawdown_units(np.array([-0.3])) == pytest.approx(0.3)
    assert max_drawdown_units(np.array([])) == 0.0


def test_metrics_and_gap_sign():
    ts = pd.date_range("2025-05-01", periods=6, freq="D", tz="UTC")
    trades = pd.DataFrame({
        "pool_address": list("ABCDEF"), "stratum": ["s"] * 6, "alive": [True, True, True, False, False, False],
        "ret_net": [0.2, 0.1, -0.1, -0.9, -0.8, -1.0], "exit_ts": ts})
    m = metrics(trades)
    assert m["n"] == 6 and m["hit_rate"] == pytest.approx(2 / 6) and m["worst_ret"] == -1.0
    uni = trades[["pool_address", "stratum", "alive"]]
    g = survivor_gap(uni, trades, n_boot=300)
    gap = g[(g.metric == "mean_ret") & (g.universe == "gap")].iloc[0]
    assert gap["estimate"] == pytest.approx(0.2 / 3 - (-2.5 / 6))
    assert gap["ci_low"] <= gap["estimate"] <= gap["ci_high"]


def test_one_bar_lag_shifts_entry_and_exit_fills():
    o = bars([1.0, 1.3, 1.5, 2.0, 3.1, 3.5, 3.6, 3.7])
    t0 = backtest_pool(pool(), o, RULES["R1"], NOFEE, lag_bars=0)
    t1 = backtest_pool(pool(), o, RULES["R1"], NOFEE, lag_bars=1)
    assert t1["entry_ts"] - t0["entry_ts"] == pd.Timedelta(hours=1)
    assert t1["entry_mid"] == pytest.approx(1.5)            # open of candle 3 instead of candle 2
    assert t1["signal_ts"] == t0["signal_ts"]               # signal unchanged, only execution delayed
    # TP triggers on close of candle 4 (3.1 >= 2*1.5? no: 3.1 >= 3.0 yes) -> fill one bar later than lag 0 would
    assert t1["exit_reason"] == "tp"
    assert t1["exit_ts"] == pd.Timestamp(BASE + 6 * H, unit="s", tz="UTC")
    assert t1["exit_trigger_ts"] == pd.Timestamp(BASE + 5 * H, unit="s", tz="UTC")


def test_lag_with_no_later_trade_skips_entry():
    o = bars([1.0, 1.3, 1.5])  # R1 signal at T_d = candle 2; lag 1 needs candle >= 3 -> none
    assert backtest_pool(pool(), o, RULES["R1"], NOFEE, lag_bars=1) is None


def test_executable_flag_uses_entry_reserve_and_pool_age():
    o = bars([1.0] * 10, vol=1_000.0)                       # V24 at entry (2 candles) = $2,000
    cm = CostModel(k=1.0, k_by_age=(("0-6h", 1.0),))       # Q = 1.0 * 2000 / 2 = $1,000
    small = backtest_pool(pool(), o, RULES["R4"], cm, size_usd=500)
    big = backtest_pool(pool(), o, RULES["R4"], cm, size_usd=5_000)
    assert small["executable"] and not big["executable"]
    assert small["q_entry_usd"] == pytest.approx(1_000.0)
    assert small["age_entry_h"] == pytest.approx((BASE + 2 * H - T0.timestamp()) / H)
