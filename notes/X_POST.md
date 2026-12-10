# X post drafts (post on 15 Dec after deploy; fill every slot, then run scripts/check_release.py)

## Single post
How much of your Solana backtest is real?

Buy 9,494 spring-2025 launch pools 2 h after launch, hold a month.
Pools still alive today: 33.6% of trades make money.
All pools, after fees, price impact and a 1 h delay: 3.6%. One in 28.

Backtest Lie Detector, pre-registered, built on @coingecko_api on-chain data for @superteam Long Tail.
{{LIVE_APP_URL}}

## Thread (4 posts)

**1/4**
Most memecoin backtests only see pools that are still alive. I sampled 22,612 Solana pools launched in
Q2 2025, dead ones included; 117 still trade.
Share of trades that made money: 33.6% (alive today) → 10.2% (all pools) →
3.6% (all pools, modelled costs, 1 h late).
@coingecko_api @superteam
{{LIVE_APP_URL}}

**2/4**
43.8% of positions sat in a pool that stopped trading before the exit date.
The median trade, before any costs: −82%.
Upper bound, zero price impact on both entry and exit: 11.6%, about 1 in 9 (post-hoc, D4).

**3/4**
The fourth lie: after a pool is drained, a few dollars of trading can print a price millions of times the last real one, and
a backtest that exits at the last print books it. 192 trades show a gross return above 100×; the
three we checked on chain were dust prints. The pre-registered
mean is shown unchanged in the app, labelled for what it is.

**4/4**
The graveyard is findable because @coingecko_api keeps dead pools' trades and candles; a megafilter query for their
launch hour returns 1.2% of them today. Pre-registered, run once, CIs cluster-bootstrapped.
Code: {{REPO_URL}} · Demo: {{DEMO_VIDEO_URL}}
Paper results, not advice.
