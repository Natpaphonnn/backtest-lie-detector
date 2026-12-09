import streamlit as st

from app.common import STATIC_ONLY, attribution, load_results, pct, risk_note, solscan
from graveyard import config
from graveyard.client import APIError
from graveyard.costs import CostModel
from graveyard.fetch import Fetcher
from graveyard.report import cost_model
from graveyard.wallet import WALLET_DEAD_AFTER_DAYS, analyze_wallet, is_solana_address

st.title("👛 Check a wallet")
st.markdown("Paste a Solana wallet address. We pull its recent swaps from CoinGecko's on-chain wallet-trades "
            "endpoint, check whether each pool it traded has since gone inactive, and estimate the slippage paid. "
            "Read-only: no wallet connection, nothing is signed or stored.")

addr = st.text_input("Solana wallet address", placeholder="e.g. 7xKX…")
days = st.select_slider("Look-back window (days)", [7, 14, 30], 30)

if not config.has_key():
    st.warning(STATIC_ONLY + " Wallet lookups need the key (wallet trades are an Analyst-plan endpoint).")
elif addr:
    if not is_solana_address(addr):
        st.error("That doesn't look like a Solana address (base58, 32–44 characters).")
    else:
        cal = load_results().get("calibration_age")
        try:
            cm = cost_model(cal, "q50") if cal else CostModel(k=1.0)
        except ValueError:
            cm = CostModel(k=1.0)
        try:
            with st.spinner("Fetching swaps and pool status…"):
                res = analyze_wallet(Fetcher(), addr, cm, days=days)
        except APIError as e:
            st.error(f"CoinGecko API error {e.status}. Try again in a minute.")
            st.stop()
        t, p = res["trades"], res["pools"]
        if t.empty:
            st.info(f"No swaps found in the last {days} days.")
        else:
            dead_pools = p[~p.alive_now]
            in_dead = t[t.alive_now == False]  # noqa: E712
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Swaps", f"{len(t):,}")
            c2.metric("Pools analysed", f"{len(p):,}")
            c3.metric("Pools now inactive", f"{len(dead_pools):,}")
            c4.metric("Volume into now-inactive pools", f"${in_dead['volume_usd'].sum():,.0f}")
            st.caption(f"Inactive = no swap in the last {WALLET_DEAD_AFTER_DAYS} days or reserve < $1k now "
                       "(CoinGecko treats tokens with no valid swaps in 7 days as inactive).")
            med_obs, med_mod = t["obs_slippage"].median(), t["model_slippage"].median()
            st.markdown(f"**Estimated slippage per swap (median):** observed vs hourly mid {pct(med_obs, 2)} · "
                        f"modelled from pool volume {pct(med_mod, 2)}. Both are estimates, not exact fills.")
            st.markdown(f"[Wallet on Solscan]({solscan(addr)})")
            st.subheader("Pools this wallet traded")
            st.dataframe(p.sort_values(["alive_now", "wallet_volume_usd"], ascending=[True, False])
                         .assign(solscan=lambda d: d["pool_address"].map(solscan)),
                         column_config={"solscan": st.column_config.LinkColumn("Solscan", display_text="open")},
                         hide_index=True, width="stretch")
            with st.expander("All swaps"):
                st.dataframe(t, hide_index=True, width="stretch")
            if len(t) and res.get("analysed_pools", 0) < t.pool_address.nunique():
                st.caption(f"Only the {res['analysed_pools']} pools with the most volume were analysed.")

attribution()
risk_note()
