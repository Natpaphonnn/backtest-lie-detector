# Backtest Lie Detector

**Not another backtester. A lie detector for the one you have.**

A pre-registered study of 22,612 Solana launch pools measured three ways a backtest overstates itself and found a
fourth. Paste your own pools and the checker flags the same problems in your trades.

How much of your Solana backtest is real?

Take 22,612 Solana launch pools from spring 2025. In 9,494 of them a $500 buy two hours after launch was
possible. Hold each for a month. Test that only on the pools still alive today and **33.6% of trades make money** (1 in
3). Include the dead pools and **10.2%** do; add fees, price impact and a
1-hour delay and it is **3.6%** (1 in 28). 43.8% of the
positions were in a pool that stopped trading before the exit date, and a megafilter query for their launch hour
returns 1.2% of the dead pools, so a backtest built from it sees almost none of them.
The study was pre-registered and run once. Two later checks are labelled post-hoc. Rules were git-tagged on
9 Dec 2026, hours before the first backtest the same day (tags 03:03–05:15 UTC, first backtest 23:23 UTC). Tag
dates are git's own; the private repo's push history is the only outside record.

**Live app:** https://backtest-lie-detector.streamlit.app · **3-minute demo:** https://youtu.be/xEIZsD4l8h0 · Data by [CoinGecko API](https://www.coingecko.com/en/api/?utm_source=graveyard-backtester&utm_medium=referral)\
Voice-over is AI-generated (ElevenLabs voice library); script written for this project.

| | |
|---|---|
| ![Lie detector: share of winning trades after all three corrections](docs/screenshots/01_lie_detector.png) | ![Check your backtest: the demo with the exhibit row selected](docs/screenshots/02_check_backtest.png) |
| ![Trade explorer: the exhibit trade and its fill arithmetic](docs/screenshots/03_trade_explorer.png) | ![The graveyard: the whole cohort, alive or dead](docs/screenshots/04_graveyard.png) |

## What it shows

