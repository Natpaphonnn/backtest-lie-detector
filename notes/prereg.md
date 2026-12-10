# Pre-registration — Graveyard Backtester (v1, 9 Dec 2026)

Written, committed and git-tagged `prereg-v1` **before any backtest has been run** and before any
cohort OHLCV has been inspected. Any later change goes in §9 "Deviations" with date and reason;
the original text stays.

## 1. Question
Do simple rule-based strategies on newly launched Solana DEX pools look better when tested only on
pools that are still alive today (survivors) than when tested on the full launch cohort, including
pools that later died? Primary quantity: the **survivor-bias gap** = metric(survivors) − metric(all).
A gap near zero (CI covering 0) is a valid, reportable result. Rules and parameters are fixed below
and are **not** tuned after seeing results.

## 2. Universe
### 2.1 Cohort
- Network: Solana. Pools **created 2025-04-01 00:00 UTC ≤ `pool_created_at` < 2025-07-01 00:00 UTC** (Q2 2025).
- AMM pools only, four strata by CoinGecko/GeckoTerminal DEX id:
  - `pumpswap` (graduated pump.fun tokens — the "pump-style" stratum)
  - `raydium` + `raydium-clmm`
  - `meteora` + `meteora-damm-v2` + `meteora-dlmm-pro`
  - `orca`
- Excluded: bonding-curve / launchpad pools (`pump-fun`, `meteora-dbc`, `raydium-launchlab`, other launchpads) —
  their price is a deterministic curve and they "end" at graduation rather than dying.
- Quote token ∈ {wSOL `So11111111111111111111111111111111111111112`, USDC `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v`,
  USDT `Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB`} (mints verified via the API on 9 Dec); base token not in that set.

### 2.2 Sampling (seed = 20261209)
1. For each stratum, draw **200 one-hour windows** uniformly without replacement from the 2,184 hours of the cohort window.
2. For each window, enumerate all pools of the stratum created in it via `/onchain/pools/megafilter`
   (`networks=solana`, `dexes=<stratum ids>`, `pool_created_hour_min/max` set to the window ± 1 h,
   `sort=pool_created_at_desc`, page until empty), then keep exact `pool_created_at` inside the window.
3. Shuffle the candidate list (same seed) and process in that order. Fetch hourly OHLCV and apply the
   eligibility rule (§2.4). **Stop at 250 eligible pools per stratum** or when candidates run out.
   Target N ≈ 1,000 pools. Every excluded pool and reason is logged.

### 2.3 Dead-pool inclusion check (decides the discovery source; done before any backtest)
The docs do not state whether megafilter returns inactive pools. Test: for each stratum, query megafilter
over the whole cohort age band with `sort=h24_volume_usd_asc`. If it returns cohort pools whose last
trading day (§3) is > 30 days ago, megafilter includes dead pools → use §2.2 as written.
**Otherwise (fallback B):** discover pools from historical trades instead —
`/onchain/networks/solana/tokens/{wSOL}/trades/range` over 200 random 1-minute windows inside the cohort
window per run, collect `pool_address`es, resolve them via `pools/multi`, keep pools of a stratum whose
`pool_created_at` is within the 24 h before the trade and inside the cohort window; then steps 3 onward.
The outcome of this check is recorded in §9 before the first backtest.

