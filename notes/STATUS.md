# STATUS

## Session 1 — 9 Dec 2026

### Works
- **Endpoints verified** against CoinGecko docs (Docs MCP) → `notes/endpoints.md`. Key facts:
  megafilter has pool-age filters but the docs don't say whether dead pools are returned; pool OHLCV on Analyst goes back
  to Sep 2021 (≤1000 candles/call, page with `before_timestamp`); `pools/multi` takes 50 addresses/call and has no
  last-trade timestamp, so the newest daily candle is used instead; wallet trades are Analyst+ with ≤30-day windows;
  liquidity events cover PumpSwap/Meteora DAMM v2 only, from May 2026, so the slippage model uses a reserve proxy.
- **Pre-registration** `notes/prereg.md`, committed and tagged **`prereg-v1`** (commit f0401c6) before any backtest code existed.
- **Data layer** (`graveyard/`): rate-limited client (450 RPM sliding window, retry/backoff on 408/429/5xx,
  key only via header from `COINGECKO_API_KEY`), parquet cache + `manifest.jsonl` with fetch timestamps,
  fetchers (megafilter, pools/multi, OHLCV paging, last trade day, new_pools, wallet trades).
  Smoke-tested keyless against the public GeckoTerminal API on a tiny sample of today's new pools.
- **Engine + costs + stats**: rules R1–R4, next-open fills, constant-product slippage on k×24h-volume reserve
  proxy, dead-while-held exit (+ total-loss variant), paired stratified pool bootstrap.
- **Streamlit app v1**: 5 pages (universe, results, builder, wallet, method), attribution and risk wording on
  each. Boots locally (`streamlit run streamlit_app.py`). Shows "no results yet" until real data exists.
- **Tests**: 24 passing (`.venv/bin/python -m pytest -q`): cost math, engine timing, dead-pool exit,
  network-free e2e (fake API → client retry → cache → universe → engine → bootstrap), all pages render.
- `scripts/prepush_check.sh`: no .env, no cache data, no files > 5 MB, no key-like strings (filenames only).

### Numbers
None yet. No real cohort data has been pulled and no backtest has been run.

### Blocked / next
1. **Key**: Nat pastes it into `.env` and says "done". Then:
   `.venv/bin/python scripts/probe_megafilter.py`. This is the prereg §2.3 check (does megafilter return dead
   cohort pools?). Log the outcome in prereg §9 as `§2.3 decision: …` and commit.
   If megafilter excludes dead pools, implement fallback B (wSOL trades/range sampler) before going further.
2. Tiny real sample: `scripts/build_universe.py --hours 3 --target 5`, inspect the cache, then the full run
   (~200 h × 4 strata megafilter + ≤ ~1 OHLCV call/candidate; well within budget, ~tens of minutes at 450 RPM).
3. 10 Dec: `scripts/run_backtests.py`, review the app on real results.
4. Open questions for Nat:
   - Can bundled OHLCV be redistributed in a public repo? This decides whether the Strategy builder works on
     Streamlit Cloud. Otherwise ship results only, or fetch at startup with the key in st.secrets.
   - Create the private GitHub repo now, or on 15 Dec?
