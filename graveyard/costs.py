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


@dataclass(frozen=True)
class CostModel:
    k: float                          # reserve per $ of trailing-24h volume (calibrated)
    slippage_mult: float = 1.0        # sensitivity: 0.5 / 1 / 2
    network_fee_usd: float = NETWORK_FEE_USD
    default_fee_pct: float = DEFAULT_FEE_PCT

    def quote_reserve(self, v24_usd: float) -> float:
        """Q = R/2 with R = k*V24, then scaled down by slippage_mult (bigger mult -> thinner pool)."""
        r = max(0.0, self.k * max(0.0, v24_usd))
        return (r / 2.0) / self.slippage_mult if self.slippage_mult > 0 else float("inf")

    def fee_frac(self, pool_fee_pct: float | None) -> float:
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


def execute_buy(size_usd: float, mid: float, v24_usd: float, pool_fee_pct: float | None, cm: CostModel) -> Fill:
    """Spend `size_usd` total (incl. network fee). Pool fee taken from input, then AMM impact."""
    if mid <= 0:
        raise ValueError("mid price must be positive")
    after_net = max(0.0, size_usd - cm.network_fee_usd)
    pool_fee = after_net * cm.fee_frac(pool_fee_pct)
    q = after_net - pool_fee
    imp = buy_impact(q, cm.quote_reserve(v24_usd))
    tokens = 0.0 if imp == float("inf") else q / (mid * (1.0 + imp))
    slip = q - tokens * mid
    return Fill(usd=size_usd, tokens=tokens, fee_usd=cm.network_fee_usd + pool_fee, slippage_usd=slip)


def execute_sell(tokens: float, mid: float, v24_usd: float, pool_fee_pct: float | None, cm: CostModel) -> Fill:
    """Sell `tokens` at mid `mid`. Pool fee taken from the input tokens, then AMM impact, then network fee."""
    gross_mid = max(0.0, tokens * mid)
    pool_fee = gross_mid * cm.fee_frac(pool_fee_pct)
    s = gross_mid - pool_fee
    out = sell_proceeds(s, cm.quote_reserve(v24_usd))
    net = max(0.0, out - cm.network_fee_usd)
    return Fill(usd=net, tokens=tokens, fee_usd=pool_fee + min(out, cm.network_fee_usd), slippage_usd=s - out)


def round_trip_cost_frac(size_usd: float, v24_usd: float, pool_fee_pct: float | None, cm: CostModel) -> float:
    """Cost of buying and immediately selling at an unchanged mid, as a fraction of size (shown in the UI)."""
    b = execute_buy(size_usd, 1.0, v24_usd, pool_fee_pct, cm)
    s = execute_sell(b.tokens, 1.0, v24_usd, pool_fee_pct, cm)
    return 1.0 - s.usd / size_usd
