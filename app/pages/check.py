"""Check your backtest: a TOOL, not part of the pre-registered study. User text is shown only through st.dataframe /
st.text (never unsafe_allow_html)."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from app.common import LIVE_PAUSED, attribution, live_budget, load_results, results_fingerprint, risk_note
from graveyard import config
from graveyard.checker import (CALLS_PER_SESSION, LEGEND, MAX_ROWS, SIZE_DEFAULT, SIZE_MAX, SIZE_MIN, CallMeter,
                               CheckClient, LiveSource, cohort_lookup, fmt_ratio, parse_csv, parse_paste, report,
                               run_check, summary)
from graveyard.costs import CostModel
from graveyard.report import cost_model

DEMO_FILE = Path(__file__).resolve().parent.parent / "check_demo.json"
LIVE_OFF = "Live checks are off: no CoinGecko API key is configured for this app."
TABLE_COLS = {"line": "LINE", "pool": "POOL", "primary": "FLAG", "exit_vol_1h": "EXIT-HOUR VOLUME $",
              "exit_ratio": "EXIT CLOSE ÷ LAST TRADABLE CLOSE", "modelled_fill_usd": "MODELLED EXIT FILL $",
              "entry_vol_1h": "ENTRY-HOUR VOLUME $", "status": "TODAY", "last_trade": "LAST TRADE",
              "in_live_search": "IN LIVE SEARCH", "other_flags": "OTHER FLAGS"}

st.title("Check your backtest")
st.caption("TOOL · not part of the pre-registered study")
st.markdown("Paste Solana pool addresses, or upload a CSV of trades, and the tool flags hours where the data shows "
            "too little trading for the trade as entered. It uses the study's rules: alive (D1), tradable hour (D3) "
            "and the same depth model.")


@st.cache_data(show_spinner=False)
def _demo(mtime_ns: int) -> dict:  # keyed on the file's mtime so a rebuilt demo shows at once
    return json.loads(DEMO_FILE.read_text())


@st.cache_data(show_spinner=False)
def _cohort(fingerprint: tuple) -> dict:  # keyed on the result files, like load_results
    data = load_results()
    return cohort_lookup(data.get("cohort"), data.get("universe_public"))


def _cm(data: dict) -> CostModel:
    cal = data.get("calibration_age")
    try:
        return cost_model(cal, "q50") if cal else CostModel(k=1.0)
    except ValueError:
        return CostModel(k=1.0)


def show_results(results: list[dict], summ: dict, key: str, your: bool = True) -> None:
    if summ.get("exits"):
        st.markdown(f"**{summ['untradable']} of {'your ' if your else ''}{summ['exits']} exits fall in an hour where "
                    f"less than {'your trade size' if your else '$500'} traded.**")
        st.markdown(f"{summ['zero_fill']} exits would fill at about $0 under our depth model (modelled).")
    if summ.get("n"):
        st.markdown(f"{summ['dead']} of {summ['n']} pools are dead today (the study's alive rule).")
    if summ.get("survivor_note"):
        st.info(summ["survivor_note"])
    df = pd.DataFrame(results)
    df["other_flags"] = [", ".join(f for f in fl if f != p) for fl, p in zip(df["flags"], df["primary"])]
    for c in TABLE_COLS:
        if c not in df:
            df[c] = None
    for c in ("entry_vol_1h", "exit_vol_1h", "modelled_fill_usd"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    view = df[list(TABLE_COLS)].rename(columns=TABLE_COLS)
    view["EXIT CLOSE ÷ LAST TRADABLE CLOSE"] = df["exit_ratio"].map(
        lambda r: "—" if r is None or pd.isna(r) else fmt_ratio(r))
    ev = st.dataframe(view, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                      key=f"tbl_{key}",
                      column_config={c: st.column_config.NumberColumn(format="dollar") for c in
                                     ("ENTRY-HOUR VOLUME $", "EXIT-HOUR VOLUME $", "MODELLED EXIT FILL $")})
    sel = (ev.selection.rows if ev is not None and hasattr(ev, "selection") else []) or []
    i = sel[0] if sel else 0
    st.caption("Why (select a row to read its flag):")
    st.text(f"{df['pool'].iloc[i]}: {df['why'].iloc[i]}")
    with st.expander("What the flags mean"):
        st.dataframe(pd.DataFrame({"FLAG": list(LEGEND), "MEANING": list(LEGEND.values())}), hide_index=True,
                     width="stretch")


data = load_results()
c1, c2 = st.columns([3, 2])
pasted = c1.text_area(f"Pool addresses, one per line, up to {MAX_ROWS} (GeckoTerminal or Solscan links work)", height=120,
                      key="check_paste")
upload = c2.file_uploader("…or a CSV up to 200 KB: pool_address, entry_time, exit_time, size_usd (UTC)", type=["csv"],
                          key="check_csv")
size = c2.number_input("Trade size for pasted addresses (USD)", SIZE_MIN, SIZE_MAX, SIZE_DEFAULT, step=100.0)
go = st.button("Check", type="primary")

if go and (pasted.strip() or upload is not None):
    if upload is not None:
        rows, rejected, err = parse_csv(upload.getvalue())
    else:
        (rows, rejected), err = parse_paste(pasted, size), None
    if err:
        st.error(err)
    elif not rows:
        st.error("No valid Solana pool addresses found.")
    if rejected:
        st.caption(f"Not run ({len(rejected)}):")
        st.dataframe(pd.DataFrame([{"LINE": r.line, "INPUT": r.text, "REASON": r.reason} for r in rejected]),
                     hide_index=True, width="stretch")
    if rows:
        cohort = _cohort(results_fingerprint())
        off = None if config.has_key() else LIVE_OFF
        if off is None and live_budget().remaining() <= 0:
            off = LIVE_PAUSED
        used = st.session_state.setdefault("check_calls", 0)
        if off is None and used >= CALLS_PER_SESSION:
            off = f"Call limit for this session reached ({CALLS_PER_SESSION} calls)."
        meter = CallMeter(session_used=used, daily=live_budget())
        source = LiveSource(CheckClient(), meter) if off is None else None
        bar = st.progress(0.0, text=f"Checking {len(rows)} pools…")
        res = run_check(rows, cohort, source, _cm(data), live_off_reason=off,
                        done=st.session_state.setdefault("check_done", {}),
                        progress=lambda i, n: bar.progress(i / n, text=f"Checked {i} of {n}"))
        bar.empty()
        st.session_state["check_calls"] = meter.session_used
        if res.rejected:
            st.dataframe(pd.DataFrame([{"LINE": r.line, "INPUT": r.text, "REASON": r.reason} for r in res.rejected]),
                         hide_index=True, width="stretch")
        if res.results:
            fl = data.get("fourth_lie") or {}
            lead = fl.get("lead_win_rates") or {}
            uni = data.get("universe_public")
            dead_share = (1 - uni["alive"].mean()) if uni is not None and len(uni) else None
            surv = (lead.get("survivors_gross_on_time") or {}).get("estimate")
            allg = (lead.get("all_gross_on_time") or {}).get("estimate")
            summ = summary(res.results, rows, dead_share, surv, allg)
            st.subheader(f"Your pools ({len(rows)})")
            if res.note == "time":
                st.warning("The 60 s limit for one check was reached. Press Check again to continue; pools already "
                           "checked are not fetched again.")
            show_results(res.results, summ, "user")
            st.download_button("Download the report (CSV)", report(res.results, rows).to_csv(index=False),
                               "backtest_check.csv", "text/csv")
            if source is not None:
                st.caption(f"{res.calls} CoinGecko calls for this check.")
        if off:
            st.caption(off)
elif go:
    st.error("No valid Solana pool addresses found.")

st.divider()
demo = _demo(DEMO_FILE.stat().st_mtime_ns)
st.subheader("Demo: 10 pools from our 2025 sample")
st.caption("Entry and exit times from the published R4 trades ($500 buy, 1 h late); the exhibit pool exits in its "
           "print hour. Precomputed from the study's candles, no API call.")
show_results(demo["results"], demo["summary"], "demo", your=False)

attribution()
risk_note()
