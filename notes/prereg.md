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
