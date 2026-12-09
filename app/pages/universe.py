import altair as alt
import pandas as pd
import streamlit as st

from app.common import attribution, load_results, pct, require, risk_note

st.title("🪦 Graveyard Backtester")
st.markdown("**Backtests that only use pools alive today look better than they should.** "
            "This app tests simple rules on a fixed launch cohort of Solana DEX pools, *including the ones "
            "that died*, and measures how much survivorship bias inflates the result.")

data = load_results()
if require(data, "universe"):
    uni = data["universe"]
    n, alive = len(uni), int(uni["alive"].sum())
    snap = pd.Timestamp(uni["snapshot_at"].iloc[0])
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Pools in cohort", f"{n:,}")
    c2.metric("Alive at snapshot", f"{alive:,}")
    c3.metric("Dead (the graveyard)", f"{n - alive:,}", pct((n - alive) / n))
    c4.metric("Snapshot", snap.strftime("%Y-%m-%d"))
    st.caption("Cohort: AMM pools created 2025-04-01 → 2025-06-30 (UTC) on PumpSwap, Raydium, Meteora, Orca; "
               "≥ $1k volume before the first decision time. Alive = traded in the 30 days before snapshot "
               "and reserve ≥ $1k. Definitions were pre-registered before any backtest.")

    by = (uni.groupby("stratum").agg(pools=("pool_address", "size"), alive=("alive", "sum"))
          .assign(dead_share=lambda d: 1 - d.alive / d.pools).reset_index())
    st.subheader("Death rate by DEX group")
    st.altair_chart(alt.Chart(by).mark_bar().encode(
        x=alt.X("dead_share:Q", title="Share of pools dead at snapshot", axis=alt.Axis(format="%"),
                scale=alt.Scale(domain=[0, 1])),
        y=alt.Y("stratum:N", title=None, sort="-x"),
        tooltip=["stratum", "pools", "alive", alt.Tooltip("dead_share:Q", format=".1%")]),
        width="stretch")

    dead = uni[~uni["alive"]].copy()
    if not dead.empty and "last_trade_day" in dead:
        dead["days_to_last_trade"] = (pd.to_datetime(dead["last_trade_day"], utc=True)
                                      - pd.to_datetime(dead["pool_created_at"], utc=True)).dt.total_seconds() / 86400
        st.subheader("How long dead pools lasted")
        st.altair_chart(alt.Chart(dead.dropna(subset=["days_to_last_trade"])).mark_bar().encode(
            x=alt.X("days_to_last_trade:Q", bin=alt.Bin(maxbins=40), title="Days from launch to last trading day"),
            y=alt.Y("count():Q", title="Pools"), color=alt.Color("stratum:N", title="DEX group")),
            width="stretch")

    log = data.get("universe_log")
    if log is not None:
        with st.expander("Sampling log (every candidate and why it was kept or dropped)"):
            st.dataframe(log.groupby(["stratum", "status"]).size().rename("pools").reset_index(),
                         hide_index=True, width="stretch")

attribution()
risk_note()
