import altair as alt
import pandas as pd
import streamlit as st

from app.common import GREY, attribution, load_results, pct_plain, provenance, require, risk_note

st.title("The graveyard")
st.markdown("Every Solana pool in the launch cohort, alive or dead. Pools were found in random minutes of trading "
            "in April–June 2025, before anyone could know which would survive.")

data = load_results()
if require(data, "universe_public"):
    uni = data["universe_public"]
    h = data.get("headline") or {}
    n = len(uni)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Pools in cohort", f"{n:,}")
    c2.metric("Dead at snapshot", pct_plain(1 - uni["alive"].mean()))
    c3.metric("Dead 90 days after launch", pct_plain(1 - uni["alive_t90"].mean()))
    if h.get("naive_universe_share") is not None:
        c4.metric("Returned by a megafilter pull today", pct_plain(h["naive_universe_share"]),
                  help=f"alive pools: {pct_plain(h.get('naive_share_alive'))}, "
                       f"dead pools: {pct_plain(h.get('naive_share_dead'))}")
    st.caption(h.get("d1_tooltip") or "Alive = ≥ $1k traded in the 30 days before the snapshot and ≥ $1k reserve.")
    if (h.get("megafilter_finding") or {}).get("text"):
        mf = h["megafilter_finding"]
        st.markdown(f"{mf['text']}")
        with st.expander("Why this matters"):
            st.markdown(f"95% CI for the dead-pool share: {pct_plain(mf['dead']['ci_low'])}–"
                        f"{pct_plain(mf['dead']['ci_high'])}, resampling sampling windows. Megafilter is a discovery "
                        "tool for live pools; CoinGecko's trades and OHLCV endpoints still hold the dead pools' "
                        "history, which is what makes this analysis possible.")
    st.caption(f"Missing pools (no price history; a lower bound): {h.get('missing_pools_lower_bound', 0)} · "
               f"discovered pools CoinGecko could not resolve: {h.get('unresolved_discovered_pools', 0)}.")

    by = (uni.groupby("stratum").agg(pools=("pool_address", "size"), alive=("alive", "sum"))
          .assign(dead_share=lambda d: 1 - d.alive / d.pools).reset_index())
    st.subheader("Death rate by DEX group")
    st.altair_chart(alt.Chart(by).mark_bar(color=GREY, cornerRadiusEnd=3).encode(
        x=alt.X("dead_share:Q", title="Share dead at snapshot", axis=alt.Axis(format="%"),
                scale=alt.Scale(domain=[0, 1])),
        y=alt.Y("stratum:N", title=None, sort="-x"),
        tooltip=["stratum", "pools", "alive", alt.Tooltip("dead_share:Q", format=".1%")]), width="stretch")

    dead = uni[~uni["alive"]].dropna(subset=["days_to_last_trade"])
    if len(dead):
        st.subheader("How long dead pools lasted")
        st.altair_chart(alt.Chart(dead).mark_bar(color=GREY).encode(
            x=alt.X("days_to_last_trade:Q", bin=alt.Bin(maxbins=40, extent=[0, float(dead.days_to_last_trade.max())]), title="Days from launch to last trade"),
            y=alt.Y("count():Q", title="Pools"), tooltip=[alt.Tooltip("count():Q", title="Pools")]),
            width="stretch")

    if data.get("cohort") is not None:
        st.download_button("Download the cohort (cohort.csv: addresses and status, no prices)",
                           data["cohort"].to_csv(index=False), "cohort.csv", "text/csv")
    samp = data.get("sampling_summary") or {}
    log = pd.DataFrame(samp.get("sampling_log", [])) if samp.get("sampling_log") else data.get("sampling_log_summary")
    if log is not None and len(log):
        with st.expander("Sampling log (why candidates were kept or dropped)"):
            st.dataframe(log, hide_index=True, width="stretch")
    provenance(data)

attribution()
risk_note()
