"""Check your backtest: a TOOL, not part of the pre-registered study. User text is shown only through st.dataframe /
st.text (never unsafe_allow_html)."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from app.common import LIVE_PAUSED, attribution, live_budget, live_client, load_results, results_fingerprint, risk_note
from graveyard import config
from graveyard.checker import (CALLS_PER_SESSION, LEGEND, MAX_PASTE_CHARS, MAX_REJECTED_SHOWN, MAX_ROWS,
                               MAX_UPLOAD_BYTES, NO_FLAG, SIZE_DEFAULT, SIZE_MAX, SIZE_MIN, CallMeter, LiveSource,
                               cohort_lookup, fmt_ratio, parse_csv, parse_paste, report, run_check, summary)
from graveyard.costs import CostModel
from graveyard.report import cost_model

DEMO_FILE = Path(__file__).resolve().parent.parent / "check_demo.json"
LIVE_OFF = "Live checks are off: no CoinGecko API key is configured for this app."
TABLE_COLS = {"line": "LINE", "pool_short": "POOL", "primary": "FLAG", "also": "ALSO FLAGGED",
              "exit_vol_1h": "EXIT-HOUR $", "exit_ratio_txt": "EXIT PRICE ÷ LAST TRADABLE",
              "modelled_fill_usd": "MODELLED FILL $"}
WIDTHS = {"LINE": 40, "POOL": 96, "FLAG": 178, "ALSO FLAGGED": 318, "EXIT-HOUR $": 100,
          "EXIT PRICE ÷ LAST TRADABLE": 212, "MODELLED FILL $": 128}
# widths fit 1440 px; the full pool, status, entry hour, all flags and the reason go in the WHY line
# parse_csv rejects files over MAX_UPLOAD_BYTES. The widget can only state whole MB, so its hint is replaced with the
# real limit: the one place the limit is shown.
MAX_UPLOAD_KB = MAX_UPLOAD_BYTES // 1000
UPLOAD_HINT_CSS = ("<style>[data-testid='stFileUploaderDropzoneInstructions'] span {display: none;}"
                   "[data-testid='stFileUploaderDropzoneInstructions'] > div::after {content: '%d KB per file \\2022  "
                   "CSV'; font-size: 0.875rem; opacity: 0.7;}</style>" % MAX_UPLOAD_KB)


def short(a: str) -> str:
    return f"{a[:4]}…{a[-4:]}" if isinstance(a, str) and len(a) > 12 else a

st.title("Check your backtest")
st.caption("TOOL · not part of the pre-registered study")
st.markdown("Paste Solana pool addresses, or upload a CSV of trades, and the tool flags hours where the data shows "
            "too little trading for the trade as entered. It uses the study's alive rule, its post-hoc tradable-hour "
            "rule and the same depth model.")


@st.cache_data(show_spinner=False)
def _demo(mtime_ns: int) -> dict:  # keyed on the file's mtime so a rebuilt demo shows at once
    return json.loads(DEMO_FILE.read_text())


@st.cache_data(show_spinner=False)
def _cohort(fingerprint: tuple) -> dict:  # keyed on the result files, like load_results
    data = load_results()
    return cohort_lookup(data.get("cohort"), data.get("universe_public"),
                         (data.get("run_meta") or {}).get("snapshot_at"))


def _cm(data: dict) -> CostModel:
    cal = data.get("calibration_age")
    try:
        return cost_model(cal, "q50") if cal else CostModel(k=1.0)
    except ValueError:
        return CostModel(k=1.0)


def show_rejected(rejected: list) -> None:
    """At most MAX_REJECTED_SHOWN rows, so a long paste of junk cannot build a huge table."""
    st.dataframe(pd.DataFrame([{"LINE": r.line, "INPUT": r.text, "REASON": r.reason}
                               for r in rejected[:MAX_REJECTED_SHOWN]]), hide_index=True, width="stretch")
    if len(rejected) > MAX_REJECTED_SHOWN:
        st.caption(f"…and {len(rejected) - MAX_REJECTED_SHOWN:,} more.")


def show_results(results: list[dict], summ: dict, key: str, your: bool = True) -> None:
    if summ.get("exits"):
        st.markdown(f"**{summ['untradable']} of {'your ' if your else ''}{summ['exits']} exits fall in an hour where "
                    f"less than {'your trade size' if your else '$500'} traded.**")
        z = summ["zero_fill"]
        st.markdown(f"{z} exit{'' if z == 1 else 's'} would fill at about $0 under our depth model (modelled). "
                    "A row shows its first flag under FLAG and the rest under ALSO FLAGGED.")
    if summ.get("n"):
        when = summ.get("when", "today")
        when = ("(the study's alive rule; live today, or as of the study's snapshot for pools in its cohort)"
                if when == "mixed" else f"{when} (the study's alive rule)")
        st.markdown(f"{summ['dead']} of {summ['n']} pools are dead {when}.")
    if summ.get("survivor_note"):
        st.info(summ["survivor_note"])
    df = pd.DataFrame(results)
    df["also"] = [", ".join(f for f in fl if f != p) for fl, p in zip(df["flags"], df["primary"])]
    df["pool_short"] = df["pool"].map(short)
    for c in ("entry_vol_1h", "exit_vol_1h", "modelled_fill_usd", "exit_ratio"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce") if c in df else float("nan")
    df["exit_ratio_txt"] = df["exit_ratio"].map(lambda r: "—" if pd.isna(r) else fmt_ratio(r))
    view = df[list(TABLE_COLS)].rename(columns=TABLE_COLS)
    cfg = {c: st.column_config.Column(width=w) for c, w in WIDTHS.items()}
    # Money as text: Streamlit 1.68 shows an empty number cell as "None" (a Styler's na_rep is ignored), and "—" is
    # wanted. These two columns then sort as text; the rest sort as before.
    for c in ("EXIT-HOUR $", "MODELLED FILL $"):
        view[c] = view[c].map(lambda v: "—" if pd.isna(v) else f"${v:,.2f}")
        cfg[c] = st.column_config.TextColumn(width=WIDTHS[c], alignment="right")
    ev = st.dataframe(view, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                      key=f"tbl_{key}", column_config=cfg)
    sel = (ev.selection.rows if ev is not None and hasattr(ev, "selection") else []) or []
    x = df.iloc[sel[0] if sel else 0]
    st.caption("Why (select a row to read its flags):")
    ev_txt = "" if pd.isna(x.get("entry_vol_1h")) else f" · entry hour traded ${x['entry_vol_1h']:,.2f}"
    flags = ", ".join(x["flags"]) if len(x["flags"]) else NO_FLAG
    st.text(f"{x['pool']}\n{x.get('status', 'unknown')} {x.get('status_when') or 'today'} · last trade {x.get('last_trade', '—')} · in today's "
            f"live search: {x.get('in_live_search', 'not checked')}{ev_txt}\nFlags: {flags}\n{x['why']}")
    with st.expander("What the flags mean"):
        st.dataframe(pd.DataFrame({"FLAG": list(LEGEND), "MEANING": list(LEGEND.values())}), hide_index=True,
                     width="stretch")

data = load_results()
c1, c2 = st.columns([3, 2])
pasted = c1.text_area(f"Pool addresses, one per line, up to {MAX_ROWS} (GeckoTerminal or Solscan links work)",
                      height=120, key="check_paste", max_chars=MAX_PASTE_CHARS)
upload = c2.file_uploader("…or a CSV: pool_address, entry_time, exit_time, size_usd (times in UTC)", type=["csv"],
                          key="check_csv", max_upload_size=1)
st.html(UPLOAD_HINT_CSS)
c2.caption(f"Up to {MAX_ROWS} trades; several trades in one pool are fine. A time is read as the hourly candle that "
           "starts in that hour. If your backtest fills at a candle's close, give that candle's start time.")
size = c2.number_input("Trade size for pasted addresses (USD)", SIZE_MIN, SIZE_MAX, SIZE_DEFAULT, step=100.0)
go = st.button("Check", type="primary")
st.caption("Nothing you paste is saved by this app.")

if go and (pasted.strip() or upload is not None):
    if upload is not None:
        rows, rejected, err = parse_csv(upload.getvalue())
    elif len(pasted) > MAX_PASTE_CHARS:  # the box stops typing at the limit; this catches anything sent around it
        rows, rejected, err = [], [], f"The pasted text is longer than {MAX_PASTE_CHARS:,} characters."
    else:
        (rows, rejected), err = parse_paste(pasted, size), None
    if err:
        st.error(err)
    elif not rows:
        st.error("No valid Solana pool addresses found.")
    if rejected:
        st.caption(f"Not run ({len(rejected):,}):")
        show_rejected(rejected)
    if rows:
        cohort = _cohort(results_fingerprint())
        off = None if config.has_key() else LIVE_OFF
        if off is None and live_budget().remaining() <= 0:
            off = LIVE_PAUSED
        used = st.session_state.setdefault("check_calls", 0)
        if off is None and used >= CALLS_PER_SESSION:
            off = f"Call limit for this session reached ({CALLS_PER_SESSION} calls)."
        meter = CallMeter(session_used=used, daily=live_budget())
        source = LiveSource(live_client(), meter) if off is None else None
        bar = st.progress(0.0, text=f"Checking {len(rows)} pools…")
        res = run_check(rows, cohort, source, _cm(data), live_off_reason=off,
                        done=st.session_state.setdefault("check_done", {}),
                        progress=lambda i, n: bar.progress(i / n, text=f"Checked {i} of {n}"))
        bar.empty()
        st.session_state["check_calls"] = meter.session_used
        if res.rejected:
            show_rejected(res.rejected)
        if res.results:
            fl = data.get("fourth_lie") or {}
            lead = fl.get("lead_win_rates") or {}
            uni = data.get("universe_public")
            dead_share = (1 - uni["alive"].mean()) if uni is not None and len(uni) else None
            surv = (lead.get("survivors_gross_on_time") or {}).get("estimate")
            allg = (lead.get("all_gross_on_time") or {}).get("estimate")
            summ = summary(res.results, rows, dead_share, surv, allg)
            n_pools = len({r.pool for r in rows})
            st.subheader(f"Your pools ({n_pools})" if n_pools == len(rows) else
                         f"Your trades ({len(rows)} in {n_pools} pool{'' if n_pools == 1 else 's'})")
            if res.note == "time":
                st.warning("The 60 s limit for one check was reached. Press Check again to continue; pools already "
                           "checked are not fetched again.")
            show_results(res.results, summ, "user")
            st.download_button("Download the report (CSV)", report(res.results, rows).to_csv(index=False),
                               "backtest_check.csv", "text/csv")
            if source is not None:
                st.caption(f"{res.calls} CoinGecko call{'' if res.calls == 1 else 's'} for this check.")
        if off:
            st.caption(off)
elif go:
    st.error("No valid Solana pool addresses found.")

st.divider()
demo = _demo(DEMO_FILE.stat().st_mtime_ns)
st.subheader("Demo: 10 pools from our 2025 sample")
st.caption("Entry and exit times from the published R4 trades ($500 buy, 1 h late); the exhibit pool exits in its "
           "print hour. Precomputed from the study's candles, no API call. These 10 pools were chosen to show each "
           "flag, not sampled at random; the study's rate is in the main pages.")
show_results(demo["results"], demo["summary"], "demo", your=False)

attribution()
risk_note()
