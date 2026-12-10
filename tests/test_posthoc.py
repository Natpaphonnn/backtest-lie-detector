"""POST-HOC tradable-print exit (prereg §9 D3). Three tests of the rule, written before its one run."""
import pandas as pd
import pytest

from graveyard.costs import CostModel
from graveyard.engine import RULES, backtest_pool, with_params
from graveyard.posthoc import backtest_pool_tradable

T0 = pd.Timestamp("2025-05-01T10:20:00Z")
BASE = int(T0.floor("h").timestamp())
H = 3600
NOFEE = CostModel(k=1e12, network_fee_usd=0.0, default_fee_pct=0.0)
HOLD5 = with_params(RULES["R4"], exit_at_days_after_launch=None, hold_hours=5)  # R4 entry at T_d, exit 5 h later


def candles(rows):
    """rows: (close, volume_usd) per hour from BASE; open = previous close."""
    out, prev = [], rows[0][0]
    for i, (cl, v) in enumerate(rows):
        out.append({"ts": BASE + i * H, "open": prev, "high": max(prev, cl), "low": min(prev, cl), "close": cl,
                    "volume_usd": v})
        prev = cl
    return pd.DataFrame(out)


POOL = {"pool_address": "P", "pool_created_at": T0, "stratum": "pumpswap", "alive": False, "pool_fee_pct": 0.0}


def test_dust_print_after_drain_is_stranded_not_a_gain():
    # entry at index 2 (open 1.0); drained at index 4; the last candle (a $3 dust trade) prints 10,000x
    o = candles([(1.0, 1e4), (1.0, 1e4), (1.0, 1e4), (0.9, 1e4), (0.001, 1e4), (10_000.0, 3.0)])
    pre = backtest_pool(POOL, o, HOLD5, NOFEE, 500.0)
    post = backtest_pool_tradable(POOL, o, HOLD5, NOFEE, 500.0)
    assert pre["ret_gross"] > 1000                        # the pre-registered engine books the print
    assert post["entry_ts"] == pre["entry_ts"]            # entries unchanged
    assert post["stranded"] and post["exit_reason"] == "stranded"
    assert post["ret_net_low"] == -1.0 and post["ret_gross_low"] == -1.0
    # high end: sold at the close of the last tradable candle (index 4, 0.001), usual cost model
    assert post["ret_gross_high"] == pytest.approx(0.001 / 1.0 - 1)
    assert post["ret_net_high"] == pytest.approx(0.001 - 1, abs=1e-6)


def test_take_profit_is_not_triggered_by_a_dust_candle():
    tp = with_params(HOLD5, tp=1.0)
    # index 3 closes at 5x on $10 of volume (dust); real trading continues at ~1.0; time exit at index 7
    o = candles([(1.0, 1e4), (1.0, 1e4), (1.0, 1e4), (5.0, 10.0), (1.0, 1e4), (1.0, 1e4), (1.1, 1e4),
                 (1.2, 1e4), (1.2, 1e4)])
    pre = backtest_pool(POOL, o, tp, NOFEE, 500.0)
    post = backtest_pool_tradable(POOL, o, tp, NOFEE, 500.0)
    assert pre["exit_reason"] == "tp"
    assert post["exit_reason"] == "time" and not post["stranded"]
    assert post["exit_ts"] == pd.Timestamp(BASE + 7 * H, unit="s", tz="UTC")
    assert post["ret_gross_low"] == post["ret_gross_high"] == pytest.approx(1.1 / 1.0 - 1)  # open of index 7


@pytest.mark.parametrize("lag", [0, 1])
def test_exit_fills_on_first_tradable_candle_at_or_after_exit_time_plus_lag(lag):
    # exit time = index 7 (+lag); candles 7 and 8 are dust, 9 is tradable -> fill at the open of index 9
    o = candles([(1.0, 1e4)] * 7 + [(1.5, 1.0), (1.7, 1.0), (2.0, 1e4), (2.0, 1e4)])
    post = backtest_pool_tradable(POOL, o, HOLD5, NOFEE, 500.0, lag_bars=lag)
    assert post["exit_ts"] == pd.Timestamp(BASE + 9 * H, unit="s", tz="UTC")
    assert post["ret_gross_high"] == pytest.approx(1.7 / 1.0 - 1)  # open of index 9 (= close of index 8 here)
