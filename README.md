# Backtest Lie Detector

**How much of your Solana backtest is real?**

A simple "hold for 30 days" backtest on Solana launch pools that are still alive today returns
**{{RESULT_NAIVE_R4}} per trade**. Add back the pools that died, pay fees and price impact, and trade one hour late,
and the same rule returns **{{RESULT_HONEST_R4}}** (95% CI {{RESULT_HONEST_R4_CI}}). This app shows where the
difference goes, one switch at a time, on a pre-registered cohort of {{RESULT_COHORT_N}} Solana pools from Q2 2025,
{{RESULT_DEAD_SHARE}} of which no longer trade.

**Live app:** {{LIVE_APP_URL}} · **3-minute demo:** {{DEMO_VIDEO_URL}} · Data by [CoinGecko API](https://www.coingecko.com/en/api/?utm_source=graveyard-backtester&utm_medium=referral)

| | |
|---|---|
| ![Lie detector waterfall](docs/screenshots/01_lie_detector.png) | ![Survivors vs everyone](docs/screenshots/02_survivorship.png) |
| ![Trade explorer: fill math](docs/screenshots/03_trade_explorer.png) | ![The graveyard](docs/screenshots/04_graveyard.png) |

## What it shows

- **The waterfall.** Naive (survivors only, no costs, on time) → + dead pools → + fees & slippage → + 1 h late =
  honest. Each bar has a whisker for how much it depends on the order the corrections are applied, and a Shapley
  table splits the gap fairly between the three. Two grey bars show how much of the honest number is just the
  best few trades (top-5 and top 1% removed).
- **Survivors vs everyone.** For four rules (launch momentum, volume breakout, dip buy, hold) and four trade sizes,
  gross and net, with mean, median and hit-rate gaps and cluster-bootstrap CIs.
- **The haircut table.** If your own backtest used survivors only, no costs and instant fills, subtract this.
- **Trade explorer.** Every simulated trade opens to its fill maths: pool age, modelled depth, fee, price impact.
- **The graveyard.** The full cohort with alive/dead status, downloadable (addresses and labels only).
- **Wallet check.** Paste a Solana wallet: which of its recent swaps were in pools that have since gone quiet.

Headline results (filled in from `data/results/` after the pre-registered run):

| | Value |
|---|---|
| Pools in the cohort / still trading | {{RESULT_COHORT_N}} / {{RESULT_ALIVE_N}} |
| R4 hold, $ {{RESULT_HEADLINE_SIZE}}: naive → honest | {{RESULT_NAIVE_R4}} → {{RESULT_HONEST_R4}} |
| Largest single correction (Shapley share) | {{RESULT_TOP_CORRECTION}} |
| Honest without the top-5 trades | {{RESULT_HONEST_NO_TOP5}} |
| Dead pools a megafilter query for their launch hour returns today | {{RESULT_MEGAFILTER_DEAD_SHARE}} |
| Trades too large for the modelled pool depth at $500 | {{RESULT_NOT_EXECUTABLE_500}} |

## What goes beyond the recipe

A survivorship-free backtester is one of the organisers' example ideas. This entry adds:

1. **Four switches, not one.** Survivorship, costs (pool fee + constant-product price impact at your trade size),
   a 1-hour execution delay, and a fragility check that removes the best trades. The waterfall shows each one's
   share, with order-dependence whiskers and a Shapley table.
2. **Pre-registration.** Universe, rules, parameters, cost model, metrics, stopping rule and waterfall order were
   written and git-tagged before the first backtest (`prereg-v1` … `prereg-v2.3`); every change is logged with its
   reason in `notes/prereg.md`. The app shows the tag hashes.
3. **Honest uncertainty.** Paired, stratified cluster-bootstrap CIs (2,000 resamples); anything with fewer than 30
   trades says "not estimable"; mean gaps under 100 are labelled "indicative"; median and hit-rate gaps sit beside
   the mean.
4. **Click-through fills.** Every trade opens to the arithmetic behind its entry and exit.
5. **A haircut table** you can apply to your own survivor-only backtest, plus the cohort as a CSV.

## How the CoinGecko API is used

All market data comes from CoinGecko's on-chain (GeckoTerminal) endpoints on the Analyst plan. Endpoints were
checked against the docs on 9 Dec 2026 (`notes/endpoints.md`).

| Purpose | Endpoint |
|---|---|
| Find launch pools without survivor bias: every wSOL trade in random minutes of Q2 2025 | `/onchain/networks/solana/tokens/{wSOL}/trades/range` |
| Pool metadata and current state (creation time, DEX, reserve, fee) | `/onchain/networks/solana/pools/multi/{addresses}` |
| Price and volume history: hourly (backtests), daily (alive/dead), minute (early activity) | `/onchain/networks/solana/pools/{address}/ohlcv/{hour,day,minute}` |
| Liquidity calibration by pool age; "would a default pull have found this pool?" | `/onchain/pools/megafilter` |
| SOL/USD reference pool for SOL-relative returns | `/onchain/networks/solana/tokens/{wSOL}/pools` |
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
- Pool age, DEX fee tier and quote-side depth drive the cost model; a pool's decision time is set from its
  on-chain creation time.
- Returns are also shown relative to SOL (from the deepest SOL/USDC pool), so a SOL rally is not counted as edge.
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
  inverse-probability-weighted version and a split by early volume are shown as checks.
- **The alive rule was revised once** before any backtest, after a data check showed bots keep abandoned pools
  "trading" with dust swaps. Results under the original rule and under $100 / $10k thresholds are shown.
- Fees are today's pool fees; a flat 0.25% rerun is shown. Hourly candles hide intrabar moves; MEV is not
  modelled. CIs are conditional on one launch quarter.
- Paper results on a historical cohort. Not financial advice.

## Built from 1 Dec 2026

All code in this repository was written during the hackathon (first commit 9 Dec 2026; the hackathon opened
1 Dec 2026). The commit history and the tagged pre-registration show the order in which things were decided.

## Prior work and what is new

The methods were informed by the author's earlier competition work: the Quantiacs futures contests (lessons on
live-versus-backtest gaps and execution delay) and CrunchDAO's Synth forecasting challenge (bootstrap and scoring
discipline). No code from those projects was copied or imported; everything here was written from 1 Dec 2026.
What is new: a survivorship-free Solana launch cohort built from historical trades, the four-switch waterfall with
order-robust attribution, and a pre-registered, cluster-bootstrapped evaluation.

## AI assistance

This project was built with AI assistance. Claude Code (Anthropic) wrote most of the code and tests under the
author's direction, and Claude was used for design and methods review rounds. The author set the question, made
the decisions recorded in the pre-registration, checked the results and is responsible for the submission.

The author also submitted a separate, unrelated entry in the Analytics track.

---
Data by [CoinGecko API](https://www.coingecko.com/en/api/?utm_source=graveyard-backtester&utm_medium=referral).
