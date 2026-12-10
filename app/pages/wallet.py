import pandas as pd
import streamlit as st

from app.common import (LIVE_PAUSED, STATIC_ONLY, attribution, blotter, kpi_tiles, live_budget, live_client,
                        load_results, pct, risk_note, solscan)
from graveyard import config
from graveyard.client import APIError
from graveyard.costs import CostModel
from graveyard.fetch import Fetcher
from graveyard.report import cost_model
from graveyard.wallet import WALLET_DEAD_AFTER_DAYS, analyze_wallet, is_solana_address

st.title("Check a wallet")
st.markdown("Paste a Solana wallet address to see which of its recent swaps were in pools that have since gone "
            "quiet. Read-only: nothing is connected or signed, and nothing is saved by this app.")

# Demo: an address publicly labelled on Solscan as "Wintermute Automated Liquidity Bot" (a market-making bot), so
# the demo never points at a private person. Checked 10 Dec 2026. Results are live.
DEMO_WALLET = "MfDuWeqSHEqTFVYZ7LoexgAK9dxk7cy4DFJWjWMGVWa"
MAX_WALLET_LOOKUPS = 3  # new lookups per browser session; a lookup is up to 54 calls
# (3 trade pages + 1 pool batch + 25 last-trade calls + 25 candle calls, MAX_POOLS = 25)


def _use_demo() -> None:
    st.session_state["wallet_addr"] = DEMO_WALLET


c1, c2, c3 = st.columns([3, 1, 0.8], vertical_alignment="bottom")
addr = c1.text_input("Solana wallet address", placeholder="e.g. 7xKX…", key="wallet_addr")
days = c2.select_slider("Look-back window (days)", [7, 14, 30], 30)
c3.button("Try a demo wallet", on_click=_use_demo, width="stretch")
if addr == DEMO_WALLET:
    st.caption("Demo wallet: labelled on Solscan as \"Wintermute Automated Liquidity Bot\", a market-making bot. It "
               "swaps many times a minute in large, established pools, so the result covers only its latest minutes "
               "and its pools are usually all active. Results are live.")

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
        done = st.session_state.setdefault("wallet_results", {})  # reruns and slider moves reuse a finished lookup
        key = (addr.strip(), days)
        if key not in done:
            if len(done) >= MAX_WALLET_LOOKUPS:
                st.info(f"Wallet lookup limit for this session reached ({MAX_WALLET_LOOKUPS} wallets). Wallets "
                        "already checked in this session still show.")
                st.stop()
            if live_budget().remaining() <= 0:
                st.info(LIVE_PAUSED)
                st.stop()
            f = Fetcher(client=live_client())
            try:
                with st.spinner("Fetching swaps and pool status…"):
                    done[key] = analyze_wallet(f, addr, cm, days=days)
            except APIError as e:
                st.error(f"CoinGecko API error {e.status}. Try again in a minute.")
                st.stop()
            except Exception:  # odd data for this wallet must never show a traceback
                st.error("This wallet's data could not be read. Try again in a minute, or try another wallet.")
                st.stop()
            finally:
                live_budget().spend(f.client.calls_made)
        res = done[key]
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
            stopped = (load_results().get("headline") or {}).get("share_stopped_before_exit")
            if stopped is not None:
                st.markdown(f"In the 2025 cohort, {stopped:.1%} of 30-day positions were in a pool that stopped "
                            "trading before day 30.")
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
