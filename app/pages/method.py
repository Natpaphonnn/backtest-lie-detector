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
committed and git-tagged (`prereg-v1` … `prereg-v2.3`) before the first backtest. Every change is
logged with its reason in the deviations section. All four rules are reported, whatever they show.

**Universe (prereg §9 D2, §12.1–12.2).** CoinGecko's pool megafilter returns most live young pools but very few
dead ones, so it cannot be used to find a graveyard. Instead, random minutes in Apr–Jun 2025 are drawn with a fixed
seed; every SOL trade in each minute is pulled, and a pool joins the cohort only if that minute is **before its
first decision time** (2–3 h after launch), so nothing after entry decides who is sampled (PumpSwap, Raydium,
Meteora, Orca). Eligible = ≥ $1k traded before the decision time. Minutes are drawn in stages of 200 until 100
eligible survivors have an executable $500 entry, or 1,400 minutes, or 120k API calls; no return is looked at
between stages. Bootstrap unit = (DEX group, minute window).

**What the cohort represents.** Young Solana pools weighted by their early trading activity: pools as a trader
meets them on the tape, not all launches. Busier pools are more likely to be found, so survivors are probably
over-represented; an inverse-probability-weighted waterfall and a split by early-volume tercile check this.
Pools are found through wSOL trades, so the cohort is wSOL-quoted in practice (USDC/USDT pools: zero by design).

**Alive vs dead (§9 D1, §12.8).** Alive = ≥ $1k traded in the 30 days before the snapshot S (end of the last
sampling stage) and ≥ $1k reserve, all labels taken once at S. Results are also shown under $100 and $10k
thresholds, the original "any trade" rule, and "alive 90 days after launch". The naive (survivor) universe is
D1, unless it has fewer than 30 survivors; then megafilter-visible, then alive at 90 days (fixed order).

**Rules.** R1 launch momentum, R2 volume breakout, R3 dip buy, R4 hold 30 days (the headline). One trade per pool
per rule; hourly candles; signals on closes, fills at the next candle that has trades.

**Corrections (the waterfall).** Naive (survivors, no costs, on time) → + dead pools → + fees & slippage → + 1 h
late = honest. Because the order matters, each bar's whisker shows its range over all 6 orders and the table gives
Shapley shares (the average over orders). Dropping the top-5 or top 1% of trades is a **fragility check**,
shown separately: it is not a correction.

**Costs.** Pool fee per side plus $0.05 per swap. Slippage: constant-product impact with quote depth
Q = k·V24/2, where k (reserve per $ of 24 h volume) depends on pool age (0–6 h, 6–24 h, 24–48 h, 2–7 d, 7–30 d,
30 d+), calibrated on today's pools of each age; a bucket with fewer than 50 pools is merged with the next older
one. Trades larger than Q at entry are excluded as not executable, and only pools that trade under both the
on-time and 1 h-late runs enter a waterfall. If over half of $500 hold trades are not executable, the headline
size is $100. Sensitivities: k at q25/q75, flat 0.25% fee, dead pools booked at −100%, returns relative to SOL.

**Inference.** 95% CIs from 2,000 paired, stratified cluster-bootstrap resamples. Anything with n < 30 is "not
estimable"; mean differences with n < 100 are "indicative".
""")
def _k_table(c: dict) -> pd.DataFrame:
    kb = pd.DataFrame(c["buckets"]).T
    if "coverage" in kb:
        kb["sampled ages (h)"] = kb["coverage"].map(lambda v: "–".join(f"{x:g}" for x in v.get("sampled_age_h", []))
                                                    if isinstance(v, dict) else "")
        kb["short sub-ranges"] = kb["coverage"].map(lambda v: v.get("short_subranges") if isinstance(v, dict) else None)
    cols = ("n_own", "n", "merged_with", "q25", "q50", "q75", "sampled ages (h)", "short sub-ranges")
    return kb[[c for c in cols if c in kb]]


if cal and cal.get("buckets"):
    st.markdown(f"**k by pool age, primary ({cal.get('version', 'v2.2')}; merged buckets share one k).** "
                + (cal.get("method", "") or ""))
    st.dataframe(_k_table(cal), width="stretch")
    if (cal.get("sensitivity_v2_2") or {}).get("buckets"):
        st.markdown("**k as registered in v2.2 (sensitivity `k_v2_2`).** Prereg §13: found before any backtest that "
                    "most young-bucket pools in this sample were already drained (reserve < $100 with 24 h volume "
                    "from before the drain) and that each bucket was sampled only at its youngest edge; v2.3 uses "
                    "live pools spread across each bucket. Both are reported.")
        st.dataframe(_k_table(cal["sensitivity_v2_2"]), width="stretch")
        wf = data.get("waterfall")
        if wf is not None and len(wf) and "variant" in wf and (wf.variant == "k_v2_2").any():
            lv = wf[(wf.kind == "level") & (wf.step == 3) & wf.variant.isin(["primary", "k_v2_2"])]
            if "size_usd" in lv and h.get("headline_size_usd"):
                lv = lv[lv.size_usd == h["headline_size_usd"]]
            if len(lv) and "estimate" in lv:
                st.markdown("Honest mean net return per trade, primary k vs v2.2 k:")
                st.dataframe(lv.pivot_table(index="rule", columns="variant", values="estimate", aggfunc="first")
                             .map(lambda x: f"{x:+.1%}"), width="stretch")
samp = data.get("sampling_summary")
if samp:
    st.markdown(f"**Sampling:** {samp.get('windows_drawn')} one-minute windows in {len(samp.get('stages', []))} "
                f"stages; stopped because {samp.get('stopped')}; {samp.get('truncated_windows')} windows hit the "
                "600-trade read limit (inclusion is approximate there).")
    st.dataframe(pd.DataFrame(samp.get("stages", [])).drop(columns=["eligible_by_stratum", "finished_at"],
                                                              errors="ignore"), hide_index=True, width="stretch")
for s in (h.get("statements") or {}).values():
    st.markdown(f"- {s}")

st.markdown("""
**Limitations.** Reserve is a proxy, not observed liquidity, and understates rug losses. CLMM/DLMM pools are
treated as constant-product. Hourly bars hide intrabar moves; MEV is not modelled. Coverage is whatever
CoinGecko indexes. Results describe one launch quarter and these rules only.

**CoinGecko endpoints used:** `/onchain/networks/solana/tokens/{wSOL}/trades/range`, `/onchain/pools/megafilter`,
`/onchain/networks/solana/pools/multi/{addresses}`, `/onchain/networks/solana/pools/{address}/ohlcv/{minute|hour|day}`,
`/onchain/networks/solana/tokens/{wSOL}/pools`, `/onchain/networks/solana/wallets/{address}/trades`.
""")
prereg = config.ROOT / "notes" / "prereg.md"
if prereg.exists():
    with st.expander("Full pre-registration (notes/prereg.md)"):
        st.markdown(prereg.read_text())
provenance(data)

attribution()
risk_note()