- **Check your backtest** (a tool, not part of the pre-registered study). Paste up to 50 Solana pool addresses or
  upload a CSV of up to 50 trades (`pool_address`, `entry_time`, `exit_time`, `size_usd`; several trades per pool
  are fine) and it flags hours where the data shows too little trading for the trade as entered: pools dead today
  (D1), no trade at entry, exits in an hour that traded less than the trade size (the study's post-hoc D3 rule),
  pools that stopped before the exit, and ~$0 modelled fills.
  It opens on a precomputed demo of 10 cohort pools. A check costs at most 3 calls per row plus 1, capped at
  160 per check, 600 per session and 5,000 per day for the whole app.
- **Share of trades that made money**, three ways: pools alive today; all pools before costs; all pools after
  fees, price impact and a 1-hour delay. Gaps have cluster-bootstrap CIs.
- **The fourth lie: last-print exits.** The run found a fourth correction nobody planned for: after a pool is
  drained, a trade of a few dollars can print a price millions of times the last real one, and a backtest that
  exits at the last print books it. Three of the 192 were checked against Solana transactions. The exhibit trade
  opens in the trade explorer.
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
| Pools in the cohort / still trading | 22,612 / 117 |
| Trades / in pools alive today | 9,494 / 116 |
| Share of trades that made money: alive today · all, before costs · all, after costs and 1 h delay | 33.6% · 10.2% · 3.6% |
| Gap, alive today vs all, before costs (95% CI) | +23.5 pp [+14.9, +32.5] |
| Median trade, all pools, before costs | −82% |
| Positions in a pool that stopped trading before exit (pre-registered fallback, §10.7) | 43.8% |
| Trades with a gross return above 100× / of them in dead pools | 192 / 189 |
| Dead / live pools a megafilter query for their launch hour returns today | 1.2% / 84.6% |
| Trades too large for the modelled pool depth at $500 | 9.1% |

The pre-registered primary metric was the mean return. It is dominated by the last-print exits above, so it is
shown in the app in full but not quoted here as a return (post-hoc entry D3 in the pre-registration log, written after the results were seen).

**Post-hoc, not pre-registered (D3, tag `posthoc-v1`, run once).** If an exit only counts on a candle where at
least $500 traded, 91.5% of positions can never be sold, and the share of trades that made
money, all pools after all three corrections, is between 1.2% (stranded = total loss) and
5.5% (stranded sold at the last tradable close).

**Post-hoc upper bound (D4, computed after the results were seen).** With zero price impact on both entry and exit,
the all-pool win rate after all three corrections is 11.6% (about 1 in 9), still 22 pts below the 33.6% survivor-only
backtest. The bound buys and sells any size at the printed price, dust prints included. Estimates of exit depth from
data we have give about 3.7%.

## What goes beyond the recipe

A backtester with dead pools included is one of the organisers' example ideas. This entry adds:

1. **Three corrections and a fragility check, not one.** Survivorship, costs (pool fee + constant-product price
   impact at your trade size), a 1-hour execution delay, and a fragility check that removes the best trades. The waterfall shows each one's
   share, with order-dependence whiskers and a Shapley table.
2. **Pre-registration.** Universe, rules, parameters, cost model, metrics, stopping rule and waterfall order were
   written and git-tagged before the first backtest (`prereg-v1` … `prereg-v2.3`); every change is logged with its
   reason in `notes/prereg.md`. The app shows the tag hashes.
3. **Uncertainty shown, not hidden.** Paired, stratified cluster-bootstrap CIs (2,000 resamples); anything with
   fewer than 30 survivors says "not estimable" with the reason; gaps under 100 are labelled "indicative".
4. **Click-through fills.** Every trade opens to the arithmetic behind its entry and exit.
5. **One deviation written after the results, in the open.** The post-hoc entry §9 D3 in the pre-registration log records the last-print artefact, the
   headline switch to the pre-registered fallback and secondary metric, and the single post-hoc rule.
6. **A win-rate table** to compare with your own survivor-only backtest, plus the cohort as a CSV.

## How the CoinGecko API is used

All market data comes from CoinGecko's on-chain (GeckoTerminal) endpoints on the Analyst plan. Endpoints were
checked against the docs on 9 Dec 2026 (`notes/endpoints.md`).

| Purpose | Endpoint |
|---|---|
| Find launch pools without filtering on survival: up to 600 wSOL trades in each of 800 random minutes of Q2 2025 | `/onchain/networks/solana/tokens/{wSOL}/trades/range` |
| Pool metadata and current state (creation time, DEX, reserve, fee) | `/onchain/networks/solana/pools/multi/{addresses}` |
| Price and volume history: hourly (backtests), daily (alive/dead), minute (early activity) | `/onchain/networks/solana/pools/{address}/ohlcv/{hour,day,minute}` |
| Liquidity calibration by pool age; "would a live-pool search have found this pool?" | `/onchain/pools/megafilter` |
| Wallet check | `/onchain/networks/solana/wallets/{address}/trades` |
| Check your backtest: current state, alive rule, entry and exit hours | `pools/multi`, `ohlcv/day` (31 rows), `ohlcv/hour` (30 rows) |

The finding that shaped the design: of 22,495 cohort pools that no longer trade, a megafilter
query for their launch hour returned 280 (1.2%); of
117 that still trade, it returned 99 (queried
2026-12-09). Megafilter is a discovery tool for live pools. CoinGecko's trades and OHLCV endpoints
still serve the dead pools, and that is what makes a graveyard backtest possible.

Calls are rate-limited to ≤ 200 per minute with retry/backoff, cached as parquet with a manifest, and the API key
is read only from the environment (`COINGECKO_API_KEY`) or Streamlit secrets. Total calls used: 120,475 for the cohort, labels and candles (plus about 2,800 for probes).

## How Solana is used

- The cohort is Solana DEX pools (PumpSwap, Raydium, Meteora, Orca) launched April–June 2025, found through
  wrapped-SOL swaps, so it is wSOL-quoted in practice.
- Pool age and modelled quote-side depth drive the cost model (the fee is a flat 0.25%: CoinGecko returned no pool
  fee for any pool); a pool's decision time is set from its on-chain creation time.
- The wallet check reads a Solana wallet's recent swaps and checks each pool's current activity. Read-only:
  nothing is connected or signed. Pools and wallets link to Solscan.

## Setup

Python 3.12 (`.python-version`). Tested on Python 3.12, macOS locally and Linux on Streamlit Community Cloud.

```bash
git clone https://github.com/Natpaphonnn/backtest-lie-detector.git && cd backtest-lie-detector
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env          # then put your CoinGecko Analyst key after COINGECKO_API_KEY=
pytest -q                     # all tests run offline, on synthetic data and the committed results
streamlit run streamlit_app.py
```

`pytest -q` prints `156 passed, 1 deselected`. The deselected test is the release check (`pytest -m release`); it
fails until the live-app, demo, repo and X-post links are filled in.

**Check the headline in a second, without a key.** The study itself cannot be re-run from the repo (raw candles
are not redistributed, and a rebuild needs an Analyst key and about 120,000 calls), but the three headline rates can
be recounted from the committed per-trade file:

```
$ python scripts/verify_headline.py
Pools alive today, before costs                              39 of   116 =  33.6%   matches fourth_lie.json (33.6%)
All pools, before costs                                     965 of 9,494 =  10.2%   matches fourth_lie.json (10.2%)
All pools, after fees, price impact and a 1-hour delay      341 of 9,494 =   3.6%   matches fourth_lie.json (3.6%)
OK: all three reproduce exactly.
```

The app reads only the committed aggregates in `data/results/` and runs without a key; the key is needed only for the
live tools (Check your backtest, live candles in the trade explorer, the wallet check). To rebuild from the API:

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

## Reproducibility

- **Pre-registration tags.** `prereg-v1` (f0401c6), `prereg-v2` (4ffdc84), `prereg-v2.1` (44b9b96), `prereg-v2.2`
  (fc22416) and `prereg-v2.3` (78b1a82) mark the decisions in `notes/prereg.md`. The one pre-registered backtest
  ran at commit 7972fd9 (`data/results/run_meta.json`). `git log --date=iso` shows that every tag precedes it.
- **Rebuild.** `scripts/run_backtests.py` reads the CoinGecko cache built by `scripts/staged_pull.py` (needs an
  Analyst key; raw candles are never committed). It refuses to run unless HEAD contains the newest prereg tag. The
  post-hoc rule is tagged `posthoc-v1` (3690e8f) and was run once with `scripts/run_posthoc.py`, which refuses a second
  run. The post-hoc D4 diagnostics are tagged `posthoc-d4` (9f1ff35); `scripts/posthoc_d4.py` reads the cache only.
- **One history rewrite before publication (10 Dec 2026).** The development repository is private. Before
  publishing it here, one file was removed from one commit:
  - **What:** `data/results/trades_public.parquet` as committed in the first-results commit (private hash 442d8e7,
    here 2689742). It was a 12.4 MB per-trade table for every rule and size, above the project's own 5 MB limit for
    committed files.
  - **What stayed:** the next commit (bd58585) adds the 2 MB headline-only version, as it did in the private
    repository. Every other file in every commit is unchanged. The aggregate results from that run (`grid`,
    `waterfall`, `headline.json`, …) are untouched.
  - **Effect on hashes:** commits up to and including 7972fd9 keep their hashes, so all prereg tags and the run
    commit are the originals. Commits from 442d8e7 on have new hashes; `posthoc-v1` and `posthoc-d4` point at the
    rewritten commits (identical trees) and keep their original tag dates.
  - **Old hash → new hash:** 442d8e7 → 2689742, 34325e0 → bd58585, 6bc3126 → 3690e8f (`posthoc-v1`),
    63fbc1b → c56f407, 9d31772 → 9f1ff35 (`posthoc-d4`). `notes/prereg.md`, `data/results/headline.json` and
    `data/results/headline_posthoc.json` cite the private hashes.
- **Internal working notes** (status log, deploy and cut-over checklists, submission form, post drafts and demo
  script) are removed from the published tree. They remain in the older commits of this history. The rewrite and the
  removal are done by `scripts/build_public_tree.sh`, which checks the hash mapping above before it commits.

## Built from 1 Dec 2026

All code in this repository was written during the hackathon (first commit 9 Dec 2026; the hackathon opened
1 Dec 2026). The commit history and the tagged pre-registration show the order in which things were decided.

## Prior work and what is new

The methods were informed by the author's earlier competition work: the Quantiacs futures contests (lessons on
live-versus-backtest gaps and execution delay) and CrunchDAO's Synth forecasting challenge (bootstrap and scoring
discipline). No code from those projects was copied or imported; everything here was written from 1 Dec 2026.
What is new: a Solana launch cohort with dead pools included, built from historical trades, the correction waterfall with
order-robust attribution, and a pre-registered, cluster-bootstrapped evaluation.

## AI assistance

This project was built with AI assistance. Claude Code (Anthropic) wrote most of the code and tests under the
author's direction, and Claude was used for design and methods review rounds. The author set the question, made
the decisions recorded in the pre-registration, checked the results and is responsible for the submission.

The author also submitted a separate, unrelated entry in the Analytics track.

## Licence

The code is MIT-licensed (`LICENSE`). The data is CoinGecko's: market and on-chain data come from the CoinGecko API
and are not covered or relicensed by this licence; `data/results/` holds only derived aggregates.

---
Data by [CoinGecko API](https://www.coingecko.com/en/api/?utm_source=graveyard-backtester&utm_medium=referral).
