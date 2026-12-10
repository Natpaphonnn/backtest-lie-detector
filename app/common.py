"""Shared UI helpers: attribution, risk wording, data loading."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pandas as pd
import streamlit as st

from graveyard import config

CG_API_URL = "https://www.coingecko.com/en/api/?utm_source=graveyard-backtester&utm_medium=referral"
GT_URL = "https://www.geckoterminal.com/?utm_source=graveyard-backtester&utm_medium=referral"

RULE_LABELS = {"R1": "R1 · Launch momentum", "R2": "R2 · Volume breakout", "R3": "R3 · Dip buy",
               "R4": "R4 · Hold baseline"}
METRIC_LABELS = {"mean_ret": "Mean net return / trade", "hit_rate": "Hit rate",
                 "worst_ret": "Worst trade", "max_dd_units": "Max drawdown (trade-size units)"}


# Terminal palette (matches .streamlit/config.toml). Green/red only for gain/loss or real-vs-fake contrast.
BG, PANEL, BORDER = "#0B0B0C", "#131416", "#26282B"
INK, GREY, AMBER, GREEN, RED = "#E6E6E6", "#8A8F98", "#FFA028", "#2DBE60", "#F0443A"
STEP = "#4A4E55"  # neutral bar for intermediate steps
ACCENT = AMBER
MONO, SANS = "'IBM Plex Mono', monospace", "'IBM Plex Sans', sans-serif"

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500;600&display=swap');
[data-testid="stMainBlockContainer"] {padding: 3.25rem 2.25rem 2rem; max-width: none;}
[data-testid="stHeader"] {background: #0B0B0C; border-bottom: 1px solid #26282B; height: 2.25rem;}
[data-testid="stVerticalBlock"] {gap: 0.7rem;}
[data-testid="stHeaderActionElements"] {display: none;}
h1 {font-family: 'IBM Plex Sans', sans-serif !important; font-weight: 500 !important; font-size: 1.6rem !important;
    letter-spacing: -0.01em; padding: 0.4rem 0 0 !important;}
[data-testid="stHeading"] h3, .sect {font-family: 'IBM Plex Mono', monospace !important; font-size: 0.72rem !important;
    font-weight: 500 !important; text-transform: uppercase; letter-spacing: 0.14em; color: #FFA028 !important;
    border-bottom: 1px solid #26282B; padding: 0.9rem 0 0.35rem !important; margin: 0 0 0.4rem !important;}
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {font-family: 'IBM Plex Sans', sans-serif;
    font-size: 0.92rem; line-height: 1.5; max-width: 62rem;}
[data-testid="stMarkdownContainer"] li::marker {color: #FFA028;}
[data-testid="stCaptionContainer"] p {font-family: 'IBM Plex Mono', monospace !important; font-size: 0.72rem;
    color: #8A8F98; line-height: 1.5;}
[data-testid="stExpander"] details {border: 1px solid #26282B; border-radius: 0; background: #131416;}
[data-testid="stExpander"] summary p {font-family: 'IBM Plex Mono', monospace !important; font-size: 0.74rem !important;
    text-transform: uppercase; letter-spacing: 0.1em; color: #E6E6E6;}
[data-testid="stMetric"] {background: #131416; border: 1px solid #26282B; padding: 0.6rem 0.8rem;}
[data-testid="stMetricLabel"] p {font-size: 0.68rem !important; text-transform: uppercase; letter-spacing: 0.1em;
    color: #8A8F98 !important; font-family: 'IBM Plex Mono', monospace !important;}
[data-testid="stMetricValue"] {font-size: 1.7rem; font-variant-numeric: tabular-nums;}
[data-testid="stWidgetLabel"] p {font-size: 0.68rem !important; text-transform: uppercase; letter-spacing: 0.1em;
    color: #8A8F98 !important; font-family: 'IBM Plex Mono', monospace !important;}
.stButton button, .stDownloadButton button {font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.08em;
    border: 1px solid #26282B; background: #131416;}
[data-testid="stSidebarNav"] a span {font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.04em;}
[data-testid="stSidebarNav"] a[aria-current="page"] {border-left: 2px solid #FFA028; background: #131416;}
.statusbar {font-family: 'IBM Plex Mono', monospace; font-size: 0.7rem; color: #8A8F98; letter-spacing: 0.04em;
    border: 1px solid #26282B; background: #131416; padding: 0.3rem 0.7rem; white-space: nowrap; overflow: hidden;
    text-overflow: ellipsis;}
.statusbar b {font-weight: 500; color: #5E636B; margin-right: 0.35rem;}
.statusbar span {color: #C4C8CE;}
.statusbar i {font-style: normal; color: #3A3D42; padding: 0 0.55rem;}
.kpis {display: grid; grid-template-columns: repeat(4, 1fr); border: 1px solid #26282B; background: #131416;}
.kpi {padding: 0.75rem 1rem 0.85rem; border-right: 1px solid #26282B;}
.kpi:last-child {border-right: none;}
.kpi .l {font-family: 'IBM Plex Mono', monospace; font-size: 0.68rem; text-transform: uppercase; letter-spacing: 0.1em;
    color: #8A8F98;}
.kpi .s {font-family: 'IBM Plex Mono', monospace; font-size: 0.66rem; color: #5E636B; margin-top: 0.1rem;}
.kpi .v {font-family: 'IBM Plex Mono', monospace; font-size: 2.15rem; font-weight: 500; color: #E6E6E6;
    font-variant-numeric: tabular-nums; line-height: 1.15; margin-top: 0.35rem;}
.kpi .v.amber {color: #FFA028;} .kpi .v.red {color: #F0443A;}
.kpis.small {margin-bottom: 1.1rem;}
.kpis.small .kpi {padding: 0.5rem 0.9rem 0.6rem;}
.kpis.small .kpi .v {font-size: 1.45rem; margin-top: 0.2rem;}
iframe[title="st.iframe"] {display: block;}
.tagline {font-family: 'IBM Plex Sans', sans-serif; font-size: 1.15rem; font-weight: 600; color: #FFA028; margin: 0.1rem 0 0.2rem;}
.lede {font-family: 'IBM Plex Sans', sans-serif; font-size: 0.98rem; color: #B9BDC3; margin: 0.15rem 0 0.4rem;}
</style>
"""


