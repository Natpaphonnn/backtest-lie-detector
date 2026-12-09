"""Shared UI helpers: attribution, risk wording, data loading."""
from __future__ import annotations

import json
import os

import pandas as pd
import streamlit as st

from graveyard import config

CG_API_URL = "https://www.coingecko.com/en/api/?utm_source=graveyard-backtester&utm_medium=referral"
GT_URL = "https://www.geckoterminal.com/?utm_source=graveyard-backtester&utm_medium=referral"

RULE_LABELS = {"R1": "R1 · Launch momentum", "R2": "R2 · Volume breakout", "R3": "R3 · Dip buy",
               "R4": "R4 · Hold baseline"}
METRIC_LABELS = {"mean_ret": "Mean net return / trade", "hit_rate": "Hit rate",
                 "worst_ret": "Worst trade", "max_dd_units": "Max drawdown (trade-size units)"}


def init_secrets() -> None:
    """On Streamlit Cloud the key lives in st.secrets; expose it as the env var the client reads."""
    if not os.environ.get("COINGECKO_API_KEY"):
        try:
            k = st.secrets.get("COINGECKO_API_KEY")  # type: ignore[attr-defined]
        except Exception:
            k = None
        if k:
            os.environ["COINGECKO_API_KEY"] = str(k)


def attribution() -> None:
    st.caption(f"Data by CoinGecko API — on-chain data powered by [CoinGecko API]({CG_API_URL}) "
               f"(GeckoTerminal on-chain data). Solana pools only.")


def risk_note() -> None:
    st.caption("Research tool, not financial advice. Backtests are hypothetical, use modelled costs, and do "
               "not predict future results. Most newly launched tokens lose most of their value.")


@st.cache_data(show_spinner=False)
def load_results() -> dict:
    r = config.RESULTS_DIR
    out: dict = {}
    for name in ("universe", "trades", "gap", "universe_log"):
        p = r / f"{name}.parquet"
        out[name] = pd.read_parquet(p) if p.exists() else None
    for name in ("calibration", "run_meta", "probe_megafilter"):
        p = r / f"{name}.json"
        out[name] = json.loads(p.read_text()) if p.exists() else None
    return out


def require(data: dict, *names: str) -> bool:
    missing = [n for n in names if data.get(n) is None]
    if missing:
        st.info("No results yet: " + ", ".join(missing) + " not found in data/results. "
                "Build the universe and run the backtests first (see README).")
        return False
    return True


def pct(x: float, digits: int = 1) -> str:
    return "—" if x is None or pd.isna(x) else f"{x * 100:.{digits}f}%"
