# X post drafts (post on 15 Dec after deploy; fill every slot, then run scripts/check_release.py)

## Single post
How much of your Solana backtest is real?

A 30-day hold on Q2 2025 launch pools that still trade: {{RESULT_NAIVE_R4}} per trade.
Add the {{RESULT_DEAD_SHARE}} that died, fees, price impact and a 1 h delay: {{RESULT_HONEST_R4}}.

Backtest Lie Detector, pre-registered, built on @coingecko_api on-chain data for @superteam Long Tail.
{{LIVE_APP_URL}}

## Thread (4 posts)

**1/4**
Most memecoin backtests only see pools that are still alive. I rebuilt a Q2 2025 Solana launch cohort including the
dead ones: {{RESULT_COHORT_N}} pools, {{RESULT_DEAD_SHARE}} no longer trade.
Naive hold: {{RESULT_NAIVE_R4}}/trade. Honest: {{RESULT_HONEST_R4}}.
@coingecko_api @superteam
{{LIVE_APP_URL}}

**2/4**
Where it goes, one switch at a time:
+ dead pools: {{RESULT_STEP_DEAD}}
+ fees & price impact: {{RESULT_STEP_COSTS}}
+ 1 h late: {{RESULT_STEP_LATE}}
Drop the 5 best trades and the honest number is {{RESULT_HONEST_NO_TOP5}}.

**3/4**
The graveyard is findable because @coingecko_api keeps dead pools' trades and candles. A megafilter query for their
launch hour today returns {{RESULT_MEGAFILTER_DEAD_SHARE}} of the dead pools and {{RESULT_MEGAFILTER_ALIVE_SHARE}} of
the live ones, so I sampled from historical trades instead.

**4/4**
Everything was pre-registered and git-tagged before the first run; CIs are cluster-bootstrapped; every trade opens
to its fill maths. Haircut table + cohort CSV to correct your own backtests.
Code: {{REPO_URL}} · Demo: {{DEMO_VIDEO_URL}}
Paper results, not advice.