def style() -> None:
    """Fonts and colours are in config.toml; this adds density, section labels, tiles and the status bar."""
    st.markdown(CSS, unsafe_allow_html=True)


def section(label: str) -> None:
    """Small uppercase amber section label (terminal style)."""
    st.markdown(f'<div class="sect">{label}</div>', unsafe_allow_html=True)


def kpi_tiles(tiles: list[tuple[str, str, str, str]], small: bool = False) -> None:
    """tiles: (label, sub-label, value, tone) with tone in {'', 'amber', 'red'}."""
    cells = "".join(f'<div class="kpi"><div class="l">{lab}</div><div class="s">{sub}</div>'
                    f'<div class="v {tone}">{val}</div></div>' for lab, sub, val, tone in tiles)
    st.markdown(f'<div class="kpis{" small" if small else ""}" style="grid-template-columns: repeat({len(tiles)}, 1fr)">'
                f'{cells}</div>', unsafe_allow_html=True)


def status_bar(data: dict) -> None:
    """One thin line on every page: data source, cohort, rule, pre-registration, as-of date of the data pull."""
    uni, m, hd = data.get("universe_public"), data.get("run_meta") or {}, data.get("headline") or {}
    size = float(hd.get("headline_size_usd", 500.0))
    items = [("DATA", "CoinGecko Onchain")]
    if uni is not None:
        items += [("COHORT", f"{len(uni):,} pools"), ("ALIVE", f"{int(uni['alive'].sum()):,}")]
    items += [("RULE", f"${size:,.0f} / +2h entry / 30d hold"), ("PREREG", "v2.3")]
    if m.get("snapshot_at"):
        items.append(("AS-OF", str(m["snapshot_at"])[:10]))
    st.markdown('<div class="statusbar">' + "<i>·</i>".join(f"<b>{k}</b><span>{v}</span>" for k, v in items)
                + "</div>", unsafe_allow_html=True)


