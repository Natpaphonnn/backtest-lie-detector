import pandas as pd
import streamlit as st

from app.common import attribution, load_results, provenance, risk_note
from graveyard import config

st.title("Method & pre-registration")
data = load_results()
cal, h = data.get("calibration_age"), data.get("headline") or {}

st.markdown("""
**The question.** A typical memecoin backtest uses pools that are alive today, ignores fees and slippage, and
assumes you trade the instant a signal fires. How much of its return survives fixing those three things?

**Pre-registration.** Universe, rules, parameters, cost model, metrics and the waterfall order were written down,
committed and git-tagged (`prereg-v1`, `prereg-v2`, `prereg-v2.1`) before the first backtest. Every change is
logged with its reason in the deviations section. All four rules are reported, whatever they show.

**Universe (prereg §9 D2).** CoinGecko's pool megafilter returns most live young pools but very few dead ones,
so it cannot be used to find a graveyard. Instead, 200 random minutes in Apr–Jun 2025 are drawn with a fixed seed;
every SOL trade in each minute is pulled, and every pool under 24 h old seen there joins the cohort (PumpSwap,
Raydium, Meteora, Orca). Eligible = ≥ $1k traded before the first decision time. Bootstrap unit = (DEX group,
minute window). Note: pools are found through trades, so busier pools are more likely to be found.

**Alive vs dead (§9 D1).** Alive = ≥ $1k traded in the 30 days before the frozen snapshot and ≥ $1k reserve.
Secondary: alive 90 days after launch.

**Rules.** R1 launch momentum, R2 volume breakout, R3 dip buy, R4 hold 30 days (the headline). One trade per pool
per rule; hourly candles; signals on closes, fills at the next candle that has trades.

**Corrections (the waterfall).** Naive (survivors, no costs, on time) → + dead pools → + fees & slippage → + 1 h
late = honest. Because the order matters, each bar's whisker shows its range over all 6 orders and the table gives
Shapley shares (the average over orders). Dropping the top-5 or top 1% of trades is a **fragility check**,
shown separately: it is not a correction.

**Costs.** Pool fee per side plus $0.05 per swap. Slippage: constant-product impact with quote depth
Q = k·V24/2, where k (reserve per $ of 24 h volume) depends on pool age (0–2 d, 2–7 d, 7–30 d, 30 d+), calibrated
on today's pools of each age. Trades larger than Q at entry are excluded as not executable. Sensitivities:
k at q25/q75, flat 0.25% fee, dead pools booked at −100%, returns relative to SOL.

**Inference.** 95% CIs from 2,000 paired, stratified cluster-bootstrap resamples. Anything with n < 30 is "not
estimable"; mean differences with n < 100 are "indicative".
""")
if cal and cal.get("buckets"):
    st.markdown("**k by pool age (calibration)**")
    st.dataframe(pd.DataFrame(cal["buckets"]).T[["n", "q25", "q50", "q75"]], width="stretch")
for s in (h.get("statements") or {}).values():
    st.markdown(f"- {s}")

st.markdown("""
**Limitations.** Reserve is a proxy, not observed liquidity, and understates rug losses. CLMM/DLMM pools are
treated as constant-product. Hourly bars hide intrabar moves; MEV is not modelled. Coverage is whatever
CoinGecko indexes. Results describe one launch quarter and these rules only.

**CoinGecko endpoints used:** `/onchain/networks/solana/tokens/{wSOL}/trades/range`, `/onchain/pools/megafilter`,
`/onchain/networks/solana/pools/multi/{addresses}`, `/onchain/networks/solana/pools/{address}/ohlcv/{hour|day}`,
`/onchain/networks/solana/tokens/{wSOL}/pools`, `/onchain/networks/solana/wallets/{address}/trades`.
""")
prereg = config.ROOT / "notes" / "prereg.md"
if prereg.exists():
    with st.expander("Full pre-registration (notes/prereg.md)"):
        st.markdown(prereg.read_text())
provenance(data)

attribution()
risk_note()
