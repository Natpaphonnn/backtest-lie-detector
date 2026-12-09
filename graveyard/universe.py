"""Universe construction exactly as pre-registered in notes/prereg.md (§2–§3)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SEED = 20261209
COHORT_START = pd.Timestamp("2025-04-01T00:00:00Z")
COHORT_END = pd.Timestamp("2025-07-01T00:00:00Z")  # exclusive
HOURS_PER_STRATUM = 200
TARGET_ELIGIBLE = 250
ELIGIBILITY_MIN_VOLUME_USD = 1_000.0
ALIVE_MAX_DAYS_SINCE_TRADE = 30
ALIVE_MIN_RESERVE_USD = 1_000.0
DATA_DAYS_AFTER_LAUNCH = 37

STRATA: dict[str, list[str]] = {
    "pumpswap": ["pumpswap"],
    "raydium": ["raydium", "raydium-clmm"],
    "meteora": ["meteora", "meteora-damm-v2", "meteora-dlmm-pro"],
    "orca": ["orca"],
}
DEX_TO_STRATUM = {d: s for s, ds in STRATA.items() for d in ds}

WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
QUOTE_TOKENS = {WSOL, USDC, USDT}


def decision_time(t0: pd.Timestamp) -> pd.Timestamp:
    """T_d = floor_hour(t0) + 2h: first time a rule may act."""
    return pd.Timestamp(t0).floor("h") + pd.Timedelta(2, unit="h")


def sample_hours(stratum: str, n: int = HOURS_PER_STRATUM, seed: int = SEED) -> list[pd.Timestamp]:
    """Seeded draw of one-hour windows (start times) without replacement from the cohort."""
    hours = pd.date_range(COHORT_START, COHORT_END, freq="h", inclusive="left")
    # stable per-stratum stream derived from the global seed
    rng = np.random.default_rng([seed, sum(map(ord, stratum))])
    idx = rng.choice(len(hours), size=min(n, len(hours)), replace=False)
    return sorted(hours[i] for i in idx)


FALLBACK_B_WINDOWS = 200
FALLBACK_B_SEED_STREAM = [SEED, 2]
FALLBACK_B_PAGES = 2
YOUNG_MAX_AGE = pd.Timedelta(24, unit="h")


def sample_minutes(n: int = FALLBACK_B_WINDOWS) -> list[pd.Timestamp]:
    """Prereg §9 D2: one-minute windows drawn uniformly without replacement from the cohort."""
    n_min = int((COHORT_END - COHORT_START).total_seconds() // 60)
    rng = np.random.default_rng(FALLBACK_B_SEED_STREAM)
    idx = rng.choice(n_min, size=min(n, n_min), replace=False)
    return sorted(COHORT_START + pd.Timedelta(int(m), unit="min") for m in idx)


def age_band_hours(window_start: pd.Timestamp, now: pd.Timestamp, pad_h: float = 1.0) -> tuple[float, float]:
    """Megafilter's pool_created_hour_min/max are ages in hours relative to now."""
    end = window_start + pd.Timedelta(hours=1)
    age_min = (now - end).total_seconds() / 3600 - pad_h
    age_max = (now - window_start).total_seconds() / 3600 + pad_h
    return max(0.0, age_min), age_max


def in_scope(meta: pd.DataFrame) -> pd.Series:
    """Strata DEX + quote-token filter (no information about today's state is used)."""
    return (meta["dex"].isin(DEX_TO_STRATUM)
            & meta["quote_token"].isin(QUOTE_TOKENS)
            & ~meta["base_token"].isin(QUOTE_TOKENS))


def shuffle_candidates(df: pd.DataFrame, seed: int = SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    df = df.sort_values("pool_address").reset_index(drop=True)
    return df.iloc[rng.permutation(len(df))].reset_index(drop=True)


def eligibility(ohlcv: pd.DataFrame, t0: pd.Timestamp) -> tuple[bool, float]:
    """Eligible iff USD volume of hourly candles starting before T_d >= $1,000."""
    if ohlcv is None or ohlcv.empty:
        return False, 0.0
    td = int(decision_time(t0).timestamp())
    vol = float(ohlcv.loc[ohlcv["ts"] < td, "volume_usd"].sum())
    return vol >= ELIGIBILITY_MIN_VOLUME_USD, vol


def label_alive(last_trade_day: pd.Timestamp | None, reserve_usd: float | None, snapshot: pd.Timestamp,
                max_days: int = ALIVE_MAX_DAYS_SINCE_TRADE) -> bool:
    if last_trade_day is None or reserve_usd is None or pd.isna(reserve_usd) or pd.isna(last_trade_day):
        return False
    recent = last_trade_day >= snapshot.floor("D") - pd.Timedelta(days=max_days)
    return bool(recent and reserve_usd >= ALIVE_MIN_RESERVE_USD)


ALIVE_MIN_VOL30_USD = 1_000.0  # prereg §9 D1
T90_DAYS = 90                  # prereg §10.5


def label_alive_vol(vol30_usd: float | None, reserve_usd: float | None) -> bool:
    """Primary rule after prereg §9 D1: >= $1k USD volume in the 30 days before snapshot AND reserve >= $1k."""
    if vol30_usd is None or reserve_usd is None or pd.isna(vol30_usd) or pd.isna(reserve_usd):
        return False
    return bool(vol30_usd >= ALIVE_MIN_VOL30_USD and reserve_usd >= ALIVE_MIN_RESERVE_USD)


def calibrate_k(young: pd.DataFrame) -> float:
    """k = median(reserve / 24h volume) over young in-scope pools with positive volume (prereg §5)."""
    d = young[(young["volume_h24_usd"] > 0) & (young["reserve_usd"] > 0)]
    d = d[d["dex"].isin(DEX_TO_STRATUM)]
    if d.empty:
        raise ValueError("no young pools to calibrate k")
    return float((d["reserve_usd"] / d["volume_h24_usd"]).median())


def k_quartiles(young: pd.DataFrame) -> dict:
    """q25 / q50 / q75 of reserve / 24h volume (prereg §10.3 sensitivity)."""
    d = young[(young["volume_h24_usd"] > 0) & (young["reserve_usd"] > 0) & young["dex"].isin(DEX_TO_STRATUM)]
    r = d["reserve_usd"] / d["volume_h24_usd"]
    return {"q25": float(r.quantile(0.25)), "q50": float(r.median()), "q75": float(r.quantile(0.75))}


@dataclass
class UniverseLog:
    """Every candidate and the reason it was kept or dropped (published with results)."""
    rows: list[dict] = field(default_factory=list)

    def add(self, pool: str, stratum: str, status: str, **extra) -> None:
        self.rows.append({"pool_address": pool, "stratum": stratum, "status": status, **extra})

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows)