def _signed_colour(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return "" if pd.isna(v) or v == 0 else (f"color: {GREEN}" if v > 0 else f"color: {RED}")
    s = str(v).strip()
    if not s or s[0] not in "+-−" or s.lstrip("+-−").startswith(("0.0%", "0.00%", "0%")):
        return ""
    return f"color: {GREEN}" if s[0] == "+" else f"color: {RED}"


_NUMLIKE = re.compile(r"^[+\-−$]?\s?[\d.,]+")


def _numeric_columns(df: pd.DataFrame) -> list:
    out = []
    for c in df.columns:
        col = df[c]
        if pd.api.types.is_bool_dtype(col):
            continue
        if pd.api.types.is_numeric_dtype(col):
            out.append(c)
        elif col.dtype == object:
            vals = [str(v).strip() for v in col if isinstance(v, str) and v.strip()]
            if vals and sum(bool(_NUMLIKE.match(v)) for v in vals) >= 0.8 * len(vals):
                out.append(c)
    return out


def blotter(df: pd.DataFrame, signed=(), right="auto", fmt: dict | None = None, **kw):
    """Terminal-blotter table: UPPERCASE headers, mono, faint zebra, green/red on signed P&L columns, numbers
    right-aligned. Presentation only: values are the same strings/numbers the page
    already computed. Sorting stays on."""
    up = {c: (str(c).upper() if isinstance(c, str) else c) for c in df.columns}
    if isinstance(df.columns, pd.MultiIndex):
        df = df.rename(columns=lambda c: str(c).upper())
    else:
        df = df.rename(columns=up)
    if df.index.names and any(isinstance(n, str) for n in df.index.names):
        df = df.rename_axis(index=[n.upper() if isinstance(n, str) else n for n in df.index.names])
    key = lambda c: up.get(c, c)  # noqa: E731
    sty = df.style.format({key(k): v for k, v in (fmt or {}).items()}, precision=2, na_rep="—")
    sty = sty.apply(lambda d: pd.DataFrame([["background-color: #101113" if i % 2 else ""] * d.shape[1]
                                             for i in range(d.shape[0])], index=d.index, columns=d.columns), axis=None)
    sig = [key(c) for c in signed if key(c) in df.columns]
    if sig:
        sty = sty.map(_signed_colour, subset=sig)
    cfg = {key(k): v for k, v in dict(kw.pop("column_config", None) or {}).items()}
    for c in (_numeric_columns(df) if right == "auto" else [key(c) for c in right]):
        if isinstance(c, (str, int)) and c in df.columns and c not in cfg:
            cfg[c] = st.column_config.Column(alignment="right")
    kw.setdefault("width", "stretch")
    return st.dataframe(sty, column_config=cfg, **kw)


STATIC_ONLY = ("Live data is off: no CoinGecko API key is configured for this app. Showing the pre-registered "
               "static results only.")
LIVE_PAUSED = ("Live checks are paused for today: this app's shared daily limit of CoinGecko calls is used up. "
               "The pre-registered results and demos still work; live checks resume at 00:00 UTC.")
DAILY_LIVE_CALL_CAP = 5_000  # app-wide, all live tools, per UTC day (FABLE R6: the key is shared and the app is public)


class LiveBudget:
    """App-wide counter of live CoinGecko calls per UTC day. One instance per server process (st.cache_resource),
    so a page refresh or a new session does not reset it. Thread-safe: Streamlit runs sessions in threads."""

    def __init__(self, cap: int = DAILY_LIVE_CALL_CAP, today=None):
        import threading
        self.cap, self._lock = cap, threading.Lock()
        self._today = today or (lambda: pd.Timestamp.now(tz="UTC").date())
        self._day, self.used = self._today(), 0

    def _roll(self) -> None:
        d = self._today()
        if d != self._day:
            self._day, self.used = d, 0

    def remaining(self) -> int:
        with self._lock:
            self._roll()
            return max(0, self.cap - self.used)

    def spend(self, n: int) -> None:
        with self._lock:
            self._roll()
            self.used += max(0, int(n))


@st.cache_resource
def live_budget() -> LiveBudget:
    return LiveBudget()


LIVE_RPM = 150  # all live tools together, per server process; the key's other project keeps the rest of the 200 cap


@st.cache_resource
def live_limiter():
    """One rate limiter per server process, shared by every live tool, so N sessions cannot send N x LIVE_RPM."""
    from graveyard.client import RateLimiter
    return RateLimiter(LIVE_RPM)


def live_client():
    """The client every live tool uses: 10 s timeout, one retry, short backoff, and the shared rate limiter."""
    from graveyard.checker import CheckClient
    return CheckClient(limiter=live_limiter())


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
         "sampling_summary", "fourth_lie", "headline_posthoc", "artefact_check", "posthoc_d4")
