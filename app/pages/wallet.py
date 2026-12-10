import pandas as pd
import streamlit as st

from app.common import blotter, STATIC_ONLY, attribution, kpi_tiles, load_results, pct, risk_note, solscan
from graveyard import config
from graveyard.client import APIError
from graveyard.costs import CostModel
from graveyard.fetch import Fetcher
from graveyard.report import cost_model
from graveyard.wallet import WALLET_DEAD_AFTER_DAYS, analyze_wallet, is_solana_address

st.title("Check a wallet")
st.markdown("Paste a Solana wallet address to see which of its recent swaps were in pools that have since gone "
            "quiet. Read-only: nothing is connected, signed or stored.")

# Demo: a public Solana wallet that trades new launches. Picked 10 Dec 2026 because its swaps stay under the
# fetch limit, so the result covers the full 30-day window (not a few minutes of a bot). Results are live.
DEMO_WALLET = "H3858uyhd33iB5BqgN5CWHNZWyzG7xjqdJGNW5voT1dG"


def _use_demo() -> None:
    st.session_state["wallet_addr"] = DEMO_WALLET


c1, c2, c3 = st.columns([3, 1, 0.8], vertical_alignment="bottom")
addr = c1.text_input("Solana wallet address", placeholder="e.g. 7xKX…", key="wallet_addr")
days = c2.select_slider("Look-back window (days)", [7, 14, 30], 30)
c3.button("Try a demo wallet", on_click=_use_demo, width="stretch")
if addr == DEMO_WALLET:
    st.caption("Demo wallet: a public address that trades new Solana launches; covers the full 30-day window. "
               "Results are live.")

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
            span = (t.block_timestamp.max() - t.block_timestamp.min()) if "block_timestamp" in t else None
            sub = (f"last {days} days" if len(t) < 900 or span is None else  # analyze_wallet: 3 pages x 300
                   ("most recent only (fetch limit; covers " + (f"{span.total_seconds() / 3600:,.0f} h)"
                    if span.total_seconds() >= 3600 else f"{span.total_seconds() / 60:,.0f} min)")))
            kpi_tiles([("Swaps", sub, f"{len(t):,}", ""),
                       ("Pools analysed", "by wallet volume", f"{len(p):,}", ""),
                       ("Pools now inactive", f"no swap in {WALLET_DEAD_AFTER_DAYS} days or reserve < $1k",
                        f"{len(dead_pools):,}", "red" if len(dead_pools) else ""),
                       ("Volume into now-inactive pools", "USD, this window",
                        f"${in_dead['volume_usd'].sum():,.0f}", "")])
            st.caption(f"Inactive = no swap in the last {WALLET_DEAD_AFTER_DAYS} days or reserve < $1k now "
                       "(CoinGecko treats tokens with no valid swaps in 7 days as inactive).")
            med_obs, med_mod = t["obs_slippage"].median(), t["model_slippage"].median()
            st.caption(f"Estimated slippage per swap (median): observed vs hourly mid {pct(med_obs, 2)} · "
                       f"modelled from pool volume {pct(med_mod, 2)}. Both are estimates, not exact fills.")
            st.markdown(f"[Wallet on Solscan]({solscan(addr)})")
            st.subheader("Pools this wallet traded")
            ps = p.sort_values(["alive_now", "wallet_volume_usd"], ascending=[True, False])
            day = lambda x: "—" if pd.isna(x) else pd.Timestamp(x).strftime("%Y-%m-%d")  # noqa: E731
            blotter(pd.DataFrame({
                "pool": [f"{a[:4]}…{a[-4:]}" for a in ps.pool_address], "name": ps["name"], "dex": ps["dex"],
                "created": ps.pool_created_at.map(day), "last trade": ps.last_trade_day.map(day),
                "reserve now": ps.reserve_usd_now.map(lambda v: "—" if pd.isna(v) else f"${v:,.0f}"),
                "status": ps.alive_now.map({True: "active", False: "inactive"}),
                "wallet volume": ps.wallet_volume_usd.map(lambda v: f"${v:,.0f}"),
                "solscan": ps.pool_address.map(solscan)}),
                column_config={"solscan": st.column_config.LinkColumn("SOLSCAN", display_text="open")},
                hide_index=True)
            with st.expander("All swaps"):
                blotter(t, hide_index=True, width="stretch")
            if len(t) and res.get("analysed_pools", 0) < t.pool_address.nunique():
                st.caption(f"Only the {res['analysed_pools']} pools with the most volume were analysed.")

attribution()
risk_note()
