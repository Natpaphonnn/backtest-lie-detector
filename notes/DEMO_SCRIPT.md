# 3-minute demo (from FABLE R2 §C11, adapted to the built pages)

Record against the deployed app ({{LIVE_APP_URL}}), 1440×900 browser, dark theme. Keep the cursor on the waterfall
for the first 15 seconds. All numbers below come from `data/results/headline.json`, `waterfall.parquet` and
`haircut.csv` after the pre-registered run; `scripts/check_release.py` fails while any slot is unfilled.

| Time | Screen (page → action) | Spoken |
|---|---|---|
| 0:00–0:15 | **Lie detector**, R4 · ${{RESULT_HEADLINE_SIZE}}, all switches on; cursor on the blue "Naive" bar, then the green "honest" bar | "Backtest a simple hold on Solana launch pools that are alive today and you get {{RESULT_NAIVE_R4}} a trade. The honest number is {{RESULT_HONEST_R4}}." |
| 0:15–0:45 | Same page: toggle **Include dead pools** off and on; point at the "+ dead pools" bar | "{{RESULT_COHORT_N}} pools from Q2 2025 are in this cohort. Only {{RESULT_ALIVE_N}} still trade. Most backtests never see the rest. CoinGecko's on-chain history still has their candles: a megafilter query today returns {{RESULT_MEGAFILTER_DEAD_SHARE}} of the dead ones." |
| 0:45–1:10 | Toggle **Fees & slippage**, then **1 h late execution**; the metric on the right changes | "Add pool fees and price impact at ${{RESULT_HEADLINE_SIZE}}. Then arrive one hour late." (Point at the Shapley table: "{{RESULT_TOP_CORRECTION}} takes the biggest share.") |
| 1:10–1:30 | **Fragility check** → "drop top-5 trades"; point at the grey dashed bars | "Take out the five best trades and this is what is left: {{RESULT_HONEST_NO_TOP5}}." |
| 1:30–1:55 | **Trade explorer** → R4, 1 h late → click a row with alive unticked → fill maths → **Pool on Solscan** → back → **Load hourly candles (live)** | "Every number opens: pool age, modelled depth, fee, price impact, and the candles straight from CoinGecko." |
| 1:55–2:20 | **Check a wallet** → paste {{DEMO_WALLET}} | "Paste a wallet: these recent swaps were in pools that have since gone quiet." |
| 2:20–2:40 | **Survivors vs everyone** → scroll to **Haircut table** → **Download haircut.csv**; then **The graveyard** → cohort download | "If your own backtest used survivors only, discount it by this much: {{RESULT_HAIRCUT_R4}} for a 30-day hold." |
| 2:40–3:00 | **Method & pre-registration**: the prereg hashes and the sampling table | "Rules, stopping rule and tests were fixed in a tagged pre-registration before the first run. CoinGecko on-chain endpoints, Solana pools and wallets. Paper results, not advice." |

Checklist before recording: app awake; wallet address chosen and checked once (not a private person's wallet you
don't have permission to show; use a public, well-known address); browser zoom 100%; notifications off.
