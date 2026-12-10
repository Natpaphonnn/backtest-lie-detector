import pandas as pd
import streamlit as st

from app.common import (LIVE_PAUSED, RULE_LABELS, STATIC_ONLY, attribution, blotter, live_budget, live_client,
                        load_results, pct, risk_note, solscan)
from graveyard import config
from graveyard.costs import age_bucket

MAX_LIVE_CALLS = 10  # per browser session

st.title("Trade explorer")
st.markdown("Every simulated trade, with the arithmetic behind its fill. Select a row to inspect it; "
            "prices are not stored here, but one pool's candles can be loaded live from CoinGecko.")

data = load_results()
tp = data.get("trades_public")
if tp is None:
    st.info("No results yet.")
else:
    ex = (data.get("fourth_lie") or {}).get("exhibit_trade") or {}
    c1, c2, c3, _ = st.columns([1, 1, 1, 1.4])
    rules = sorted(tp.rule.unique())
    rule = c1.selectbox("Rule", rules, index=rules.index("R4") if "R4" in rules else 0,
                        format_func=lambda r: RULE_LABELS.get(r, r))
    size = c2.selectbox("Size", sorted(tp.size_usd.unique()), format_func=lambda s: f"${s:,.0f}",
                        index=sorted(tp.size_usd.unique()).index(500.0) if 500.0 in set(tp.size_usd) else 0)
    lag = c3.radio("Execution", [1, 0], format_func={0: "on time", 1: "1 h late"}.get, horizontal=True)
    t = tp[(tp.rule == rule) & (tp.size_usd == size) & (tp.lag_bars == lag)].sort_values("ret_net")
    show = t[["pool_address", "stratum", "alive", "entry_ts", "exit_ts", "exit_reason", "ret_gross", "ret_net"]]
    st.caption("Pool shows the first and last 4 characters; open it on Solscan, or select the row to copy the "
               "full address below. Why: 24h volume at exit ≈ $0 means the pre-registered depth model fills the sale "
               "at ≈ $0, so net is −100% even when the last printed price was up.")
    n_zero = int((t.v24_exit_usd < 1).sum())
    d4 = data.get("posthoc_d4") or {}
    ub = next((r["share"] for r in d4.get("rows", []) if r["id"] == "e_no_impact"), None)
    st.markdown(f"{n_zero:,} of {len(t):,} exits had under $1 traded in the 24 h before the fill; the pre-registered "
                "depth model fills those at about $0."
                + (f" Upper bound with zero price impact on both entry and exit: {ub:.1%} of trades win (post-hoc, "
                   "D4)." if ub is not None and rule == "R4" and size == 500.0 and lag == 1 else ""))
    st.subheader(f"Blotter · {rule} · ${size:,.0f} · {'1h late' if lag else 'on time'} · {len(show):,} trades")
    ts = lambda x: pd.Timestamp(x).strftime("%m-%d %H:%M")  # noqa: E731  (all trades are in 2025)

    def why(r) -> str:
        """Plain reading of fields already in the row; nothing is recomputed."""
        if r.ret_net <= -0.999 and pd.notna(r.q_exit_usd) and r.q_exit_usd < 1:
            return "no depth at exit → ~$0 fill"
        if r.stopped_trading_before_exit:
            return "pool stopped before exit"
        return ""

    view = pd.DataFrame({"pool": [f"{a[:4]}…{a[-4:]}" for a in show.pool_address], "dex": show.stratum,
                         "alive": show.alive, "entry 2025 UTC": show.entry_ts, "exit 2025 UTC": show.exit_ts,
                         "exit reason": show.exit_reason, "gross": show.ret_gross, "net": show.ret_net,
                         "why": [why(r) for r in t.itertuples()], "solscan": show.pool_address.map(solscan)})
    ev = blotter(view, signed=["gross", "net"],
                 fmt={"gross": "{:+,.1%}", "net": "{:+,.1%}", "entry 2025 UTC": ts, "exit 2025 UTC": ts},
                 column_config={"solscan": st.column_config.LinkColumn("SOLSCAN", display_text="open")},
                 hide_index=True, on_select="rerun", selection_mode="single-row", height=380)
    sel = ev.selection.rows if ev and hasattr(ev, "selection") else []
    pinned = show[show.pool_address == ex.get("pool_address")] if ex else show.iloc[:0]
    r = show.iloc[sel[0]] if sel else (pinned.iloc[0] if len(pinned) else (show.iloc[0] if len(show) else None))
    if r is not None:
        tr = t.loc[r.name]
        is_ex = bool(ex) and tr.pool_address == ex.get("pool_address")
        st.subheader("Exhibit: an impossible trade" if is_ex else f"Fill math · {tr.pool_address[:6]}…{tr.pool_address[-4:]}")
        if is_ex:
            st.caption(f"Pinned: the exhibit trade (${ex['size_usd']:,.0f} buy, 1 h late). The pool was sold down on "
                       "21 Jun 2025; 15 hours later $2.60 of trading printed a price about ten million times the last "
                       "real close, and the backtest sold at that print.")
        st.code(tr.pool_address, language=None)
        st.markdown(f"[Pool on Solscan]({solscan(tr.pool_address)}) · {tr.stratum} · "
                    f"{'alive today' if tr.alive else 'dead today'}")
        fee = tr.fee_pct if pd.notna(tr.fee_pct) else 0.25
        st.markdown(f"""
- Pool age at entry **{tr.age_entry_h:.1f} h** → k bucket **{age_bucket(tr.age_entry_h)}**; trailing-24h volume
  **${tr.v24_entry_usd:,.0f}** → modelled quote depth Q = k·V24/2 = **${tr.q_entry_usd:,.0f}**
- Buy **${size:,.0f}**: pool fee {fee:.2f}% + $0.05 network; price impact = q/Q = **{pct(size / tr.q_entry_usd if tr.q_entry_usd else float('nan'), 2)}**
- Exit ({tr.exit_reason}) at age **{tr.age_exit_h:.1f} h**: V24 **${tr.v24_exit_usd:,.0f}**, Q **${tr.q_exit_usd:,.0f}**; sale proceeds s·Q/(Q+s)
- Fees paid **${tr.fee_usd:,.2f}** · slippage **${tr.slippage_usd:,.2f}**
- Return gross **{pct(tr.ret_gross)}** → net **{pct(tr.ret_net)}**{' · pool stopped trading before exit' if tr.stopped_trading_before_exit else ''}
""")
        st.session_state.setdefault("live_calls", 0)
        if not config.has_key():
            st.caption(STATIC_ONLY)
        elif st.session_state.live_calls >= MAX_LIVE_CALLS:
            st.caption("Live lookup limit for this session reached. Pre-registered results only.")
        elif live_budget().remaining() <= 0:
            st.caption(LIVE_PAUSED)
        elif st.button("Load hourly candles for this trade (live)"):
            st.session_state.live_calls += 1
            try:
                from graveyard.fetch import Fetcher

                @st.cache_data(ttl=3600, show_spinner="Fetching candles…")
                def candles(addr: str, start: str, end: str) -> pd.DataFrame:
                    f = Fetcher(client=live_client())
                    try:
                        return f.ohlcv_window(addr, pd.Timestamp(start), pd.Timestamp(end), "hour", 1)
                    finally:
                        live_budget().spend(f.client.calls_made)

                start = (pd.Timestamp(tr.entry_ts) - pd.Timedelta(6, unit="h")).floor("h")
                end = pd.Timestamp(tr.exit_ts) + pd.Timedelta(6, unit="h")
                c = candles(tr.pool_address, start.isoformat(), end.isoformat())
                if c.empty:
                    st.caption("No candles returned.")
                else:
                    c = c.assign(time=pd.to_datetime(c.ts, unit="s", utc=True)).set_index("time")
                    st.line_chart(c["close"], height=240)
            except Exception:
                st.warning("Live data unavailable right now. Pre-registered results only.")

attribution()
risk_note()
