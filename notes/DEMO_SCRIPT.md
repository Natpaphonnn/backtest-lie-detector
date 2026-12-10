# 3-minute demo (FABLE R4 Q4; replaces the R2 C11 plan)

Record against the deployed app ({{LIVE_APP_URL}}), 1440×900 browser, dark theme. Keep the cursor on the three
win-rate bars for the first 15 seconds. Numbers come from `data/results/fourth_lie.json` and `headline.json`
(pre-registered run, prereg D3 for the headline choice); `scripts/check_release.py` fails while any slot is unfilled
or any line quotes a mean return outside its pre-registered framing.

| Time | Screen (page → action) | Spoken |
|---|---|---|
| 0:00–0:15 | **Lie detector**, first screen; cursor on the three bars, top to bottom | "Take 9,494 Solana launch pools from spring 2025. Buy each one two hours after launch and hold for a month. Test that only on the pools still alive today and one trade in three makes money. Include the dead ones and modelled costs, and it is one in twenty-eight." |
| 0:15–0:30 | Same screen; cursor on the first two tiles | "44% of those positions were in a pool that stopped trading before the exit date. And a default pool query today returns about 1% of the dead pools, so a backtest built from that query never sees them." |
| 0:30–1:00 | Scroll to **The fourth lie: last-print exits**; open the exhibit trade in the Trade explorer | "With the dead pools added, the pre-registered mean came out at plus twelve million percent. Here is the trade that does it: the pool is drained, fifteen hours later $2.60 of trading prints a price about ten million times the last close, and a naive exit sells at it." |
| 1:00–1:25 | **The mean, exactly as pre-registered**: the log-axis waterfall, then the total-loss bracket line | "We did not change it. Book a dead pool as a total loss and the pre-registered mean says the average trade loses 74%." |
| 1:25–1:50 | Post-hoc panel if it was run (badge visible); otherwise the "without the top 1% of trades" line | "Post-hoc: count an exit only where $500 actually traded and 91.5% of positions can never be sold." |
| 1:50–2:15 | **The graveyard**: megafilter share, cohort download | "CoinGecko's trade and candle history still holds these pools. That is what makes the test possible." |
| 2:15–2:35 | **Check a wallet** → paste `MfDuWeqSHEqTFVYZ7LoexgAK9dxk7cy4DFJWjWMGVWa` (Solscan: "Wintermute Automated Liquidity Bot") | "Paste any wallet to see which of its recent swaps were in pools that have since gone quiet. The demo is a labelled market-making bot, so its pools are all live." |
| 2:35–3:00 | **Method & pre-registration**: tags, staged stopping rule, D3 and D4, limitations | "Rules, stopping rule and tests were fixed in a tagged pre-registration and run once. The two checks added after seeing the results are written down as D3 and D4. Paper results, not advice." |

**If "Check your backtest" passes the 12 Dec 18:00 gate**, it replaces the wallet segment (2:15–2:35, 20 s):

| Time | Screen (page → action) | Spoken |
|---|---|---|
| 2:15–2:22 | **Check your backtest**: the demo result is already on screen; cursor on the top line | "Paste your own pools. Here is the demo: 5 of 10 exits fall in an hour where less than $500 traded." |
| 2:22–2:27 | Select the exhibit row; the WHY line shows under the table | "This exit hour traded $2.60." |
| 2:27–2:35 | Paste three pool addresses, press Check, the table fills; press Download | "Any Solana pool, any backtest: it flags hours where the data shows too little trading for the trade as entered." |

Checklist before recording: app awake; wallet address chosen and checked once (a public, well-known address, not a
private person's wallet); browser zoom 100%; notifications off.