CSVS = ("win_rate_table", "cohort", "sampling_log_summary", "executability", "d1_sensitivity", "activity_terciles")
NAIVE_LABELS = {"alive": "alive today (D1)", "in_megafilter": "returned by megafilter today",
                "alive_t90": "alive 90 days after launch", None: "none (fallback headline)"}


def results_fingerprint(directory: Path | None = None) -> tuple:
    """Cache key for everything read from data/results: the folder plus each file's name, size and mtime (ns).
    A new, removed or rewritten result file changes the key, so a deploy that only changes data still reloads it
    (st.cache_data otherwise keys on the loader's source code alone and would keep serving the old results)."""
    d = Path(directory or config.RESULTS_DIR)
    if not d.is_dir():
        return (str(d),)
    files = sorted((f for f in d.iterdir() if f.is_file()), key=lambda f: f.name)
    return (str(d), *((f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in files))


def load_results() -> dict:
    """Public, committed aggregates only (data/results). No prices or candles are stored there."""
    return _load_results(results_fingerprint(), (PARQUETS, JSONS, CSVS))


@st.cache_data(show_spinner=False)
def _load_results(fingerprint: tuple, names: tuple) -> dict:  # args are the cache key; see results_fingerprint
    r = Path(fingerprint[0])
    parquets, jsons, csvs = names
    out: dict = {}
    for name in parquets:
        p = r / f"{name}.parquet"
        out[name] = pd.read_parquet(p) if p.exists() else None
    for name in jsons:
        p = r / f"{name}.json"
        out[name] = json.loads(p.read_text()) if p.exists() else None
    for name in csvs:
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
    st.markdown(":orange-badge[post-hoc, 10 Dec] " + ph.get("wording", ""))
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
    lo_col, hi_col = "post-hoc, stranded = total loss", "post-hoc, stranded sold at last tradable close"
    blotter(pd.DataFrame({
        "R4, $%s" % f"{size:,.0f}": [s_[0] for s_ in spec],
        "pre-registered": [f(pre(*a)) for _, a, f in spec],
        lo_col: [f(lo.get(k, float("nan"))) for k, _, f in spec],
        hi_col: [f(hi.get(k, float("nan"))) for k, _, f in spec]}),
        signed=["pre-registered", lo_col, hi_col], right=["pre-registered", lo_col, hi_col], hide_index=True)
    sh = ph.get("stranded_share") or {}
    st.caption(f":gray-badge[pre-registered] column unchanged. Post-hoc: {ph.get('scope', '')}; stranded "
               f"{pct_plain(sh.get('1', sh.get(1)))} of positions (1 h late). " + ph.get("note", ""))
