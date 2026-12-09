import math

import pytest

from graveyard.costs import (CostModel, buy_impact, execute_buy, execute_sell, round_trip_cost_frac,
                             sell_proceeds)


def test_buy_impact_constant_product():
    # x*y=k with quote reserve Q: effective buy price = mid * (1 + q/Q)
    assert buy_impact(100, 10_000) == pytest.approx(0.01)
    assert buy_impact(0, 10_000) == 0.0
    assert buy_impact(100, 0) == math.inf


def test_sell_proceeds_matches_amm_formula():
    # Q=10_000, selling $1_000 at mid -> 1000*10000/11000
    assert sell_proceeds(1_000, 10_000) == pytest.approx(909.0909, rel=1e-6)
    assert sell_proceeds(1_000, 0) == 0.0
    assert sell_proceeds(0, 10_000) == 0.0


def test_buy_against_explicit_xy_k():
    # Pool: Q=$50_000 quote, B=1_000_000 base -> mid = 0.05. Buy $1_000 (no fees).
    Q, B = 50_000.0, 1_000_000.0
    mid = Q / B
    k_inv = Q * B
    base_out_exact = B - k_inv / (Q + 1_000)
    cm = CostModel(k=1.0, network_fee_usd=0.0, default_fee_pct=0.0)
    # v24 such that quote_reserve = Q: R = k*v24 = 2Q
    f = execute_buy(1_000, mid, v24_usd=2 * Q, pool_fee_pct=0.0, cm=cm)
    assert f.tokens == pytest.approx(base_out_exact, rel=1e-12)
    assert f.slippage_usd == pytest.approx(1_000 - base_out_exact * mid, rel=1e-9)


def test_fees_charged_per_side():
    cm = CostModel(k=1e12, network_fee_usd=0.05)  # infinite liquidity -> fees only
    b = execute_buy(500, 1.0, v24_usd=1.0, pool_fee_pct=0.3, cm=cm)
    assert b.fee_usd == pytest.approx(0.05 + 499.95 * 0.003)
    s = execute_sell(b.tokens, 1.0, v24_usd=1.0, pool_fee_pct=0.3, cm=cm)
    expected = b.tokens * (1 - 0.003) - 0.05
    assert s.usd == pytest.approx(expected, rel=1e-6)
    # round trip ~ 2 * 0.3% + 2 * 0.05/500
    assert round_trip_cost_frac(500, 1.0, 0.3, cm) == pytest.approx(0.006 + 0.0002, abs=2e-5)


def test_default_fee_when_missing():
    cm = CostModel(k=1e12, network_fee_usd=0.0)
    b = execute_buy(100, 1.0, 1.0, None, cm)
    assert b.fee_usd == pytest.approx(0.25)
    b2 = execute_buy(100, 1.0, 1.0, float("nan"), cm)
    assert b2.fee_usd == pytest.approx(0.25)


def test_slippage_grows_with_size_and_multiplier():
    cm1 = CostModel(k=2.0, network_fee_usd=0.0, default_fee_pct=0.0)
    cm2 = CostModel(k=2.0, slippage_mult=2.0, network_fee_usd=0.0, default_fee_pct=0.0)
    small = round_trip_cost_frac(100, 50_000, 0.0, cm1)
    big = round_trip_cost_frac(5_000, 50_000, 0.0, cm1)
    thin = round_trip_cost_frac(5_000, 50_000, 0.0, cm2)
    assert 0 < small < big < thin < 1


def test_zero_volume_means_unsellable():
    cm = CostModel(k=2.0)
    s = execute_sell(1_000, 1.0, v24_usd=0.0, pool_fee_pct=0.25, cm=cm)
    assert s.usd == 0.0


def test_age_buckets_and_k_by_age():
    from graveyard.costs import age_bucket
    assert [age_bucket(h) for h in (0, 5.9, 6, 23.9, 24, 47.9, 48, 167, 168, 719, 720, 5000)] == \
        ["0-6h", "0-6h", "6-24h", "6-24h", "24-48h", "24-48h", "2-7d", "2-7d", "7-30d", "7-30d", "30d+", "30d+"]
    cm = CostModel(k=1.0, k_by_age=(("0-6h", 0.01), ("6-24h", 0.05), ("24-48h", 0.08), ("2-7d", 0.1),
                                    ("7-30d", 0.5), ("30d+", 2.0)))
    assert cm.k_at(3) == 0.01 and cm.k_at(10) == 0.05 and cm.k_at(100) == 0.1 and cm.k_at(1000) == 2.0
    assert cm.k_at(None) == 1.0
    assert cm.quote_reserve(100_000, age_h=3) == pytest.approx(500.0)       # 0.01 * 100k / 2
    assert cm.quote_reserve(100_000, age_h=1000) == pytest.approx(100_000.0)
    # older pool, same volume -> deeper modelled liquidity -> cheaper round trip
    young = execute_buy(500, 1.0, 100_000, 0.25, cm, age_h=3)
    old = execute_buy(500, 1.0, 100_000, 0.25, cm, age_h=1000)
    assert old.tokens > young.tokens


def test_missing_bucket_falls_back_to_scalar_k():
    cm = CostModel(k=0.7, k_by_age=(("30d+", 2.0),))
    assert cm.k_at(5) == 0.7 and cm.k_at(800) == 2.0


def test_flat_fee_override():
    cm = CostModel(k=1e12, network_fee_usd=0.0, flat_fee_pct=0.25)
    assert cm.fee_frac(1.0) == pytest.approx(0.0025) and cm.fee_frac(None) == pytest.approx(0.0025)
