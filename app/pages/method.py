import streamlit as st

from app.common import attribution, load_results, risk_note
from graveyard import config

st.title("📐 Method & assumptions")
data = load_results()
cal, probe = data.get("calibration"), data.get("probe_megafilter")

st.markdown("""
**Why this exists.** If you only backtest on pools that still exist, the pools that rugged or faded never enter
your sample, and every strategy looks better than it really was. This app fixes the sample *before* looking:
a launch cohort of Solana AMM pools, with alive and dead pools treated the same.

**Pre-registration.** Universe, sample size, rules, parameters, cost model and metrics were written down,
committed and git-tagged (`prereg-v1`) before the first backtest. Changes are logged with reasons in the
deviations section. All four rules are reported, including any that show no gap.

**Universe.** Pools created 2025-04-01 → 2025-06-30 UTC on PumpSwap, Raydium (+CLMM), Meteora (+DAMM v2,
DLMM Pro) and Orca, quoted in SOL/USDC/USDT. Bonding curves are excluded. 200 random one-hour launch windows
per DEX group are enumerated through CoinGecko's pool megafilter and shuffled with a fixed seed. Candidates
are taken in that order until there are 250 eligible pools per group. Eligible means ≥ $1k traded before the
first decision time, so nothing from the future decides who gets in.

**Alive vs dead** (at snapshot): alive means the pool traded in the last 30 days *and* still has ≥ $1k
reserve. Everything else is the graveyard.

**Execution.** Hourly candles. Signals on closes, fills at the next candle's open. TP/SL are checked on
closes, so real stop losses can fill worse. One trade per pool per rule.

**Costs, shown next to every result.**
- Pool fee per side (the pool's own fee, 0.25% if unknown) plus $0.05 per swap.
- Slippage: constant-product price impact. A buy of $q pays mid × (1 + q/Q); a sale returns s·Q/(Q+s).
  Q is half the estimated pool reserve.
- Historical reserves are not available for 2025 pools, so reserve is estimated as **k × trailing-24h
  volume**. k is the median reserve/volume ratio of brand-new pools at snapshot time. As volume dries up,
  liquidity shrinks and exits get expensive, which is how dying pools behave.

**Dead while held.** If a pool stops trading while a position is open, we exit at the last traded price minus
fee and slippage computed at that moment. That is optimistic for rugs, so a secondary config books −100%.

**Inference.** Survivor-bias gap = metric(survivors) − metric(all pools). 95% CIs come from 2,000 bootstrap
resamples of pools, stratified by DEX group and paired across both universes.
""")
if cal:
    st.markdown(f"**Calibration used:** k = {cal['k_reserve_per_24h_volume']:.3g} from {cal['n_pools']} young pools "
                f"({cal.get('at', '')[:10]}).")
if probe:
    st.markdown(f"**Discovery-source check (prereg §2.3):** {probe.get('decision')}.")

st.markdown("""
**Limitations.** Reserve is a proxy, not observed liquidity. CLMM/DLMM pools are approximated as
constant-product. Hourly bars hide intrabar moves. MEV and sandwich costs are not modelled. Coverage is
whatever CoinGecko/GeckoTerminal indexes. k is calibrated on today's new pools, not 2025's. Results describe
this cohort and these rules only.

**CoinGecko endpoints used:** `/onchain/pools/megafilter`, `/onchain/networks/solana/pools/multi/{addresses}`,
`/onchain/networks/solana/pools/{address}/ohlcv/{hour|day}`, `/onchain/networks/solana/new_pools`,
`/onchain/networks/solana/wallets/{address}/trades`.
""")
prereg = config.ROOT / "notes" / "prereg.md"
if prereg.exists():
    with st.expander("Full pre-registration (notes/prereg.md)"):
        st.markdown(prereg.read_text())

attribution()
risk_note()
