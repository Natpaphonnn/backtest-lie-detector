import altair as alt
import pandas as pd
import streamlit as st

from app.common import blotter, GREY, INK, attribution, kpi_tiles, load_results, pct_plain, provenance, require, risk_note

st.title("The graveyard")
st.markdown("Every Solana pool in the launch cohort, alive or dead. Pools were found in random minutes of trading "
            "in April–June 2025, before anyone could know which would survive.")

data = load_results()
if require(data, "universe_public"):
    uni = data["universe_public"]
    h = data.get("headline") or {}
    n = len(uni)
    mf = h.get("megafilter_finding") or {}
    tiles = [("Pools in cohort", "launched Apr–Jun 2025", f"{n:,}", ""),
             ("Dead at snapshot", f"{n - int(uni['alive'].sum()):,} pools", pct_plain(1 - uni["alive"].mean()), ""),
             ("Dead 90 days after launch", "status at launch + 90 days", pct_plain(1 - uni["alive_t90"].mean()), "")]
    if mf:
        tiles.append(("Dead pools a megafilter pull returns", f"{mf['dead']['k']:,} of {mf['dead']['n']:,} dead pools",
                      pct_plain(mf["dead"]["share"]), "red"))
    kpi_tiles(tiles)
    st.caption(h.get("d1_tooltip") or "Alive = ≥ $1k traded in the 30 days before the snapshot and ≥ $1k reserve.")
    if (h.get("megafilter_finding") or {}).get("text"):
        mf = h["megafilter_finding"]
        st.markdown(f"{mf['text']}")
        with st.expander("Why this matters"):
            st.markdown(f"95% CI for the dead-pool share: {pct_plain(mf['dead']['ci_low'])}–"
                        f"{pct_plain(mf['dead']['ci_high'])}, resampling sampling windows. Megafilter is a discovery "
                        "tool for live pools; CoinGecko's trades and OHLCV endpoints still hold the dead pools' "
                        "history, which is what makes this analysis possible.")
            if h.get("naive_universe_share") is not None:
                st.markdown(f"Counting every pool, dead and alive, the same pull returns "
                            f"{mf['dead']['k'] + mf['alive']['k']:,} of {mf['dead']['n'] + mf['alive']['n']:,} "
                            f"({pct_plain(h['naive_universe_share'])}); alive pools alone "
                            f"{pct_plain(h.get('naive_share_alive'))}.")
    st.caption(f"Missing pools (no price history; a lower bound): {h.get('missing_pools_lower_bound', 0)} · "
               f"discovered pools CoinGecko could not resolve: {h.get('unresolved_discovered_pools', 0)}.")

    by = (uni.groupby("stratum").agg(pools=("pool_address", "size"), alive=("alive", "sum"))
          .assign(dead_share=lambda d: 1 - d.alive / d.pools).reset_index())
    st.subheader("Death rate by DEX group")
    by = by.sort_values("pools", ascending=False)
    blotter(pd.DataFrame({"DEX group": by.stratum, "pools": by.pools.map("{:,}".format),
                          "dead": (by.pools - by.alive).map("{:,}".format), "alive": by.alive.map("{:,}".format),
                          "dead share": by.dead_share.map(pct_plain)}), hide_index=True, width=640)

    dead = uni[~uni["alive"]].dropna(subset=["days_to_last_trade"])
    if len(dead):
        st.subheader("How long dead pools lasted")
        n_before = int((dead.days_to_last_trade < 0).sum())
        top = int(dead.days_to_last_trade.max())
        hist = alt.Chart(dead).mark_bar(color=GREY).encode(
            x=alt.X("days_to_last_trade:Q", bin=alt.Bin(maxbins=40), title="Days from launch to last trade",
                    axis=alt.Axis(values=list(range(0, top + 40, 40)))),
            y=alt.Y("count():Q", title="Pools"), tooltip=[alt.Tooltip("count():Q", title="Pools")])
        note = alt.Chart(pd.DataFrame({"x": [0.0], "y": [n_before],
                                       "t": [f"← {n_before:,} pools: last trade on launch day"]})
                         ).mark_text(align="left", dx=10, dy=6, color=INK, fontSize=12).encode(
            x="x:Q", y="y:Q", text="t:N")
        st.altair_chart(alt.layer(hist, note), width="stretch")
        st.caption(f"The bar left of 0 holds the {n_before:,} dead pools whose last trade was on their launch day. "
                   "The last-trade date is a whole UTC day (00:00), so it can fall up to a day before the launch "
                   "time; bins are 20 days wide.")

    if data.get("cohort") is not None:
        st.download_button("Download the cohort (cohort.csv: addresses and status, no prices)",
                           data["cohort"].to_csv(index=False), "cohort.csv", "text/csv")
    samp = data.get("sampling_summary") or {}
    log = pd.DataFrame(samp.get("sampling_log", [])) if samp.get("sampling_log") else data.get("sampling_log_summary")
    if log is not None and len(log):
        with st.expander("Sampling log (why candidates were kept or dropped)"):
            blotter(log, hide_index=True, width="stretch")
    provenance(data)

attribution()
risk_note()
