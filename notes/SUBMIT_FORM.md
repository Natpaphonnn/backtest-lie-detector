# Superteam Earn submission: copy-paste sheet (submit on 15 Dec; the listing has no date, the hackathon build window ends 15 Dec)

Listing: https://superteam.fun/earn/listing/long-tail-trading-and-financial-markets-with-coingecko-data
Checked on 10 Dec 2026: the public page lists what to submit, but the form fields only appear after
**Submit Now**, while signed in. The blocks below cover every requirement on the listing plus the usual Earn
fields (submission link, tweet link, anything else). Paste the block that matches each field. Fill the slots with
`scripts/fill_results.py --write` after deploy; `scripts/check_release.py` fails while any slot is open.

## Track
Trading & Financial Markets (one project, one track).

## Title
Backtest Lie Detector

## Tagline (one line)
How much of your Solana backtest is real? A pre-registered, survivorship-free test on 22,612 launch pools.

## Link to your submission (live app)
{{LIVE_APP_URL}}

## Public GitHub repo
{{REPO_URL}}

## Demo video (≤ 3 min, viewable by anyone with the link)
{{DEMO_VIDEO_URL}}

## Tweet / X post link (required)
{{X_POST_URL}}

## Description (short, about 100 words)
Most Solana memecoin backtests only see pools that are still alive. Backtest Lie Detector samples Solana pools
launched in Q2 2025 from CoinGecko's historical on-chain trades, dead pools included: 22,612 pools, 117 still trading.
The rule "buy 2 hours after launch, hold 30 days, $500" wins on 33.6% of trades in pools alive today, 10.2% in
all pools, and 3.6% after modelled fees, price impact and a 1-hour delay. 43.8% of positions sat in a pool that stopped
trading before the exit. A live-pool search (megafilter) today lists 1.2% of the dead pools. Everything was pre-registered
and run once, and every trade opens to its fill arithmetic.

## Description (long, for "Anything else" or a description field)
**Problem.** A backtest on pools that are alive today answers the wrong question. The dead pools are invisible to
a default pool query: a megafilter query for their launch hour returns 1.2% of them, against 84.6% of the live
ones.

**What it does.** It samples random minutes of Q2 2025 wSOL trades through CoinGecko's historical trades endpoint,
resolves every pool it meets, and labels each one alive or dead today. It then runs four simple rules at four trade
sizes and shows how much of the result survives three corrections:
- the dead pools;
- fees and constant-product price impact at your size;
- a 1-hour delay.

**What it found** (R4: buy 2 h after launch, hold 30 days, $500; n = 9,494 trades):
- Share of trades that made money: 33.6% in pools alive today, 10.2% in all pools before costs, 3.6% after costs
  and the delay.
- The median trade before costs: −82%. 43.8% of positions were in a pool that stopped trading before the exit.
- A fourth lie the run exposed: after a pool is drained, a few dollars of trading can print a price millions of
  times the last real one, and a naive exit sells at it. 192 trades show a gross return above 100×; 189 are in
  dead pools. Three were checked on chain. The pre-registered mean is shown unchanged and labelled for what it is.
- Post-hoc, marked as such: if an exit only counts on a candle where at least $500 traded, 91.5% of positions can
  never be sold. Upper bound (D4): with zero price impact on both entry and exit, the all-pool win rate is 11.6%
  (about 1 in 9), still 22 pts below the 33.6% survivor-only backtest.

**Why the numbers can be trusted.**
- The universe, rules, cost model, metrics and stopping rule were git-tagged before the first backtest, and every
  deviation is logged with its date.
- Paired, stratified cluster-bootstrap CIs; "not estimable" below 30 survivors.
- One run, no tuning.

**CoinGecko API use.** On-chain endpoints: token trades by time range (cohort discovery), pools/multi (metadata and
current state), pool OHLCV hour/day/minute (backtests and alive/dead labels), megafilter (liquidity calibration and
the visibility test), wallet trades (wallet check), pool trades by time range (the on-chain artefact check).

**Solana use.**
- A Solana DEX launch cohort (PumpSwap, Raydium, Meteora, Orca).
- Pool-age-dependent depth model.
- A read-only wallet check of which recent swaps were in pools that have since gone quiet.
- Solscan links for pools and the printing transactions.

**Built during the hackathon.** All code is new: first commit 9 Dec 2026, build window from 1 Dec. AI assistance
(Claude) is disclosed in the README.

## Requirement checklist (from the listing)
- [ ] Live app link works signed out (DEPLOY.md B.7)
- [ ] Public GitHub repo
- [ ] Demo ≤ 3 min on YouTube / Loom / X, link-viewable (script: notes/DEMO_SCRIPT.md)
- [ ] README: setup, `.env.example`, "How the CoinGecko API is used", "How Solana is used", 4 screenshots
- [ ] "Data by CoinGecko API" attribution on every page and in the README
- [ ] No keys in the repo or its history (`scripts/prepush_check.sh`; history scan 10 Dec: 0 hits)
- [ ] X post tagging @coingecko_api and @superteam (notes/X_POST.md; required by the listing checklist; post it
  with the 1080×1080 video and paste its link above)
