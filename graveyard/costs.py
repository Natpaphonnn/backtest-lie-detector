"""Fee + slippage model (prereg §5). Pure functions, unit-tested in tests/test_costs.py.

Constant-product AMM with quote-side reserve Q (USD) and mid price P:
  buy  $q  -> base received = q / (P * (1 + q/Q))      (effective price P*(1+q/Q))
  sell base worth $s at mid -> quote received = s*Q/(Q+s)
Pool fee is charged on the input side of each swap; a fixed network/priority fee is added per swap.
Reserve proxy: R_t = k * V24_t (trailing-24h USD volume); Q = R_t / 2.
"""
from __future__ import annotations

from dataclasses import dataclass

DEFAULT_FEE_PCT = 0.25        # % per side when the pool reports no fee
NETWORK_FEE_USD = 0.05        # per swap (network + priority fee assumption)


# Pool-age buckets for k (prereg §12.5, replacing §11.2): (label, min_age_h inclusive, max_age_h exclusive or None)
AGE_BUCKETS: tuple[tuple[str, float, float | None], ...] = (
    ("0-6h", 0.0, 6.0), ("6-24h", 6.0, 24.0), ("24-48h", 24.0, 48.0), ("2-7d", 48.0, 168.0),
    ("7-30d", 168.0, 720.0), ("30d+", 720.0, None))


def age_bucket(age_h: float) -> str:
    for label, lo, hi in AGE_BUCKETS:
        if age_h >= lo and (hi is None or age_h < hi):
            return label
    return AGE_BUCKETS[0][0]  # negative ages (should not happen) -> youngest bucket


@dataclass(frozen=True)
class CostModel:
    k: float                          # reserve per $ of trailing-24h volume (fallback / single-k mode)
    slippage_mult: float = 1.0        # kept for the v1 secondaries; v2 sensitivity uses k quartiles
    network_fee_usd: float = NETWORK_FEE_USD
    default_fee_pct: float = DEFAULT_FEE_PCT
    k_by_age: tuple[tuple[str, float], ...] | None = None  # prereg §11.2: ((bucket, k), ...)
    flat_fee_pct: float | None = None  # prereg §11.9 sensitivity: same fee for every pool

    def k_at(self, age_h: float | None) -> float:
        """k for a fill at pool age `age_h` hours (bucketed if k_by_age is set)."""
        if self.k_by_age is None or age_h is None:
            return self.k
        return dict(self.k_by_age).get(age_bucket(age_h), self.k)

    def quote_reserve(self, v24_usd: float, age_h: float | None = None) -> float:
        """Q = R/2 with R = k(age)*V24, then scaled down by slippage_mult (bigger mult -> thinner pool)."""
        r = max(0.0, self.k_at(age_h) * max(0.0, v24_usd))
        return (r / 2.0) / self.slippage_mult if self.slippage_mult > 0 else float("inf")

    def fee_frac(self, pool_fee_pct: float | None) -> float:
        if self.flat_fee_pct is not None:
            return max(0.0, self.flat_fee_pct) / 100.0
        pct = self.default_fee_pct if pool_fee_pct is None or pool_fee_pct != pool_fee_pct else pool_fee_pct
        return max(0.0, pct) / 100.0


def buy_impact(q_usd: float, quote_reserve_usd: float) -> float:
    """Fractional price impact of a buy: effective price = mid * (1 + impact)."""
    if q_usd <= 0:
        return 0.0
    if quote_reserve_usd <= 0:
        return float("inf")
    return q_usd / quote_reserve_usd


def sell_proceeds(s_usd_at_mid: float, quote_reserve_usd: float) -> float:
    """USD received for selling base tokens whose mid value is s (before fees)."""
    if s_usd_at_mid <= 0 or quote_reserve_usd <= 0:
        return 0.0
    return s_usd_at_mid * quote_reserve_usd / (quote_reserve_usd + s_usd_at_mid)


@dataclass(frozen=True)
class Fill:
    usd: float          # USD spent (buy) or received (sell), net of all costs
    tokens: float       # base tokens bought / sold
    fee_usd: float      # pool fee + network fee
    slippage_usd: float # price-impact cost vs mid


def execute_buy(size_usd: float, mid: float, v24_usd: float, pool_fee_pct: float | None, cm: CostModel,
                age_h: float | None = None) -> Fill:
    """Spend `size_usd` total (incl. network fee). Pool fee taken from input, then AMM impact."""
    if mid <= 0:
        raise ValueError("mid price must be positive")
    after_net = max(0.0, size_usd - cm.network_fee_usd)
    pool_fee = after_net * cm.fee_frac(pool_fee_pct)
    q = after_net - pool_fee
    imp = buy_impact(q, cm.quote_reserve(v24_usd, age_h))
    tokens = 0.0 if imp == float("inf") else q / (mid * (1.0 + imp))
    slip = q - tokens * mid
    return Fill(usd=size_usd, tokens=tokens, fee_usd=cm.network_fee_usd + pool_fee, slippage_usd=slip)


def execute_sell(tokens: float, mid: float, v24_usd: float, pool_fee_pct: float | None, cm: CostModel,
                 age_h: float | None = None) -> Fill:
    """Sell `tokens` at mid `mid`. Pool fee taken from the input tokens, then AMM impact, then network fee."""
    gross_mid = max(0.0, tokens * mid)
    pool_fee = gross_mid * cm.fee_frac(pool_fee_pct)
    s = gross_mid - pool_fee
    out = sell_proceeds(s, cm.quote_reserve(v24_usd, age_h))
    net = max(0.0, out - cm.network_fee_usd)
    return Fill(usd=net, tokens=tokens, fee_usd=pool_fee + min(out, cm.network_fee_usd), slippage_usd=s - out)


def round_trip_cost_frac(size_usd: float, v24_usd: float, pool_fee_pct: float | None, cm: CostModel) -> float:
    """Cost of buying and immediately selling at an unchanged mid, as a fraction of size (shown in the UI)."""
    b = execute_buy(size_usd, 1.0, v24_usd, pool_fee_pct, cm)
    s = execute_sell(b.tokens, 1.0, v24_usd, pool_fee_pct, cm)
    return 1.0 - s.usd / size_usd
