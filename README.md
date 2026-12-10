# Backtest Lie Detector

**How much of your Solana backtest is real?**

Take {{RESULT_N_TRADES}} Solana launch pools from spring 2025. Buy each one two hours after launch and hold for a
month. Test that only on the pools still alive today and **{{RESULT_WIN_ALIVE}} of trades make money** (1 in
{{RESULT_ONE_IN_ALIVE}}). Include the dead pools and **{{RESULT_WIN_ALL_GROSS}}** do; add fees, price impact and a
1-hour delay and it is **{{RESULT_WIN_ALL_NET}}** (1 in {{RESULT_ONE_IN_NET}}). {{RESULT_STOPPED_SHARE}} of the
positions were in a pool that stopped trading before the exit date, and a default pool query today returns
{{RESULT_MEGAFILTER_DEAD_SHARE}} of the dead pools, so a backtest built from that query never sees them.
Pre-registered and run once on a sample of {{RESULT_COHORT_N}} Solana pools launched in Q2 2025, dead ones included.

**Live app:** {{LIVE_APP_URL}} · **3-minute demo:** {{DEMO_VIDEO_URL}} · Data by [CoinGecko API](https://www.coingecko.com/en/api/?utm_source=graveyard-backtester&utm_medium=referral)

| | |
|---|---|
| ![Lie detector: share of winning trades](docs/screenshots/01_lie_detector.png) | ![Survivors vs everyone](docs/screenshots/02_survivorship.png) |
| ![Trade explorer: fill math](docs/screenshots/03_trade_explorer.png) | ![The graveyard](docs/screenshots/04_graveyard.png) |

## What it shows

- **Share of trades that made money**, three ways: pools alive today; all pools before costs; all pools after
  fees, price impact and a 1-hour delay. Gaps have cluster-bootstrap CIs.
- **The fourth lie: last-print exits.** The run found a fourth correction nobody planned for: after a pool is
  drained, a trade of a few dollars can print a price millions of times the last real one, and a backtest that
  exits at the last print books it. The exhibit trade opens in the trade explorer.
- **The mean, exactly as pre-registered.** The four-step waterfall (naive → + dead pools → + fees & slippage →
  + 1 h late) with Shapley shares, on a log axis, shown unchanged and labelled as dominated by those prints.
- **Survivors vs everyone.** Four rules (launch momentum, volume breakout, dip buy, hold) and four trade sizes,
  with share-winning and median gaps and CIs; `win_rate_table.csv` to compare with your own survivor-only test.
- **Trade explorer.** Every simulated trade opens to its fill maths: pool age, modelled depth, fee, price impact.
- **The graveyard.** The full cohort with alive/dead status, downloadable (addresses and labels only).
- **Wallet check.** Paste a Solana wallet: which of its recent swaps were in pools that have since gone quiet.

Headline results (R4: buy 2 h after launch, hold 30 days, $500; pre-registered, run once):

| | Value |
|---|---|
| Pools in the cohort / still trading | {{RESULT_COHORT_N}} / {{RESULT_ALIVE_N}} |
| Trades / in pools alive today | {{RESULT_N_TRADES}} / {{RESULT_N_TRADES_ALIVE}} |
| Share of trades that made money: alive today · all, before costs · all, after costs and 1 h delay | {{RESULT_WIN_ALIVE}} · {{RESULT_WIN_ALL_GROSS}} · {{RESULT_WIN_ALL_NET}} |
| Gap, alive today vs all, before costs (95% CI) | {{RESULT_GAP_GROSS}} |
| Median trade, all pools, before costs | {{RESULT_MEDIAN_ALL_GROSS}} |
| Positions in a pool that stopped trading before exit (pre-registered fallback, §10.7) | {{RESULT_STOPPED_SHARE}} |
| Trades with a gross return above 100× / of them in dead pools | {{RESULT_ARTEFACT_N}} / {{RESULT_ARTEFACT_DEAD}} |
| Dead / live pools a megafilter query for their launch hour returns today | {{RESULT_MEGAFILTER_DEAD_SHARE}} / {{RESULT_MEGAFILTER_ALIVE_SHARE}} |
| Trades too large for the modelled pool depth at $500 | {{RESULT_NOT_EXECUTABLE_500}} |

The pre-registered primary metric was the mean return. It is dominated by the last-print exits above, so it is
shown in the app in full but not quoted here as a return (prereg D3, written after the results were seen).

**Post-hoc, not pre-registered (D3, tag `posthoc-v1`, run once).** If an exit only counts on a candle where at
least $500 traded, {{RESULT_POSTHOC_STRANDED}} of positions can never be sold, and the share of trades that made
money, all pools after all three corrections, is between {{RESULT_POSTHOC_WIN_LOW}} (stranded = total loss) and
{{RESULT_POSTHOC_WIN_HIGH}} (stranded sold at the last tradable close).

**Post-hoc upper bound (D4, computed after the results were seen).** With zero price impact on both entry and exit,
the all-pool win rate after all three corrections is 11.6% (about 1 in 9), still 22 pts below the 33.6% survivor-only
backtest. The bound buys and sells any size at the printed price, dust prints included. Estimates of exit depth from
data we have give about 3.7%.

## What goes beyond the recipe

A survivorship-free backtester is one of the organisers' example ideas. This entry adds:

1. **Three corrections and a fragility check, not one.** Survivorship, costs (pool fee + constant-product price
   impact at your trade size), a 1-hour execution delay, and a fragility check that removes the best trades. The waterfall shows each one's
   share, with order-dependence whiskers and a Shapley table.
2. **Pre-registration.** Universe, rules, parameters, cost model, metrics, stopping rule and waterfall order were
   written and git-tagged before the first backtest (`prereg-v1` … `prereg-v2.3`); every change is logged with its
   reason in `notes/prereg.md`. The app shows the tag hashes.
3. **Uncertainty shown, not hidden.** Paired, stratified cluster-bootstrap CIs (2,000 resamples); anything with
   fewer than 30 survivors says "not estimable" with the reason; gaps under 100 are labelled "indicative".
4. **Click-through fills.** Every trade opens to the arithmetic behind its entry and exit.
5. **One deviation written after the results, in the open.** Prereg §9 D3 records the last-print artefact, the
   headline switch to the pre-registered fallback and secondary metric, and the single post-hoc rule.
6. **A win-rate table** to compare with your own survivor-only backtest, plus the cohort as a CSV.

## How the CoinGecko API is used

All market data comes from CoinGecko's on-chain (GeckoTerminal) endpoints on the Analyst plan. Endpoints were
checked against the docs on 9 Dec 2026 (`notes/endpoints.md`).

| Purpose | Endpoint |
|---|---|
| Find launch pools without survivor bias: up to 600 wSOL trades in each of 800 random minutes of Q2 2025 | `/onchain/networks/solana/tokens/{wSOL}/trades/range` |
| Pool metadata and current state (creation time, DEX, reserve, fee) | `/onchain/networks/solana/pools/multi/{addresses}` |
| Price and volume history: hourly (backtests), daily (alive/dead), minute (early activity) | `/onchain/networks/solana/pools/{address}/ohlcv/{hour,day,minute}` |
| Liquidity calibration by pool age; "would a default pull have found this pool?" | `/onchain/pools/megafilter` |
| Wallet check | `/onchain/networks/solana/wallets/{address}/trades` |

The finding that shaped the design: of {{RESULT_MEGAFILTER_DEAD_N}} cohort pools that no longer trade, a megafilter
query for their launch hour returned {{RESULT_MEGAFILTER_DEAD_K}} ({{RESULT_MEGAFILTER_DEAD_SHARE}}); of
{{RESULT_MEGAFILTER_ALIVE_N}} that still trade, it returned {{RESULT_MEGAFILTER_ALIVE_K}} (queried
{{RESULT_SNAPSHOT_DATE}}). Megafilter is a discovery tool for live pools. CoinGecko's trades and OHLCV endpoints
still hold the dead pools' full history, and that is what makes a graveyard backtest possible.

Calls are rate-limited to ≤ 200 per minute with retry/backoff, cached as parquet with a manifest, and the API key
is read only from the environment (`COINGECKO_API_KEY`) or Streamlit secrets. Total calls used: {{RESULT_API_CALLS}}.

## How Solana is used

- The cohort is Solana DEX pools (PumpSwap, Raydium, Meteora, Orca) launched April–June 2025, found through
  wrapped-SOL swaps, so it is wSOL-quoted in practice.
- Pool age and modelled quote-side depth drive the cost model (the fee is a flat 0.25%: CoinGecko returned no pool
  fee for any pool); a pool's decision time is set from its on-chain creation time.
- The wallet check reads a Solana wallet's recent swaps and checks each pool's current activity. Read-only:
  nothing is connected or signed. Pools and wallets link to Solscan.

## Setup

Python 3.12.

```bash
git clone <this repo> && cd CoinGecko-LongTail
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # then put your CoinGecko Analyst key after COINGECKO_API_KEY=
pytest -q                     # all tests run offline on synthetic data
streamlit run streamlit_app.py
```

The app reads only the committed aggregates in `data/results/` and runs without a key; the key is needed only
for live candles in the trade explorer and the wallet check. To rebuild everything from the API:

```bash
python scripts/staged_pull.py      # cohort, labels, calibration (resumable; ≤ 200 RPM)
python scripts/run_backtests.py    # refuses to run unless HEAD contains the newest prereg tag
```

Raw candles stay in the git-ignored cache (`data/cache/`); only derived aggregates are committed.

## Limitations

- **Liquidity is modelled, not observed.** Historical reserves for 2025 pools are not available, so depth is
  estimated as k × trailing-24h volume, with k calibrated on today's pools of the same age. This likely
  understates losses in rugs and overstates price impact on concentrated-liquidity pools.
- **Who gets sampled.** Pools are found through trades before their first decision time, so busier pools are more
  likely to be included. The cohort means "young pools as a trader meets them on the tape", not every launch. An
  inverse-probability-weighted version (indicative only: it assumes whole minutes were read) and a split by early
  volume are shown as checks.
- **The alive rule was revised once** before any backtest, after a data check showed bots keep abandoned pools
  "trading" with dust swaps. Results under the original rule and under $100 / $10k thresholds are shown.
- **Fees.** CoinGecko returned no pool fee for any of the 22,612 pools, so every swap is charged a flat 0.25% plus
  a $0.05 network fee. Real fees in 2025 varied by DEX and are not known here. A fee of 1% instead of 0.25% would
  move a round trip by about 1.5 points, small beside the losses shown.
- **Truncated windows.** Every one of the 800 sampled minutes held more wSOL trades than the 600 we read. Which
  600 the API returns is not documented. The cohort is therefore pools that appear in that slice, and inclusion
  probabilities are approximate.
- **Last-print exits.** A position in a pool that stops trading is exited at the last printed price, which after
  a drain can be absurd. This dominates the mean; the share of winning trades and the median are barely affected.
- Hourly candles hide intrabar moves; MEV is not modelled. CIs are conditional on one launch quarter.
- Paper results on a historical cohort. Not financial advice.

## Built from 1 Dec 2026

All code in this repository was written during the hackathon (first commit 9 Dec 2026; the hackathon opened
1 Dec 2026). The commit history and the tagged pre-registration show the order in which things were decided.

## Prior work and what is new

The methods were informed by the author's earlier competition work: the Quantiacs futures contests (lessons on
live-versus-backtest gaps and execution delay) and CrunchDAO's Synth forecasting challenge (bootstrap and scoring
discipline). No code from those projects was copied or imported; everything here was written from 1 Dec 2026.
What is new: a survivorship-free Solana launch cohort built from historical trades, the correction waterfall with
order-robust attribution, and a pre-registered, cluster-bootstrapped evaluation.

## AI assistance

This project was built with AI assistance. Claude Code (Anthropic) wrote most of the code and tests under the
author's direction, and Claude was used for design and methods review rounds. The author set the question, made
the decisions recorded in the pre-registration, checked the results and is responsible for the submission.

The author also submitted a separate, unrelated entry in the Analytics track.

---
Data by [CoinGecko API](https://www.coingecko.com/en/api/?utm_source=graveyard-backtester&utm_medium=referral).
