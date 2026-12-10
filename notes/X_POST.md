# X post drafts (post on 15 Dec after deploy; fill every slot, then run scripts/check_release.py)

## Single post
How much of your Solana backtest is real?

Buy {{RESULT_N_TRADES}} spring-2025 launch pools 2 h after launch, hold a month.
Pools still alive today: {{RESULT_WIN_ALIVE}} of trades make money.
All pools, after fees, price impact and a 1 h delay: {{RESULT_WIN_ALL_NET}}. One in {{RESULT_ONE_IN_NET}}.

Backtest Lie Detector, pre-registered, built on @coingecko_api on-chain data for @superteam Long Tail.
{{LIVE_APP_URL}}

## Thread (4 posts)

**1/4**
Most memecoin backtests only see pools that are still alive. I sampled {{RESULT_COHORT_N}} Solana pools launched in
Q2 2025, dead ones included; {{RESULT_ALIVE_N}} still trade.
Share of trades that made money: {{RESULT_WIN_ALIVE}} (alive today) → {{RESULT_WIN_ALL_GROSS}} (all pools) →
{{RESULT_WIN_ALL_NET}} (all pools, modelled costs, 1 h late).
@coingecko_api @superteam
{{LIVE_APP_URL}}

**2/4**
{{RESULT_STOPPED_SHARE}} of positions sat in a pool that stopped trading before the exit date.
The median trade, before any costs: {{RESULT_MEDIAN_ALL_GROSS}}.
Upper bound, zero price impact on both entry and exit: 11.6%, about 1 in 9 (post-hoc, D4).

**3/4**
The fourth lie: after a pool is drained, a few dollars of trading can print a price millions of times the last real one, and
a backtest that exits at the last print books it. {{RESULT_ARTEFACT_N}} trades show a gross return above 100×; the
three we checked on chain were dust prints. The pre-registered
mean is shown unchanged in the app, labelled for what it is.

**4/4**
The graveyard is findable because @coingecko_api keeps dead pools' trades and candles; a megafilter query for their
launch hour returns {{RESULT_MEGAFILTER_DEAD_SHARE}} of them today. Pre-registered, run once, CIs cluster-bootstrapped.
Code: {{REPO_URL}} · Demo: {{DEMO_VIDEO_URL}}
Paper results, not advice.
