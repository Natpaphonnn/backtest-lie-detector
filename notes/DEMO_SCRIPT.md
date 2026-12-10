# Demo clip, 2:30 (FABLE R8 section D4, 10 Dec 2026; replaces the R4 script)

Record from {{LIVE_APP_URL}}/?autoplay=0 (the public app with the hero's autoplay off, so it waits on "What your backtest sees." until you click). Record at 1440×900, dark theme, zoom 100%. The first 20 seconds carry their own text: the hero panel prints the headline and the number for each state, so they read with sound off. About 300 spoken words.
Before recording: prepare a CSV of three or four trades with times and run it once, so the live result is known; have the paused-budget message not showing; open the exhibit's Solscan transaction in a second tab.

| Time | Screen and action | Spoken |
|---|---|---|
| 0:00–0:07 | **Lie detector.** Hero in state 1: "What your backtest sees." 33.6%. Cursor still | "Backtest a Solana launch strategy on the pools that exist today, and one trade in three makes money." |
| 0:07–0:13 | Click **Reveal the dead**. The field fills; 10.2% | "Add the pools that died. One in ten." |
| 0:13–0:20 | Click **Add modelled costs**. 3.6%, "1 in 28" | "Add fees, price impact and a one-hour delay. One in twenty-eight." |
| 0:20–0:30 | Cursor to the third tile (1.2%), then the status bar (22,612 pools) | "A live-pool search today lists about one percent of the dead pools. CoinGecko's trade history still has them, so we sampled 22,612 pools from random minutes of spring 2025." |
| 0:30–0:42 | Menu → **Check your backtest**. Demo table on screen; cursor on the top line | "This is not another backtester. It checks the one you already have. Here are ten pools from our sample: five exits fall in an hour where less than five hundred dollars traded." |
| 0:42–0:52 | Select row 1. WHY line appears; cursor on "$2.60" and "10,063,707×" | "This exit hour traded two dollars sixty, and its price is ten million times the last hour with real volume." |
| 0:52–1:08 | Upload the prepared CSV, press **Check**; table fills; press **Download the report** | "Upload your own trades. It reads each pool's history from CoinGecko and flags dead pools, thin entries and exits no one traded. The report downloads as a CSV." |
| 1:08–1:28 | **Trade explorer**: the pinned exhibit; then the Solscan tab with the printing transaction | "That first row is real. The pool was sold down, and fifteen hours later a swap of a few dollars printed that price. A backtest that exits at the last print books it as a win. We checked three of these against their Solana transactions." |
| 1:28–1:48 | **Lie detector** → open "Mean return as pre-registered"; cursor on the 192 / 189 sentence, then the log-axis chart | "We call it the fourth lie. One hundred ninety-two trades show a return above a hundred times; all but three are in dead pools. The mean was our pre-registered primary metric. It is shown unchanged, and it is not our headline." |
| 1:48–2:03 | Open "Statistical detail"; cursor on the D4 badge line | "We also tested our own cost model. With zero price impact, the best case, it is still one in nine. That check came after the results and is labelled post-hoc." |
| 2:03–2:18 | **Method & pre-registration**: the tag line, then expand the full pre-registration and scroll to D3 | "Rules, metrics and the stopping rule were git-tagged on the ninth of December, before the first run. Every later change is logged with its date." |
| 2:18–2:30 | **The graveyard**: cohort download button; end on the attribution line | "The cohort, the code and the tests are public. Everything here is read-only: paper results on one launch quarter, not advice. Data by CoinGecko API." |

**Checks on the script**
- "All but three" is 192 minus 189. "Fifteen hours" and "$2.60" are the exhibit caption in `trades.py`. "Five of ten" is `check_demo.json`.
- No line quotes the mean as a return, so `check_release.py` should pass; run it on the final file.
- If the daily live budget is used up when recording, the upload step will show "paused". Record early in the UTC day.
