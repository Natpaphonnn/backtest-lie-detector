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


## Session 2 — 9 Dec 2026 (v2.1 implemented in code; no full pull, no backtest)

### Done
- Prereg: `prereg-v2` (FABLE changes) and `prereg-v2.1` (R2 review) amendments written and tagged; D1 (alive
  rule) and D2 (fallback B trade-minute sampler) logged in §9.
- v2.1 in code, all network-free tested:
  - k by pool-age bucket (0–2 d / 2–7 d / 7–30 d / 30 d+): `pipeline.calibrate_by_age` (megafilter, all stratum
    dexes), `CostModel.k_by_age`; q25/q75 sensitivity; thin buckets borrow the nearest younger bucket.
  - Waterfall: Naive → + dead pools → + fees & slippage → + 1 h late = honest; fragility bars (top-5, top 1%)
    separate; whiskers = min–max over the 6 orders; Shapley shares with paired CIs (`graveyard/lies.py`).
  - Executability cap (size > Q at entry, k q50): pool dropped from every lag/k variant of that rule×size;
    counts in `executability.csv`.
  - Grid: costs × {none, top-5, top 1%} × {survivors, all, gap} × {mean, hit, median}; n < 30 not estimable,
    n < 100 indicative. Bracket gross / net / dead = −100%. Haircut table (honest has no top-5 removal).
  - Flat 0.25% fee rerun, SOL-relative variant (reference SOL/USDC pool + hourly OHLCV), naive-universe share
    (megafilter lookup per cohort hour), snapshot S frozen in the cache manifest.
  - `run_backtests.py` now requires the `prereg-v2.1` tag; build stages: discover, eligible, survival, naive,
    calibrate, sol.
- App rebuilt (dark terminal theme): Lie detector (headline waterfall + switches + Shapley + bottom strip),
  Survivors vs everyone (gross then net, bracket, haircut download, per-stratum expander), Trade explorer
  (fill math; live candles only via st.secrets, 10 calls/session), The graveyard (cohort.csv download,
  megafilter share), Wallet, Method.
- Tests: 55 passing (costs, engine incl. lag/executability, lies incl. Shapley efficiency, e2e on an 83-pool
  synthetic cohort, all pages incl. no-results state).

### API calls used so far
~2,800 of the 250k Trading budget (probes + tiny sample + calibration checks), all at ≤ 190 RPM.

### Waiting
- **No full pull and no backtest until Nat's go.** FABLE R3 is reviewing (a) sample size: survivors look like
  ~1–2 % of young pools, so ≥ 30 survivors may need several thousand eligible pools, and (b) size bias of
  trade-minute sampling (busier pools are more likely to be sampled).


## Session 3 — 9 Dec 2026 (prereg v2.2 + v2.3, staged pull running; no backtest)

### Done
- `prereg-v2.2` (fc22416, FABLE R3) and its code (9aad7bd): pre-T_d discovery, staged stopping rule, finer k
  buckets with the thin-bucket merge, IPW and tercile secondaries, run gate. README, deploy, screenshot and demo
  drafts (0855db1).
- **k diagnostic → `prereg-v2.3` (78b1a82), code b7c4861.** Before any backtest, the v2.2 k for 6–24 h
  (6.4e-05) turned out to come from drained pools and from sampling each bucket only at its youngest edge. There
  was no code error. v2.3 uses live pools only, spread across each bucket, keeps v2.2 as the sensitivity
  `k_v2_2`, and the run gate now needs prereg-v2.3. Details and the before/after table: notes/K_DIAGNOSTIC.md.
- Staged pull started 9 Dec ~04:10 UTC (PID 76023, ≤ 190 RPM). No returns computed or viewed.

### Stage table (counts only)
| Stage | Windows (cum.) | Truncated windows | Resolved pools | Candidates | Eligible (cum.) | N v2.2 k | N v2.3 k | Build calls (cum.) |
|---|---|---|---|---|---|---|---|---|
| 1 | 200 | 200 | 13,790 | 6,620 | 6,393 (pumpswap 3,952, raydium 2,253, meteora 182, orca 6) | 42 | 42 | 13,860 |
| 2 | 400 | 200 | 9,485 | 5,852 | 12,037 (pumpswap 7,352, raydium 4,320, meteora 357, orca 8) | 76 | 76 | 25,946 (+882 external) |
| 3 | 600 | 200 | 7,765 | 5,407 | 17,229 (pumpswap 10,581, raydium 6,160, meteora 475, orca 13) | – | 94 | 37,995 |
| 4 | 800 | 200 | 7,419 | 5,580 | 22,612 (pumpswap 13,876, raydium 8,081, meteora 636, orca 19) | – | **116** | 49,507 |

- Every stage-1 window hit the 600-trade read limit (2 × 300 per window), so inclusion within a window is
  approximate everywhere, not only in rare cases. This is pre-registered as reported-not-fixed; flagged for R4.
- N is limited by survivors (42 provisional survivors, all executable under either k). Stage-2 boundary (the first that counts
  under §13.5): N = 76 under both k → the pull continues into stage 3, as the running process also decided.

