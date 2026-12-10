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


# Palette (matches .streamlit/config.toml): one text colour, one neutral, one accent.
INK, GREY, ACCENT = "#1c1f23", "#85898e", "#b4493d"

CSS = """
<style>
.hero {font-size: 4.25rem; font-weight: 700; letter-spacing: -0.03em; line-height: 1.05; margin: 0.75rem 0 0.5rem;
       font-variant-numeric: tabular-nums;}
.hero .arrow {color: #85898e; font-weight: 400; padding: 0 0.15em;}
.lede {font-size: 1.2rem; line-height: 1.55; color: #3d4248; max-width: 44rem; margin-bottom: 1.25rem;}
[data-testid="stMainBlockContainer"] {padding-top: 2.5rem; max-width: 1180px;}
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {max-width: 52rem;}
[data-testid="stMetricValue"] {font-variant-numeric: tabular-nums;}
[data-testid="stCaptionContainer"] {color: #6b7075;}
h1 {letter-spacing: -0.02em;}
</style>
"""


def style() -> None:
    """Font loading is in config.toml; this adds spacing and the hero number style."""
    st.markdown(CSS, unsafe_allow_html=True)


STATIC_ONLY = ("Live data is off: no CoinGecko API key is configured for this app. Showing the pre-registered "
               "static results only.")


def solscan(address: str) -> str:
    """Explorer link for a Solana pool or wallet account."""
    return f"https://solscan.io/account/{address}"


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


PARQUETS = ("grid", "waterfall", "shapley", "bracket", "trades_public", "universe_public", "survivor_gap_v1")
JSONS = ("calibration_age", "run_meta", "headline", "probe_megafilter", "probe_completeness", "sol_reference",
         "sampling_summary", "fourth_lie", "headline_posthoc", "artefact_check")
CSVS = ("win_rate_table", "cohort", "sampling_log_summary", "executability", "d1_sensitivity", "activity_terciles")
NAIVE_LABELS = {"alive": "alive today (D1)", "in_megafilter": "returned by megafilter today",
                "alive_t90": "alive 90 days after launch", None: "none (fallback headline)"}


@st.cache_data(show_spinner=False)
def load_results() -> dict:
    """Public, committed aggregates only (data/results). No prices or candles are stored there."""
    r = config.RESULTS_DIR
    out: dict = {}
    for name in PARQUETS:
        p = r / f"{name}.parquet"
        out[name] = pd.read_parquet(p) if p.exists() else None
    for name in JSONS:
        p = r / f"{name}.json"
        out[name] = json.loads(p.read_text()) if p.exists() else None
    for name in CSVS:
        p = r / f"{name}.csv"
        out[name] = pd.read_csv(p) if p.exists() else None
    return out


def provenance(data: dict) -> None:
    m = data.get("run_meta") or {}
    if m:
        st.caption(f"Pre-registered: prereg-v1 `{str(m.get('prereg_v1', '?'))[:8]}` · prereg-v2 "
                   f"`{str(m.get('prereg_v2', '?'))[:8]}` · prereg-v2.1 `{str(m.get('prereg_v2_1', '?'))[:8]}` · "
                   f"prereg-v2.2 `{str(m.get('prereg_v2_2', '?'))[:8]}` · prereg-v2.3 `{str(m.get('prereg_v2_3', '?'))[:8]}` · "
                   f"results commit `{str(m.get('git_commit', '?'))[:8]}` · "
                   f"snapshot {str(m.get('snapshot_at', '?'))[:10]} · {m.get('n_pools', '?')} pools, "
                   f"{m.get('n_clusters', '?')} sampling clusters, {m.get('n_boot', '?')} bootstrap resamples")


def fmt_est(est, lo, hi, estimable=True, digits: int = 1, indicative: bool = False) -> str:
    if not estimable or pd.isna(est):
        return "not estimable (n < 30)"
    return f"{pct(est, digits)}  [{pct(lo, digits)}, {pct(hi, digits)}]" + ("  (indicative, n < 100)" if indicative else "")


def require(data: dict, *names: str) -> bool:
    missing = [n for n in names if data.get(n) is None]
    if missing:
        st.info("No results yet: " + ", ".join(missing) + " not found in data/results. "
                "Build the universe and run the backtests first (see README).")
        return False
    return True


def pct(x: float, digits: int = 1) -> str:
    return "—" if x is None or pd.isna(x) else f"{x * 100:+,.{digits}f}%"


def pct_plain(x: float, digits: int = 1) -> str:
    return "—" if x is None or pd.isna(x) else f"{x * 100:.{digits}f}%"


# R4 / D3: the number formerly labelled "honest"
AFTER_ALL = "after all three corrections (pre-registered)"


def relabel(label: str) -> str:
    """Display label for waterfall rows written before the D3 rename (committed results keep their strings)."""
    return (str(label).replace(" = honest", " = " + AFTER_ALL)
            .replace("Fragility: honest without", "Fragility: after all three corrections, without"))


def view_label(view: str) -> str:
    return {"honest": AFTER_ALL, "gross_on_time": "gross, on time"}.get(view, view)


def posthoc_panel(data: dict) -> None:
    """Post-hoc tradable-print exit (prereg D3), only if it was run: pre-registered column first with its badge,
    post-hoc bracket beside it with a differently coloured badge, never in its place."""
    ph = data.get("headline_posthoc")
    if not ph:
        return
    st.subheader("Post-hoc: tradable-print exit")
    st.markdown(":red-badge[post-hoc, 10 Dec] " + ph.get("wording", ""))
    g = data.get("grid")
    size = float((data.get("headline") or {}).get("headline_size_usd", 500.0))

    def pre(universe, costs, lag, metric):
        if g is None:
            return float("nan")
        c = g[(g.rule == "R4") & (g.size_usd == size) & (g.k_q == "q50") & (g["drop"] == "0")
              & (g.universe == universe) & (g.costs == costs) & (g.lag_bars == lag) & (g.metric == metric)]
        return float(c.estimate.iloc[0]) if len(c) else float("nan")

    spec = [("share winning, alive today, gross on time", ("survivors", False, 0, "hit"), pct_plain),
            ("share winning, all pools, gross on time", ("all", False, 0, "hit"), pct_plain),
            ("share winning, all pools, after all three corrections", ("all", True, 1, "hit"), pct_plain),
            ("median, all pools, after all three corrections", ("all", True, 1, "median"), pct),
            ("mean, alive today, gross on time", ("survivors", False, 0, "mean"), pct),
            ("mean, all pools, after all three corrections", ("all", True, 1, "mean"), pct)]
    rows = {r["bracket_end"]: r for r in ph.get("rows", [])}
    lo, hi = rows.get("low", {}), rows.get("high", {})
    st.dataframe(pd.DataFrame({
        "R4, $%s" % f"{size:,.0f}": [s_[0] for s_ in spec],
        "pre-registered": [f(pre(*a)) for _, a, f in spec],
        "post-hoc, stranded = total loss": [f(lo.get(k, float("nan"))) for k, _, f in spec],
        "post-hoc, stranded sold at last tradable close": [f(hi.get(k, float("nan"))) for k, _, f in spec]}),
        hide_index=True, width="stretch")
    sh = ph.get("stranded_share") or {}
    st.caption(f":gray-badge[pre-registered] column unchanged. Post-hoc: {ph.get('scope', '')}; stranded "
               f"{pct_plain(sh.get('1', sh.get(1)))} of positions (1 h late). " + ph.get("note", ""))
