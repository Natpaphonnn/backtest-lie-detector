import re

import pandas as pd
import streamlit as st

from app.common import blotter, attribution, load_results, provenance, risk_note
from graveyard import config

st.title("Method & pre-registration")
st.markdown("How the cohort was built, what was fixed before the first run, and how every number was computed. "
            "Open any section for the detail.")


def _sections(md: str) -> None:
    """Render '**Title.** body' paragraphs as one collapsed expander each (no wall of text)."""
    for para in [x.strip() for x in md.strip().split("\n\n") if x.strip()]:
        m = re.match(r"\*\*(.+?)\*\*:?\s*(.*)", para, flags=re.S)
        if m:
            with st.expander(m.group(1).rstrip(".:")):
                st.markdown(m.group(2))
        else:
            st.markdown(para)


data = load_results()
cal, h = data.get("calibration_age"), data.get("headline") or {}

st.subheader("How it works")
_sections("""
**The question.** A typical memecoin backtest uses pools that are alive today, ignores fees and slippage, and
assumes you trade the instant a signal fires. How much of its return survives fixing those three things?

**Pre-registration.** Universe, rules, parameters, cost model, metrics and the waterfall order were written down,
committed and git-tagged (`prereg-v1` … `prereg-v2.3`) before the first backtest. Rules were git-tagged on
9 Dec 2026, hours before the first backtest the same day (tags 03:03–05:15 UTC, first backtest 23:23 UTC). Tag
dates are git's own; the private repo's push history is the only outside record. Every change is
logged with its reason in the deviations section (D3 was written after the results were seen). All four rules are reported, whatever they show.

**Universe (prereg §9 D2, §12.1–12.2).** CoinGecko's pool megafilter returns most live young pools but very few
dead ones, so it cannot be used to find a graveyard. Instead, random minutes in Apr–Jun 2025 are drawn with a fixed
seed; up to 600 wSOL trades in each minute are read, and a pool joins the cohort only if that minute is **before its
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
late = after all three corrections (pre-registered). Because the order matters, each bar's whisker shows its range over all 6 orders and the table gives
Shapley shares (the average over orders). Dropping the top-5 or top 1% of trades is a **fragility check**,
shown separately: it is not a correction.

**Costs.** CoinGecko returned no pool fee for any of the 22,612 pools, so every swap is charged a flat 0.25% plus
a $0.05 network fee. Real fees in 2025 varied by DEX and are not known here. A fee of 1% instead of 0.25% would
move a round trip by about 1.5 points, small beside the losses shown. Slippage: constant-product impact with quote depth
Q = k·V24/2, where k (reserve per $ of 24 h volume) depends on pool age (0–6 h, 6–24 h, 24–48 h, 2–7 d, 7–30 d,
30 d+), calibrated on today's pools of each age; a bucket with fewer than 50 pools is merged with the next older
one. Trades larger than Q at entry are excluded as not executable, and only pools that trade under both the
on-time and 1 h-late runs enter a waterfall. 10,858 cohort pools had no trade after the entry time and so never
entered the backtest (they would only lower the rate if added). If over half of $500 hold trades are not executable, the headline
size is $100. Sensitivities: k at q25/q75, k as registered in v2.2, dead pools booked at −100%. SOL-relative
returns (§11.10b) are not in the published results. (The flat-0.25% fee rerun was withdrawn: with no pool fees reported it is identical by construction, D3.)

**Headline after the run (D3, written after the results were seen).** The pre-registered mean is dominated by
last-print exits: after a pool is drained, a dust trade prints an arbitrary price and the exit sells at it. The
mean survivor gap's interval covers zero, so the pre-registered fallback (§10.7) applies; the lead figure is the
pre-registered hit-rate comparison (§11.5). The mean is shown in full under "The mean, exactly as pre-registered".

**Truncated windows.** Every one of the 800 sampled minutes held more wSOL trades than the 600 we read. Which 600
the API returns is not documented. The cohort is therefore pools that appear in that slice, and inclusion
probabilities are approximate. The weighted (IPW) result assumes whole minutes were read; they were not, so treat
it as indicative only.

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


st.subheader("Liquidity model and sampling")
if cal and cal.get("buckets"):
    with st.expander("Reserve factor k by pool age"):
        st.markdown(f"**k by pool age, primary ({cal.get('version', 'v2.2')}; merged buckets share one k).** "
                    + (cal.get("method", "") or ""))
        blotter(_k_table(cal), width="stretch")
        st.caption((h.get("statements") or {}).get("k_not_monotone", ""))
        if (cal.get("sensitivity_v2_2") or {}).get("buckets"):
            st.markdown("**k as registered in v2.2 (sensitivity `k_v2_2`).** Prereg §13: found before any backtest that "
                        "most young-bucket pools in this sample were already drained (reserve < $100 with 24 h volume "
                        "from before the drain) and that each bucket was sampled only at its youngest edge; v2.3 uses "
                        "live pools spread across each bucket. Both are reported.")
            blotter(_k_table(cal["sensitivity_v2_2"]), width="stretch")
            wf = data.get("waterfall")
            if wf is not None and len(wf) and "variant" in wf and (wf.variant == "k_v2_2").any():
                lv = wf[(wf.kind == "level") & (wf.step == 3) & wf.variant.isin(["primary", "k_v2_2"])]
                if "size_usd" in lv and h.get("headline_size_usd"):
                    lv = lv[lv.size_usd == h["headline_size_usd"]]
                if len(lv) and "estimate" in lv:
                    st.markdown("Mean return per trade after all three corrections (pre-registered), primary k vs "
                                "v2.2 k (inherits the last-print artefact):")
                    blotter(lv.pivot_table(index="rule", columns="variant", values="estimate", aggfunc="first")
                                 .map(lambda x: f"{x:+.1%}"), width="stretch")
wf_all = data.get("waterfall")
if wf_all is not None and len(wf_all) and h.get("headline_size_usd"):
    SENS = {"primary": "primary (k at median)", "k_q25": "k at 25th percentile", "k_q75": "k at 75th percentile",
            "k_v2_2": "k as registered in v2.2", "dead_exit_total_loss": "dead pool = total loss (outer bound)",
            "naive_in_megafilter": "naive = megafilter-visible pools", "naive_alive_t90": "naive = alive at 90 days",
            "pool_bootstrap": "pool-level bootstrap",
            "ipw": "weighted (IPW) — indicative only: assumes whole minutes were read; they were not"}
    sv = wf_all[(wf_all.kind == "level") & (wf_all.step == 3) & (wf_all.rule == "R4")
                & (wf_all.size_usd == h["headline_size_usd"]) & wf_all.variant.isin(list(SENS))]
    if len(sv):
        with st.expander("Sensitivity runs (pre-registered mean)"):
            st.markdown("**Sensitivity runs, pre-registered mean after all three corrections (R4, $500).** Every row "
                        "inherits the last-print artefact; read them as a check on the model, not as returns. (The flat "
                        "0.25% fee rerun is withdrawn: identical by construction, D3.)")
            blotter(pd.DataFrame({"run": sv.variant.map(SENS),
                                       "mean [95% CI]": [f"{r.estimate:+,.1%}  [{r.ci_low:+,.1%}, {r.ci_high:+,.1%}]"
                                                         for r in sv.itertuples()]}), hide_index=True, width="stretch")
fl = data.get("fourth_lie") or {}
if fl.get("k_sensitivity_hit_median"):
    with st.expander("How much does k matter?"):
        st.markdown((h.get("statements") or {}).get("k_sensitivity", "") +
                    " For the share of winning trades and the median it barely matters (R4, $500):")
        ks = pd.DataFrame(fl["k_sensitivity_hit_median"]).T
        ks.index = [i.replace("hit_", "share winning · ").replace("median_", "median · ").replace("_net_1h",
                    ", after all three corrections").replace("_gross_on_time", ", gross on time") for i in ks.index]
        blotter(ks.map(lambda x: f"{x:+.1%}"), width="stretch")
samp = data.get("sampling_summary")
if samp:
    with st.expander("Sampling stages"):
        st.markdown(f"**Sampling:** {samp.get('windows_drawn')} one-minute windows in {len(samp.get('stages', []))} "
                    f"stages; stopped because {samp.get('stopped')}; {samp.get('truncated_windows')} windows hit the "
                    "600-trade read limit (inclusion is approximate there).")
        blotter(pd.DataFrame(samp.get("stages", [])).drop(columns=["eligible_by_stratum", "finished_at"],
                                                                  errors="ignore"), hide_index=True, width="stretch")
with st.expander("All disclosure statements (headline.json)"):
    for s in (h.get("statements") or {}).values():
        st.markdown(f"- {s}")

st.subheader("Limitations and data sources")
_sections("""
**Limitations.** Reserve is a proxy, not observed liquidity, and understates rug losses. CLMM/DLMM pools are
treated as constant-product. Hourly bars hide intrabar moves; MEV is not modelled. Coverage is whatever
CoinGecko indexes. Results describe one launch quarter and these rules only. Pool fees were not reported by the API (flat 0.25%
used). Every sampled minute was truncated at 600 trades. Exits at the last printed price can book impossible gains
(the fourth lie); the mean is therefore not read as a return.

**Check your backtest** is a tool, not part of the pre-registered study. It applies the study's alive rule (D1),
the study's post-hoc tradable-hour rule (D3, written after the results) and the depth model (only for pool ages up
to 888 h, the calibrated range) to pools a user pastes; its results are not study results.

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