### API calls used so far (9 Dec ~06:35 UTC)
~21.5k of the 250k Trading budget: ~2.8k before session 3, 17,788 in the staged pull (calibration v2.2
included), 168 diagnostic and 714 v2.3 calibration (both ≤ 10 RPM, counted toward the 120k build cap).
- 9 Dec 08:23 UTC: the pull crashed in stage 3 (network/DNS outage; `pools/multi` retries exhausted). Stages 1–2
  were complete. Resumed 08:39 UTC with the committed v2.3 code (b7c4861): per §13.5 the incomplete stage-3 rows
  were discarded (25,525 window rows) and stage 3 is redone from the cache; the resumed process recounts N with
  the v2.3 k itself. A watcher resumes it again after a crash (max 5 times, only once the API answers).

### Pull finished (10 Dec 2026)
- **Stopped: N ≥ 100 at the end of stage 4** (N = 116 under the v2.3 k, recounted by the resumed process itself;
  stages 3–4 ran only under v2.3 code). 800 windows; S = 9 Dec 2026 11:26:13 UTC; all labels taken once at S.
- The watcher needed no further resumes after the stage-3 crash.
- Cohort: 22,612 eligible pools (pumpswap 13,876, raydium 8,081, meteora 636, orca 19); 847 low launch volume;
  0 unresolved. Alive at S (D1): 117 (pumpswap 92, raydium 13, meteora 11, orca 1). In megafilter today: 379.
- Every one of the 800 windows hit the 600-trade read limit (flagged for R4).
- Calls: 49,507 build (+882 diagnostic / v2.3 calibration = 50,389 of the 120k build cap) and 70,968 after the
  stop (labels at S, megafilter lookups, pre-T_d minute candles, SOL pool). Trading budget used ≈ 123k of 250k.
- Public outputs (counts only): sampling_summary.json, stopping_recount.json, sol_reference.json (pool address).
- **No backtest has been run and no return computed or viewed. `run_backtests.py` waits for Nat's go.**

## Session 4 — 10 Dec 2026: first real backtest (prereg-v2.3 gate)
- `scripts/run_backtests.py` run once, as pre-registered, at HEAD 7972fd9 (2,000 cluster-bootstrap resamples,
  cache only, 10.8 min). No settings changed, no reruns. Results in data/results/ (aggregates and per-trade
  returns; no prices).
- Headline size stays $500 (not-executable share 9.1% < 50%); naive universe = D1 (116 R4 survivors).
- **Flags for FABLE R4 (no changes made):**
  1. The primary (dead exit = last price) is dominated by price artifacts. Drained pools' last candle is often a
     tiny trade at an absurd price (e.g. $2.60 at 10,000× the previous close). The volume proxy then calls the exit
     fillable. Gross + dead pools = +12.4M %; honest +1,830% → −82.5% without the top 1% of trades; the dead = −100%
     bracket gives −74.3%.
  2. `pool_fee_percentage` is null for all 22,612 pools, so every trade used the 0.25% default. The flat-0.25%
     variant is identical to the primary by construction, and the headline statement "pool_fee_percentage is
     today's fee" does not describe what was used.
  3. Results are very sensitive to k (honest: q25 +276%, q50 +1,830%, q75 +14,421%, v2.2 k +110%).
  4. All 800 sampling windows were truncated at 600 trades.

## Session 5 — 10 Dec 2026 (FABLE R4 FIX list; no pre-registered rerun)
- D3 in prereg §9 (34325e0), addendum before the post-hoc run (6bc3126).
- First screen rebuilt on win rates (33.6 / 10.2 / 3.6%); "honest" renamed; haircut.csv → win_rate_table.csv;
  fourth_lie.json; Q5 wording; flat-fee sensitivity withdrawn; DEMO/X on win-rate slots; check_release fails on
  mean-return claims (cd4d00b).
- Pool fee null confirmed from the API on 3 live pools (3 calls).
- Exhibit trade pinned; drain-then-dust-print confirmed on chain for 3 pools (8 CoinGecko calls + 3 public
  Solana RPC lookups) → data/results/artefact_check.json (cbae5b9).
- Pools with no candle at or after T_d: 10,858 of 22,612 (48.0%); none at or after T_d + 1 h: 12,065.
- Post-hoc tradable-print exit: tagged posthoc-v1 (6bc3126), run once: 91.5% of R4 $500 positions stranded;
  share winning, all pools after all three corrections, 1.2% (low) to 5.5% (high); results in *_posthoc files.
- Pre-push slip in 442d8e7 (check run before `git add`): a 12.4 MB trades_public.parquet is in git history.
  Fixed going forward (2 MB, headline subset); history not rewritten (no force-push).

### API calls used so far (10 Dec)
≈ 123k of the 250k Trading budget + 11 calls this session.
- Release checks (R5 item 10, 10 Dec): all 7 pages render with no API key and no secrets, with CoinGecko
  attribution on each. Git history scan (all refs, all diffs): the key occurs 0 times; no CG- key pattern; .env,
  secrets.toml, FABLE notes and data/cache were never committed. check_release.py still fails on purpose: URL /
  wallet slots, and screenshots to retake for the new first screen.
