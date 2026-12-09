import pandas as pd
import streamlit as st

from app.common import RULE_LABELS, attribution, load_results, pct, require, risk_note
from graveyard.cache import Cache
from graveyard.costs import CostModel, round_trip_cost_frac
from graveyard.engine import RULES, run_rule, with_params
from graveyard.stats import metrics
from graveyard.universe import DATA_DAYS_AFTER_LAUNCH

st.title("🛠️ Strategy builder")
st.markdown("Change a rule's parameters and costs and see how the survivors-only and full-cohort answers move. "
            "**Exploratory:** the pre-registered results are on the Results page; tweaking here is how "
            "overfitting happens, so read the gap, not the headline return.")

data = load_results()


@st.cache_data(show_spinner="Loading cached price history…")
def load_all_ohlcv(addrs: tuple, starts: tuple) -> dict:
    cache, out = Cache(), {}
    for a, t0 in zip(addrs, starts):
        t0 = pd.Timestamp(t0)
        s, e = t0.floor("h"), t0 + pd.Timedelta(days=DATA_DAYS_AFTER_LAUNCH)
        df = cache.read("ohlcv", f"{a}_hour1_{int(s.timestamp())}_{int(e.timestamp())}")
        if df is not None:
            out[a] = df
    return out


if require(data, "universe", "calibration"):
    uni = data["universe"]
    k = data["calibration"]["k_reserve_per_24h_volume"]
    ohlcv = load_all_ohlcv(tuple(uni.pool_address), tuple(uni.pool_created_at.astype(str)))
    if not ohlcv:
        st.warning("Price history cache not available in this deployment; the builder needs data/cache. "
                   "The pre-registered results are still on the Results page.")
        st.stop()

    with st.sidebar:
        rid = st.selectbox("Rule", list(RULES), format_func=RULE_LABELS.get)
        base = RULES[rid]
        st.caption(base.description)
        ch: dict = {}
        if rid == "R1":
            ch["min_launch_gain"] = st.slider("Min launch gain before entry", 0.0, 2.0, base.params["min_launch_gain"], 0.05)
        if rid == "R2":
            ch["min_v24_usd"] = st.select_slider("Trailing-24h volume trigger ($)",
                                                 [10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000],
                                                 int(base.params["min_v24_usd"]))
        if rid == "R3":
            ch["max_frac_of_peak"] = st.slider("Buy at ≤ this fraction of peak", 0.1, 0.9, base.params["max_frac_of_peak"], 0.05)
        if rid != "R4":
            ch["tp"] = st.slider("Take profit", 0.1, 5.0, float(base.tp), 0.1)
            ch["sl"] = -st.slider("Stop loss (drop)", 0.05, 0.95, float(-base.sl), 0.05)
            ch["hold_hours"] = st.slider("Time exit (hours after entry)", 6, 24 * 30, int(base.hold_hours), 6)
        size = st.select_slider("Trade size ($)", [50, 100, 250, 500, 1000, 2500, 5000, 10000], 500)
        slip = st.select_slider("Slippage multiplier", [0.5, 1.0, 2.0, 4.0], 1.0)
        dead = st.radio("If the pool dies while held", ["last_price", "total_loss"],
                        format_func={"last_price": "Exit at last price − slippage", "total_loss": "−100%"}.get)

    rule = with_params(base, **ch)
    cm = CostModel(k=k, slippage_mult=slip)
    tr = run_rule(uni[uni.pool_address.isin(ohlcv)], lambda p: ohlcv[p["pool_address"]], rule, cm, size, dead)
    st.caption(f"Costs: pool fee per side + $0.05/swap; slippage = constant-product impact on k×24h-volume "
               f"(k = {k:.3g}) × {slip}. Example round trip at $50k 24h volume, 0.25% fee: "
               f"{pct(round_trip_cost_frac(size, 50_000, 0.25, cm))}.")
    if tr.empty:
        st.info("This rule never entered with these parameters.")
    else:
        m_all, m_s = metrics(tr), metrics(tr[tr.alive])
        cols = st.columns(4)
        for col, (key, lab) in zip(cols, [("mean_ret", "Mean net return"), ("hit_rate", "Hit rate"),
                                         ("worst_ret", "Worst trade"), ("n", "Trades")]):
            fmt = (lambda v: f"{v:,}") if key == "n" else pct
            col.metric(f"{lab} · survivors", fmt(m_s[key]))
            col.metric(f"{lab} · all pools", fmt(m_all[key]),
                       None if key == "n" else f"{(m_all[key] - m_s[key]) * 100:+.1f} pts vs survivors")
        st.caption("Point estimates only; CIs for the pre-registered configs are on the Results page.")
        st.dataframe(tr.groupby(["alive", "exit_reason"]).size().rename("trades").reset_index(), hide_index=True)

attribution()
risk_note()
