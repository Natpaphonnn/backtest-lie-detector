# Superteam Earn submission: copy-paste sheet (submit on 15 Dec; the listing has no date, the hackathon build window ends 15 Dec)

Listing: https://superteam.fun/earn/listing/long-tail-trading-and-financial-markets-with-coingecko-data
Checked on 10 Dec 2026: the public page lists what to submit, but the form fields only appear after
**Submit Now**, while signed in. The blocks below cover every requirement on the listing plus the usual Earn
fields (submission link, tweet link, anything else). Paste the block that matches each field. Fill the slots with
`scripts/fill_results.py --write` after deploy; `scripts/check_release.py` fails while any slot is open.

Copy from FABLE R8 section D1–D2 (10 Dec 2026), positioned around the checker. It assumes the B3 wording fixes
and the multi-trade CSV (both shipped 10 Dec).

## Track
Trading & Financial Markets (one project, one track).

## Title
Backtest Lie Detector

## Tagline
```
Not another backtester. A lie detector for the one you have.
```

## Two-sentence description
```
A pre-registered study of 22,612 Solana launch pools, dead ones included, shows a simple strategy winning on 33.6% of trades in pools still alive and 3.6% once the dead pools, modelled costs and a 1-hour delay are counted. Paste your own pools or trades and the checker flags the same problems: dead pools, and exits in hours when less than your trade size traded.
```

## Link to your submission (live app)
{{LIVE_APP_URL}}

## Public GitHub repo
{{REPO_URL}}

## Demo video (≤ 3 min, viewable by anyone with the link)
{{DEMO_VIDEO_URL}}

## Tweet / X post link (required)
{{X_POST_URL}}

## Project summary (275 characters)
```
Not another backtester: a lie detector for the one you have. A pre-registered study of 9,494 Solana launch-pool trades, dead pools included, shows the win rate falling from 33.6% to 3.6%. Paste your own pools and it flags exits in hours when less than your trade size traded.
```

## What's built
```
1. A study. 22,612 Solana pools launched April-June 2025, found by sampling random minutes of historical wSOL trades so dead pools are included; 117 still trade. In 9,494 pools a $500 buy two hours after launch was possible. Held 30 days, the trade made money in 33.6% of pools alive today (39 of 116), 10.2% of all pools, and 3.6% after modelled fees, price impact and a 1-hour delay. Rules, metrics and stopping rule were git-tagged on 9 Dec before the first run. Intervals are cluster-bootstrapped.
2. A finding nobody planned. After a pool is drained, a few dollars of trading can print a price millions of times the last real one, and a backtest that exits at the last print books it. 192 trades show a gross return above 100x; 189 are in dead pools; three were checked against Solana transactions. The pre-registered mean is shown unchanged and not used as the headline.
3. A tool. "Check your backtest" takes up to 50 pool addresses or a CSV of trades and flags pools dead today, entries and exits in hours that traded less than the trade size, and modelled fills near zero. It uses the study's rules and is labelled as a tool, not a study result.
4. Also: every simulated trade opens to its fill arithmetic; the cohort downloads as a CSV; a read-only wallet check; a method page with the full pre-registration and two labelled post-hoc checks.
Paper results on a historical sample. Not financial advice.
```

## How the CoinGecko API is used
```
All data is CoinGecko on-chain data (Analyst plan), about 120,000 calls.
- tokens/{wSOL}/trades/range: up to 600 trades in each of 800 random minutes of Q2 2025. This is how dead pools are found.
- pools/multi: creation time, DEX, current reserve.
- pools/{address}/ohlcv hour, day, minute: backtests, alive/dead labels, the checker's entry and exit hours.
- pools/megafilter: liquidity calibration by pool age, and the visibility test.
- wallets/{address}/trades: the wallet check.
The finding that shaped the design: a megafilter query for their launch hour returned 280 of 22,495 dead pools (1.2%) and 99 of 117 live ones. Megafilter is a discovery tool for live pools; the trades and candle endpoints still serve the dead ones, and that is what makes the study possible.
```

## How Solana is used
```
The subject is Solana DEX launch pools (PumpSwap, Raydium, Meteora, Orca), found through wrapped-SOL swaps. Each pool's on-chain creation time sets its decision time, and pool age drives the depth model. Three artefact trades were checked against their Solana transactions, linked on Solscan. The checker and the wallet check read any Solana pool or wallet. Everything is read-only: nothing is connected or signed.
```

## What's next
```
- Accept trade logs from common backtesting tools directly.
- Replace modelled depth with observed reserves where a history of reserves exists.
- Repeat the study on a second launch quarter to see whether the rates hold.
- Publish the checker's rules as a small Python package.
```

## Requirement checklist (from the listing)
- [ ] Live app link works signed out (DEPLOY.md B.7)
- [ ] Public GitHub repo
- [ ] Demo ≤ 3 min on YouTube / Loom / X, link-viewable (script: notes/DEMO_SCRIPT.md)
- [ ] README: setup, `.env.example`, "How the CoinGecko API is used", "How Solana is used", 4 screenshots
- [ ] "Data by CoinGecko API" attribution on every page and in the README
- [ ] No keys in the repo or its history (`scripts/prepush_check.sh`; history scan 10 Dec: 0 hits)
- [ ] X post tagging @coingecko_api and @superteam (notes/X_POST.md; required by the listing checklist; post it
  with the 1080×1080 video and paste its link above)

## REAL FORM FIELDS (seen signed in, 11 Dec 05:35 TH) — fill in this order
Modal title: "Long Tail Track Submission". Each track is submitted separately (Analytics needs its own form).
1. Link to Your Submission* ("most useful link", must be public) → LIVE APP URL (public app)
2. Tweet Link (optional, but use it) → X post URL
3. Public GitHub repository* → public repo URL
4. Demo video, up to 3 minutes (YouTube, Loom or X), viewable by anyone with the link* → clip URL
5. Project name and one-line pitch* → "Backtest Lie Detector — Not another backtester. A lie detector for the one you have." (+ FABLE D1 two-sentence description if the box allows)
6. What role does Coingecko API play in your project?* → FABLE D2 "How the CoinGecko API is used"
7. How does your project use Solana?* → FABLE D2 "How Solana is used"
8. Team members' X handles* → @natpaphon_nat
9. Any feedback on building with Coingecko API? (optional) → short constructive notes (e.g. pool_fee_percentage null for all 22,612 pools; megafilter is live-pool discovery, trades/range + OHLCV still serve dead pools; Analyst rate limits fine)
10. Anything Else? (optional) → FABLE D2 "What's built" (condensed) + links: Check your backtest page, prereg tags, verify_headline.py, note that the Analytics track has a separate entry. Add the line: "Voice-over is AI-generated (ElevenLabs voice library); script written for this project."
Checkbox "I confirm…" → Nat ticks himself. Submit → Nat presses himself.