### 2.4 Eligibility (uses only information available before the first possible entry)
- `t0` = `pool_created_at`; `T_d` = floor_hour(t0) + 2 h (first decision time).
- Eligible iff USD volume of hourly candles starting before `T_d` is **≥ $1,000**.
- Nothing measured after `T_d` (and nothing about today's state) is used for eligibility.

## 3. Survivor / dead definition (as of snapshot time S = the full data pull, recorded in the cache manifest)
- `last_trade_day` = newest daily OHLCV candle (empty days are skipped by the API).
- **Alive** iff `last_trade_day ≥ S − 30 days` **and** current `reserve_in_usd ≥ $1,000`.
- **Dead** otherwise, including pools that `pools/multi` no longer returns.
- (a) "Survivors-only" universe = alive pools; (b) "All" = full eligible cohort.

## 4. Data
- Hourly OHLCV in USD (`/ohlcv/hour?aggregate=1&currency=usd`) from floor_hour(t0) to t0 + 37 days.
- Pool metadata and current reserve from `/pools/multi`; last trading day from `/ohlcv/day?limit=1`.
- Cached as parquet with a manifest of fetch timestamps.

## 5. Execution and cost model (shown next to every result)
- Signals are evaluated on hourly **closes**; fills happen at the **open of the next available candle**.
- TP/SL are checked on hourly closes (not intrabar). Time exits fill at the first candle at or after the exit time.
- Trade size default **$500** (secondary: $100, $1,000, $5,000). One trade per pool per rule.
- **Fee**: the pool's `pool_fee_percentage` per side (fallback 0.25% if missing) + $0.05 per swap (network/priority fee).
- **Slippage**: constant-product price impact against quote-side reserve `Q = R_t / 2`:
  buy of $q fills at mid × (1 + q/Q); sell of $s worth at mid returns s·Q/(Q+s).
- **Reserve proxy** `R_t = k × V24_t`, with `V24_t` = USD volume of the 24 hourly candles before the fill.
  `k` = median(reserve_in_usd / 24h volume) over young pools (age ≤ 48 h, same strata) from
  `/onchain/networks/solana/new_pools` at snapshot time (age-matched calibration), paging until ≥ 200
  in-scope pools or the 48 h list is exhausted. Historical reserves
  can't be reconstructed for 2025 (liquidity events only exist for PumpSwap/Meteora DAMM v2 from May 2026).
  Secondary: slippage × 0.5 and × 2.
- **Dead while held**: if a position is open and the pool has no candle after its last candle L inside the
  data window, exit at close(L) minus fee and slippage computed at L. Secondary: treat as −100%.

## 6. Rules (fixed parameters)
| id | name | entry | exit |
|---|---|---|---|
| R1 | Launch momentum | at `T_d`: last close before `T_d` ≥ 1.25 × first open | TP +100% / SL −50% / time 72 h |
| R2 | Volume breakout | first close in [`T_d`, t0+7d] with trailing-24h volume ≥ $100,000 | TP +50% / SL −30% / time 7 d |
| R3 | Dip buy | first close in [`T_d`, t0+7d] ≤ 0.4 × running max high since launch | TP +50% / SL −40% / time 48 h |
| R4 | Hold baseline | at `T_d` unconditionally | time exit at t0+30d (no TP/SL) |

## 7. Metrics and inference
Per rule × universe (All, Survivors), net of costs:
n pools entered, mean and median net return per trade, hit rate (net > 0), worst trade,
total PnL in units of trade size, max drawdown of cumulative PnL (trades ordered by exit time, in trade-size units).
**Gap** = Survivors − All for mean return, hit rate, worst trade, max drawdown.
95% CIs by **pool bootstrap**: 2,000 resamples of pools with replacement, stratified by stratum, seed 20261209;
both universes recomputed in each resample (paired). Results reported pooled and per stratum.
All four rules are reported. Four comparisons: CIs are descriptive, not multiplicity-corrected.

## 8. Known limitations (stated up front)
Reserve proxy is not observed liquidity; constant-product formula approximates CLMM/DLMM pools; hourly bars
hide intrabar moves (SL may fill much worse); megafilter coverage of 2025 pools is whatever CoinGecko indexes;
`k` is calibrated on Dec 2026 young pools, not 2025 ones; no MEV/sandwich costs modelled.

## 9. Deviations log
_(none yet)_

### D1 — 9 Dec 2026 — "alive" uses volume, not "any trade" (decided before any backtest)
Evidence (probe of §2.3, `data/results/probe_megafilter.json`, and a manual look at 4 PumpSwap pools from that
probe): pools with $0 24h volume and $75–$4k reserve still record dust/bot trades of $0.01–$200 every few days,
so "newest daily candle within 30 days" labels economically dead pools as alive. The v1 rule cannot do its job.
**New primary rule:** alive iff USD volume summed over the daily candles of the 30 days before snapshot S is
**≥ $1,000** and current `reserve_in_usd ≥ $1,000`; dead otherwise (including pools missing from `pools/multi`).
The v1 literal rule is still computed and its alive count is shown in the universe stats for transparency.
The same finding makes the automated decision of `scripts/probe_megafilter.py` ("no pool with last trade > 30 d
→ fallback B") uninformative; §2.3 is instead decided by the completeness test logged in D2.

### D2 — 9 Dec 2026 — §2.3 completeness test → fallback B (decided before any backtest)
Test (`scripts/probe_completeness.py`, output `data/results/probe_completeness.json`): 25 random 1-minute windows
in the cohort (seed stream [20261209, 23]); wSOL `trades/range` (2 pages × 300 trades per window) → 2,386 stratum-DEX
pools, all resolved by `pools/multi`; 1,242 of them were in-scope cohort pools ≤ 24 h old at the trade. For each,
megafilter was queried for its creation hour. Found: **62 / 1,242**. Among pools still active today (D1 rule):
**14 / 17 found**. Among dead pools: **48 / 1,225 found**. Megafilter is therefore not complete for dead pools, and
using it would build survivorship bias into the universe itself.
**§2.3 decision: fallback B** (v1 §2.3) with these fixed parameters, set before running it:
- 200 one-minute windows drawn uniformly without replacement from the cohort's 131,040 minutes,
  seed stream `[20261209, 2]` (B); per window `trades/range` on wSOL, `per_page=300`, up to 2 pages.
- Keep trades whose `pool_dex` is in a stratum; resolve pools via `pools/multi`; keep in-scope pools with
  `pool_created_at` in [trade minute − 24 h, trade minute] and inside the cohort. A pool seen in several windows
  belongs to the first (earliest) one. Sampling cluster = (stratum, window).
- Then v1 §2.2 step 3 unchanged (seeded shuffle, eligibility, stop at 250 eligible per stratum).
- Known property: inclusion probability rises with a pool's early trading activity (activity-weighted sample of
  young pools, not uniform over launches). Stated as a limitation; eligibility already requires early activity.
The megafilter finding itself (82% of active vs 4% of dead young pools returned) is reported in the app as a
property of the data source, not as a backtest result.

### D3 — 10 Dec 2026 — after results were seen: last-print artefact, null fee, headline choice, one post-hoc rule
**This entry was written after the pre-registered results were seen** (run once, at 7972fd9 under the prereg-v2.3
gate; results commit 442d8e7). The pre-registered results are unchanged: they are not rerun, trimmed or winsorised,
and they stay on screen in full.

**Observed.**
1. *Last-print artefact.* In R4 at $500 (q50 k), the gross mean with dead pools included is +12,386,737% per trade.
   192 trades have a gross return above 100×, and 189 of them are in pools dead today. Mechanism, confirmed on the
   candles of the largest trades: after a pool is drained, a dust trade prints an arbitrary price (e.g. one trade
   of about $2.60 at about 10,000× the previous close, 15 h after the drain). The engine exits at that candle's
   price (v1 §5). Exit liquidity is k × the previous 24 h volume (v1 §5, §11.2), which still includes the heavy
   trading before the drain, so the sale is modelled as fillable. Both weaknesses were named as limitations before
   the run; their size was not anticipated. The same mechanism can reach time exits and take-profit / stop-loss
   triggers, wherever the fill or trigger candle is a dust print. This is a pre-registered modelling choice that
   failed, not a code error: the engine did what v1 §5 says, and three hand-checked trades matched it.
2. *Null pool fee.* CoinGecko returned `pool_fee_percentage = null` for all 22,612 cohort pools, so every swap was
   charged the default 0.25% plus a $0.05 network fee. A check of three live pools (pumpswap, raydium, meteora) on
   10 Dec 2026 got `null` from the single-pool endpoint too, so the null comes from the API, not our parser. The
   flat-0.25% fee sensitivity (§11.9) is identical to the primary by construction and is withdrawn.

**Headline choice under the pre-registration.** The mean survivor gap after all three corrections is −361 pp
(95% CI −2,569 to +2,122), which covers zero. §10.7 therefore triggers the fallback headline: 43.8% of positions
were in a pool that stopped trading before the planned exit. The lead figure becomes the pre-registered hit-rate
comparison (§11.5, shown beside the mean). R4 at $500, q50 k, win = return > 0, cells of grid.parquet:
- pools alive today, gross, on time: 33.6% (39 of 116; universe = survivors, costs = gross, lag 0);
- all pools, gross, on time: 10.2% (965 of 9,494; universe = all, costs = gross, lag 0);
- all pools, after fees, price impact and a 1 h delay: 3.6% (341 of 9,494; universe = all, costs = net, lag 1).
The survivor figure is gross on time. Survivors after costs and 1 h late also give 33.6% (39 of 116).
The mean waterfall stays on the page in full under "The mean, exactly as pre-registered". The bar formerly
labelled "honest" is renamed "after all three corrections (pre-registered)".

**One post-hoc rule ("tradable-print exit").** Specified from the mechanism, without computing its effect, and
applied only to candles after the entry fill:
- A candle is tradable if its USD volume is at least the trade size.
- Take-profit and stop-loss triggers are read from tradable candles only.
- Every exit fills on a tradable candle: the open of the first tradable candle at or after the exit time (plus
  lag).
- If no tradable candle exists at or after the planned exit inside the data window, the position is stranded.
- Stranded positions are reported two ways, as a bracket: low = total loss (−100%); high = sold at the close of
  the last tradable candle with the usual cost model.
- Entries, eligibility, the executability cap, k, the cohort and the bootstrap are unchanged.

The rule's code and tests are committed and tagged `posthoc-v1` before it runs. It runs once, writes separate
`_posthoc` result files, and never regenerates the pre-registered files. On screen it sits beside the
pre-registered numbers with a "post-hoc, 10 Dec" badge, never in their place. Wording: "After seeing the result we
added one rule: an exit only counts on a candle where at least the trade size was traded. This is a post-hoc
correction, not part of the pre-registration." No second version and no tuning. If its mean is still implausible,
that is reported, and the reserve proxy is named as the remaining cause.

**D3 addendum, 10 Dec 2026, before the post-hoc run (written before `posthoc-v1` is tagged and before any post-hoc
number exists).**
- *Correction to "Observed" 1.* The on-chain check (`data/results/artefact_check.json`) shows the exhibit print at
  about 10 million × the previous close, not 10,000×: $2.60 of trading (two swaps of about $1.30) at $1,639.54 after
  a close of $0.000163, 15 h after the sell-off. All three checked prints are confirmed on Solana mainnet. None is
  flagged anomalous by the API.
- *Scope of the one post-hoc run.* Only the headline configuration: R4 at $500, k q50, both lags. It runs on exactly
  the pre-registered paired, executable trades, with the same cohort, alive rule and cluster bootstrap (2,000
  resamples).
- *Implementation readings of the rule (`graveyard/posthoc.py`).*
  - "Candles after the entry fill" means the entry candle, whose close comes after the fill at its open, and every
    later candle. These are the same candles the pre-registered engine scans for TP/SL. Exit fills are on candles
    after the entry candle.
  - If a stranded position has no tradable candle after the entry fill at all, there is no price to sell at, so
    the high end equals the low end (−100%).
- *Reporting.* Both ends of the bracket are reported for share winning, median and mean, beside the pre-registered
  values. If the high-end mean after all three corrections is still above +1,000%, the panel names the reserve
  proxy as the remaining cause. That threshold only selects the wording; it changes no number.

### D4 — 10 Dec 2026 — post-hoc robustness check of the exit-depth model (written after the results were seen)
**This entry was written after the pre-registered results were seen.** It adds one diagnostic and changes no
pre-registered number: the headline stays 33.6% / 10.2% / 3.6%, and nothing is rerun, trimmed or winsorised.
The diagnostics below were computed post-hoc, not blind: they come from a read-only audit run on 10 Dec, before this
entry was written. D4 is the last post-hoc entry.

**Question.** In R4 at $500 (k q50, all pools, net, 1 h late), 568 trades are up before costs but lose about 100%
net. Their exits fill in an hour preceded by under $0.08 of trading in 24 h. The depth proxy Q = k × V24 / 2 (§5)
is therefore near zero and the sale returns about $0. How much of the 3.6% does this model choice drive?

**Flagged in advance.** §10.4 (prereg-v2, before any backtest): "the reserve proxy R = k × V24 is circular for dying
pools (V24 → 0 ⇒ the modelled exit approaches −100% by construction)". This is a pre-registered design choice, not
a code error. Historical 2025 reserves cannot be observed (§5).

**Diagnostic.** Same 9,494 trades, same entries and exit prices; only the depth (or price impact) at the fill is
swapped. Script `scripts/posthoc_d4.py` (cache-only; it first checks that the engine reproduces every published
trade), output `data/results/posthoc_d4.json`. All-pool win rate after all three corrections:
- pre-registered: 3.6% (341 of 9,494);
- depth from data we have: 3.7% using the exit hour's own volume (348), or 3.7% using each drained pool's
  reserve at the snapshot (355);
- entry depth held to the exit: 9.6% (908);
- no price impact when selling: 10.5% (995);
- **upper bound**, zero price impact on both entry and exit: 11.6% (1,101), about 1 in 9. This bound buys and sells
  any size at the printed price, dust prints included, so it is not a realistic estimate.

The survivor-only backtest is 33.6% (39 of 116, gross, on time). Even the upper bound, with zero price impact on both
entry and exit, is 22 pts below it. On screen, D4 sits inside "Statistical detail" with a "post-hoc · D4" badge, beside the
pre-registered numbers and never in their place.

**Also recorded.** 10,858 of the 22,612 cohort pools had no trade at or after their first decision time, so no
entry was possible and they are outside every backtest (§5: fills at the next candle that has trades). Adding
them could only lower the win rate. The method page now states this count.

---

## 10. Amendment v2 — 9 Dec 2026 ("Backtest Lie Detector")
Written and tagged `prereg-v2` **before any real backtest has been run**. No backtest result on real data existed
when it was written; only the §2.3 probes (D1/D2) had touched real data. v1 text above is unchanged; where this
section conflicts with v1 §5–§7, this section governs.

### 10.1 What is added and why
A backtest can overstate an edge in several ways at once. Survivorship stays the headline; three more "lies"
are measured, each as a switch:

| Switch | Off (naive) | On (honest) |
|---|---|---|
| Survivorship | survivors-only universe | full cohort incl. dead pools |
| Costs | no fees, no slippage (gross) | pool fee + $0.05/swap + reserve-proxy slippage (v1 §5) |
| Execution lag | fill at open of first candle with ts ≥ trigger time | fill at open of first candle with ts ≥ trigger time + **1 h** (entries and TP/SL/time exits; the dead-while-held exit is unchanged) |
| Outlier dependence | all trades | **top-5 trades by net return removed** (one trade per pool, so trades, not days) |

Signals already use only candles closed before the decision time (v1 §5). The lag switch measures what happens
when data or execution arrives one bar late.

### 10.2 Headline: waterfall (R4 hold baseline, $500)
Mean net return per trade at each step, each with a 95% bootstrap CI (§10.4):
1. naive = survivors-only, gross, lag 0, all trades
2. + dead pools (full cohort)
3. + fees & slippage
4. + 1-bar lag
5. − top-5 trades = **honest**

Sentence template: "of the naive +X% per trade, Y% is left". The same waterfall is computed for R1–R3
(shown, not headline). In the bootstrap, the top-5 removal is applied inside each resample.

### 10.3 Grid (precomputed, committed as aggregates only, no prices)
Rules R1–R4 × trade size {$100, $500, $1,000, $5,000} × lag {0, 1} × costs {gross, net} × universe
{survivors, all} × top-5 {kept, removed}. Cost sensitivity uses the **quartiles of k** (q25, q50 = primary, q75)
from the calibration sample. This replaces the v1 ×0.5/×2 multipliers; the dead-exit = −100% variant from v1
is kept as a secondary.

### 10.4 Inference changes
- **Cluster bootstrap (primary):** resample the sampling clusters (stratum × one-hour launch window, or the
  sampling minute under fallback B) with replacement within stratum, 2,000 resamples, seed 20261209, paired
  across universes and switches. Per-pool resampling (v1 §7) is reported as a secondary.
- **Minimum sample:** if a group being compared has n < 30 trades, the gap is reported as **"not estimable"**,
  never as 0.
- **Gross first:** every survivor gap is shown gross of costs first, then net. Reason: the reserve proxy
  R = k × V24 is circular for dying pools (V24 → 0 ⇒ the modelled exit approaches −100% by construction).
  Stated limitation: the proxy understates rug losses (LP pulled before volume dries up) and overstates
  price impact on CLMM/DLMM pools.

### 10.5 Secondary survivor definition
**Alive at t0 + 90 days:** USD volume in the 30 days ending t0 + 90 d ≥ $1,000 (from daily candles; reserve
history is not observable). Reported next to the primary (D1) definition.

### 10.6 Missing pools
Pools that `pools/multi` no longer returns **and** that have no OHLCV are counted per stratum and reported as a
lower bound on the bias (they cannot be backtested, and they are presumably dead).

### 10.7 Fallbacks
- Discovery: if megafilter is incomplete for dead pools (D2), use fallback B (v1 §2.3). If trades/range also
  cannot reach 2025, use **fallback cohort C**: pools created 2026-05-01 → 2026-09-30 on PumpSwap and Meteora
  DAMM v2, where `liquidity_events` give observed liquidity (replacing the reserve proxy for those pools).
  All other rules unchanged.
- **Headline fallback** if the survivor gap is null or not estimable: "X% of positions were in a pool that
  stopped trading before the planned exit" and "remove the best 5 of N trades and the mean goes from +A% to
  B%". Both are computed regardless and shown on the results page.

### 10.8 Wallet panel rule (pre-stated)
A pool is flagged inactive if it had no trade in the last 7 days OR reserve < $1k now. The 30-day rule cannot
fire inside a 30-day wallet window. The wallet panel is descriptive and not part of the inference.

### 10.9 Dropped
Seasonal-EWMA risk bands / CRPS (addendum item 5): cut on 9 Dec, before any implementation.
Free-parameter strategy builder: replaced by the precomputed grid (§10.3).

---

## 11. Amendment v2.1 — 9 Dec 2026 (FABLE R2 review)
Written and tagged `prereg-v2.1` **before any real backtest**. Real data touched so far: the §2.3 probes (D1, D2)
and a 15-pool dev sample of the fallback-B pipeline (3 windows; no backtest run on it). Where this section conflicts
with §10, this section governs. v1 and v2 text unchanged.

**11.1 D2 exists.** The completeness test, its result and the discovery decision (fallback B) are in §9 D2
(commit 4ffdc84, tagged `prereg-v2`). Note: D1 was *data-informed* (written after seeing dust trades in the probe,
before any backtest); the app says so.

**11.2 k by pool age.** The reserve proxy R = k × V24 uses k by pool-age bucket **0–2 d, 2–7 d, 7–30 d, 30 d+**.
For each bucket: megafilter (`networks=solana`, `dexes` = all stratum ids, `pool_created_hour_min/max` = bucket
bounds, `sort=pool_created_at_desc`), paging until ≥ 200 in-scope pools with 24h volume > 0 or 50 pages; k_bucket =
median(reserve_in_usd / 24h volume), plus q25/q75 for sensitivity. At each fill the bucket is chosen by pool age at
the fill time. Megafilter's bias toward active pools (D2) is acceptable here because k describes pools that are
still trading. Replaces the single `new_pools` calibration of v1 §5 / §10.3.

**11.3 Honest return ends after the lag step.** Waterfall (fixed order):
Naive (survivors only, gross, on time) → + dead pools → + fees & slippage → + 1 h late = **honest**.
Top-trade removal is **not** a correction: it is a separate, hatched **fragility** bar (top-5 removed) next to
honest. Every grid cell also reports **top 1% removed** (ceil(0.01·n) best trades).

**11.4 Bracket.** Gross (exit at last close, no fees, no impact) and net are reported as a **bracket** around the
cost effect. The dead-exit = −100% variant is the outer lower bound.

**11.5 Reporting floor.** n ≥ 30 stays the floor ("not estimable" below it). Median and hit-rate gaps are shown
next to the mean gap. Mean gaps with n < 100 are labelled **"indicative"**.

**11.6 Lag label.** The lag bar is labelled **"1 h late"**. v1 already fills at the next open, so there is no look-ahead
to remove; this bar measures execution one hour later. It is shown even if it is positive.

**11.7 Executability cap.** If trade size > modelled quote reserve Q at entry (k from §11.2, q50), the trade is
**"not executable"**. Such trades are counted, reported per rule × size, and excluded from every step of that
rule × size's waterfall, so the steps stay paired.

**11.8 Snapshot.** Snapshot time S is frozen at the 10 Dec 2026 full pull, recorded in the cache manifest and
shown on the page. All alive/dead labels use that S.

**11.9 Fees.** `pool_fee_percentage` is today's value, not the 2025 value (stated). Sensitivity: a rerun of the
primary waterfall with a flat 0.25% fee for every pool.

**11.10 Extra outputs.**
(a) **Naive-universe share:** the share of the final cohort that megafilter returns today when queried for each
pool's creation hour (D2 method). This is what a "default megafilter pull" would have shown.
(b) **SOL-relative returns (secondary):** (1 + r) / (1 + r_SOL) − 1 over the same entry→exit interval, with SOL/USD
taken from the hourly OHLCV of the highest-liquidity SOL/USDC pool at snapshot (one pool, chosen before
the backtest and recorded in run_meta).
(c) Statement: CIs are conditional on one launch quarter (Q2 2025) and do not cover regime variation.

**11.11 Waterfall attribution.** The three corrections (survivorship, costs, lag) give 8 switch combinations, all
in the precomputed grid. Each bar's **whisker = min–max of that correction's contribution over all 6 orderings**.
A **Shapley table** gives each correction's average contribution over the 6 orderings, computed inside every
bootstrap resample, so the CIs are paired.

**11.12 Call budget.** This project uses ≤ 250k CoinGecko calls and ≤ 200 RPM (the key is shared). Calls used are
logged in notes/STATUS.md.

---

## 12. Amendment v2.2 — 9 Dec 2026 (FABLE R3 review)
Written and tagged `prereg-v2.2` **before the full pull and before any real backtest**. Real data touched so far:
the §2.3 probes (D1, D2) and the 15-pool dev sample of §11 (no backtest run on it). Where this section conflicts
with §2, §5, §10 or §11, this section governs. Earlier text unchanged.

### 12A. Before the full pull (these decide what data is fetched)

**12.1 Discovery uses pre-entry trades only.** A pool found in window t (a one-minute window of wSOL trades) is kept
only if the discovering trade is before its own decision time T_d: t0 ≤ t + 1 min **and t < T_d(t0)**. Windows are
whole minutes and T_d is on the hour, so this is the same as "every trade in the window is before T_d". This
replaces the "created within 24 h before the window" rule of §9 D2. Inclusion then depends only on pre-entry
activity, the same information set as eligibility. A pool seen in several windows belongs to the **earliest
qualifying** window among all windows drawn; cluster = (stratum, that window).

**12.2 No per-stratum cap; staged stopping rule.** The 250-per-stratum cap of §2.2 is removed: every discovered
candidate is processed (eligibility checked).
- Stage 1 is the 200 windows of D2 (`sample_minutes(200)`, seed stream [20261209, 2]). Later stages draw 200 more
  windows each from the same cohort minutes, excluding windows already drawn: a fixed permutation of the remaining
  minutes from seed stream [20261209, 3], taken in order, 200 per stage.
- After each stage, count **N = eligible primary (D1) survivors with an R4 trade at both lags (0 and 1 h) that is
  executable at $500** (§11.7 with the k of §12.5, q50). The count uses labels and entry-time fields only. For this
  count only, D1 labels are taken provisionally for the stage's new eligible pools; these provisional labels are
  never used in any analysis. **No return is computed or viewed between stages; run_backtests.py is not run.**
- If N < 100, draw the next 200 windows and repeat.
- **Stop at the first stage where N ≥ 100, or at 1,400 windows, or at 120k universe-building calls, whichever
  comes first.** Universe-building calls = discovery (trades/range), pools/multi, eligibility OHLCV and the
  provisional labels; the cap is checked at the end of each stage, so the last stage can overshoot by at most one
  stage. Calls made after the stop (labels at S, §12.4 minute candles, §11.10 megafilter lookups and SOL reference)
  are logged separately. All calls stay within the 250k budget of §11.12.

**12.3 Which naive (survivor) universe leads, fixed now and applied mechanically at the stop.** n = survivors in
the headline rule × size waterfall (after §11.7 and §12.10).

| Order | Naive universe | Use it if |
|---|---|---|
| 1 | Alive today (D1) | n ≥ 30; labelled "indicative" below 100 |
| 2 | Returned by megafilter today (§11.10a made into a universe) | D1 has n < 30 and this has ≥ 30 |
| 3 | Alive at t0 + 90 d | Both above have n < 30 and this has ≥ 30 |
| 4 | None: the two fallback headline numbers of §10.7 | All three have n < 30 |

The other definitions are reported as secondaries. Median and hit-rate gaps sit beside the mean gap (§11.5).

**12.4 Estimand; size-bias secondaries.** The primary estimand is stated as **"young Solana pools weighted by their
early (pre-entry) trading activity"**, i.e. pools as a trader meets them on the tape, not "all launches".
Survivors are probably more active early, so the survivor share is likely overstated relative to all launches.
Pre-stated secondaries:
1. **Inverse-probability weights** w = 1 / min(1, m · A / M), with A = number of minutes with a trade before T_d
   (from one minute-OHLCV call per eligible pool over [t0, T_d)), m = number of windows drawn in total,
   M = 131,040; weights capped at their 99th percentile. Reported as a weighted version of the headline waterfall
   levels and gap (no fragility bars).
2. **Gap by tercile of pre-T_d volume** (the eligibility volume of §2.4).
The minute candles for the weights are pulled with the full pull.

**12.5 k by finer age buckets; thin-bucket merge.** Replaces the buckets of §11.2 (method unchanged otherwise):
**0–6 h, 6–24 h, 24–48 h, 2–7 d, 7–30 d, 30 d+.** For pools under 24 h old, megafilter's 24 h volume is volume since
launch, the same quantity the engine uses at entry, so calibration and use match. **Thin bucket:** fewer than 50
pools with positive volume after 50 pages → merge with the next older bucket (k quantiles computed on the union and
used for both); repeat while still thin. If the oldest bucket (or group) is thin, merge downward. Merges are recorded
in calibration_age.json and on the method page.

**12.6 Scope note.** Only pools with wSOL on one side can be found through wSOL trades, so the cohort is
**wSOL-quoted in practice**; USDC- and USDT-quoted pools (in the v1 scope) number zero by design, and this is
stated. Only 600 trades per minute are read (2 pages × 300); if a minute holds more, which trades are returned is
not documented, so inclusion probabilities are approximate. The number of windows that hit the 600 limit is logged
and reported.

**12.7 Snapshot.** Snapshot S = **the end time of the last sampling stage** (replaces the date in §11.8). All alive
labels (D1, v1 literal, the §12.8 thresholds; t0 + 90 d is fixed by date) are taken **in one pass at S**, not stage
by stage. Once S is set, the code refuses to relabel.

### 12B. Before the first backtest

**12.8 D1 sensitivity and disclosure.** Pre-stated alternative thresholds **$100 / $1,000 / $10,000 on both
30-day volume and reserve**, each reported with its survivor count and the R4 gap, next to the v1 literal rule.
Stated weakness: `reserve_in_usd` for a pool with no trades is valued at a stale price, so the reserve leg alone
means little; the volume leg does the work. Disclosure wording (method page):
> "Alive" means at least $1,000 traded in the 30 days before the snapshot and at least $1,000 of reserves. The first
> written rule was "any trade in the last 30 days". Before any backtest was run, a data check showed that rule counts
> abandoned pools as alive, because bots still send trades of a few cents to them. We changed the rule on 9 Dec 2026,
> recorded the change in the pre-registration (D1), and show results under the original rule and under stricter and
> looser thresholds below. No strategy result had been seen when the rule changed.

Tooltip on the survivor count: "Alive = ≥ $1k volume in the last 30 days and ≥ $1k reserves. Rule revised once
before any backtest; see Method."

**12.9 Headline size.** The not-executable share (§11.7) is shown per rule and size beside every waterfall. **If more
than 50% of R4 trades are not executable at $500, the headline size drops to $100** by this rule, not by choice.

**12.10 Waterfall on pools trading under both lags.** Each rule × size waterfall uses only pools with a trade under
both lag 0 and lag 1 (and executable, §11.7); the number dropped is reported.

**12.11 "Stopped trading before exit" from candles only:** no candle at or after the planned exit time (time exit,
or the TP/SL trigger) inside the data window. Today's alive label is not used. The fallback headline of §10.7 uses
this definition.

**12.12 Missing pools** (§10.6) are counted from the sampling log: candidates with `no_ohlcv` or `ohlcv_error_*`,
plus discovered pools that pools/multi did not resolve (reported separately, since their age is unknown).

**12.13 Megafilter finding.** Recomputed on the full cohort with a cluster-bootstrap CI (resampling windows within
stratum), and phrased as a fact about one query on one day, e.g.: "Of N_dead Solana pools from Q2 2025 that no
longer trade, a megafilter query for their launch hour returned x (y%). Of N_alive that still trade, it returned z.
Queried <date>; pools found through CoinGecko's historical trades endpoint." Neutral tone: megafilter is a discovery
tool for live pools; CoinGecko's trades and OHLCV endpoints still hold the dead pools' history, which is what makes
this analysis possible. The shares describe pools that traded early (§12.4), not every launch.

**12.14 Optional secondary: PumpSwap closed-form reserve.** PumpSwap pools are constant-product with LP burned at
graduation, so the quote reserve follows from price: Q_t = sqrt(K · P_t) with one K for all graduates. K is fitted
and checked against `reserve_in_usd` at S for every PumpSwap pool in the cohort; if the median absolute error is
under 30%, this model is reported as a secondary for the PumpSwap stratum (k × V24 elsewhere). Pre-stated now; it
may be built after the pull. Not verified: 2025 pool parameters and how many pools were user-created with another K.

## 13. Amendment v2.3 — 9 Dec 2026 (deviation, before any backtest)

**Deviation: "k calibration sample contaminated by drained pools and sampled only at each bucket's youngest edge —
found by diagnostic before any backtest."** No backtest has been run and no strategy return has been computed or
viewed. The diagnostic re-ran the §11.2 / §12.5 megafilter queries (168 calls, 10 RPM) and looked only at pool
fields (age, `reserve_in_usd`, `volume_usd.h1/h6/h24`); details and the before/after table are in
notes/K_DIAGNOSTIC.md. Findings: (a) no code error: same field (`volume_usd.h24`, USD, rolling 24 h at query, =
volume since launch for pools < 24 h), no unit or join error; (b) 67% / 84% / 79% of the 0–6 h / 6–24 h / 24–48 h
samples are drained pools (reserve < $100 but 24 h volume from before the drain), so the median k is a drained-pool
ratio (6–24 h q50 = 6.4e-05) and the §11.2 rationale "k describes pools that are still trading" did not hold;
(c) `sort=pool_created_at_desc` with a 200-pool stop sampled each bucket only at its youngest edge (6–24 h: pools
aged 6.0–6.7 h; 2–7 d: 48–53 h; 30 d+: 720–820 h).

As-registered v2.2 values (q50 of reserve / 24 h volume; 7–30 d merged into 30 d+ by §12.5): 0–6 h 0.01756,
6–24 h 6.36e-05, 24–48 h 0.1734, 2–7 d 6.844, 7–30 d + 30 d+ (merged) see calibration_age.json → `sensitivity_v2_2`.

**13.1 Primary k (replaces the sampling of §11.2 / §12.5; buckets unchanged: 0–6 h, 6–24 h, 24–48 h, 2–7 d, 7–30 d,
30 d+).** Each bucket [lo, hi) is split into **12 equal-width age sub-ranges**. The open bucket 30 d+ is sampled over
[720 h, 888 h), i.e. up to 37 days, the last pool age for which the engine loads candles, so no fill is older. For each
sub-range: megafilter (`networks=solana`, `dexes` = all stratum ids, `pool_created_hour_min/max` = sub-range bounds,
`sort=pool_created_at_desc`), paging until **17 live pools** are found or **15 pages**; the first 17 live pools in API
order are kept. **Live** = in scope (§ stratum DEX + quote token), `reserve_in_usd` ≥ $100, (`volume_usd.h1` > 0 or
`volume_usd.h6` > 0) and `volume_usd.h24` > 0, all at query time. k = `reserve_in_usd` / `volume_usd.h24` per pool;
q25 / q50 / q75 over the bucket's pools. q50 is primary; q25 / q75 stay sensitivities (§11.2).

**13.2 Thin-bucket rule unchanged** (§12.5): fewer than 50 pools → merge with the next older bucket (quantiles on the
union, used for both); repeat while thin; a thin oldest bucket or group merges downward. Merges, per-bucket n, the
sampled age range and the pages used per sub-range are recorded in calibration_age.json and shown on the method page.

**13.3 Named sensitivity "k_v2_2".** The as-registered v2.2 calibration is kept unchanged in calibration_age.json
under `sensitivity_v2_2`. The report adds a waterfall variant `k_v2_2` for every rule at the headline size, on the
same pools as the primary (those executable at both lags under the primary k). The method page shows both k tables.

**13.4 Budget.** The v2.3 calibration is run once, at ≤ 10 RPM alongside the pull (pull ≤ 190 RPM, total ≤ 200),
with a hard cap of 3,000 calls (by design at most 6 × 12 × 15 = 1,080). Its calls and the diagnostic's 168 calls
count toward the 120k build-call cap of §12.2 and the 250k trading budget.

**13.5 Stopping count with the new k.** The pull running since 9 Dec 2026 ~04:10 UTC keeps the v2.2 k in memory for
its own stop check; it is not restarted for this amendment. k affects the pull only through N (§12.2); eligibility
and labels do not use k. N_v2.3 (provisional-D1 survivors whose R4 entry at $500 is executable at lag 0 and lag 1
under the v2.3 q50 k) is recomputed offline from cached candles (no prices or returns shown) at the first stage
boundary after the v2.3 calibration is complete, and at every later boundary. The stopping rule of §12.2 then uses
N_v2.3: the pull stops at the first such boundary with N_v2.3 ≥ 100 (or 1,400 windows / 120k build calls). If the
running process has already begun the next stage at that point, it is stopped, the incomplete stage's rows are
discarded and its windows are not counted as drawn (its calls are still counted). If the running process stopped on
its own v2.2 count before the v2.3 k existed, N_v2.3 is recounted at that boundary: if N_v2.3 ≥ 100 the stop stands;
otherwise labels taken at that S are discarded and the pull resumes, with S = end of the new last stage (§12.7).
Both counts are logged per stage (N_v2_2 as logged by the running process, N_v2_3 recounted).

**13.6 Known limits.** Within a sub-range the sample still comes from its youngest edge (newest first), bounded to
1/12 of the bucket width. The live filter means k describes pools still trading when queried; a fill in a pool that
has since been drained is not given a smaller k: the drain's loss enters through the price candles and the D1
labels, not through k. If a sub-range yields fewer than 17 live pools in 15 pages, the bucket is under-filled there
and the shortfall is reported.
