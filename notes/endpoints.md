# CoinGecko endpoints — verified against docs (CoinGecko Docs MCP, 9 Dec 2026)

Base (Analyst): `https://pro-api.coingecko.com/api/v3`, header `x-cg-pro-api-key`.
Keyless fallback for dev only: `https://api.geckoterminal.com/api/v2` (same path minus `/onchain`), low IP rate limit.
All requests — including 4xx/5xx — count toward the 500 RPM limit (docs: errors-and-rate-limits).

| Use | Endpoint | Plan | Key facts from docs |
|---|---|---|---|
| SOL reference pool (§11.10b) | `GET /onchain/networks/solana/tokens/{wSOL}/pools?include=base_token,quote_token,dex` | all | "Top pools by token address" (docs: onchain-pools overview). Pick the SOL/USDC pool with the highest `reserve_in_usd`, then its hourly OHLCV. |
| Cohort discovery | `GET /onchain/pools/megafilter?networks=solana&dexes=…&pool_created_hour_min/max=…&sort=pool_created_at_desc&page=N` | Analyst+ | 20/page; `dexes` only with a single network; age filter is **pool age in hours** relative to now. Docs are **silent on whether inactive/dead pools are returned** → must be tested empirically (see prereg §2.3). |
| Pool metadata + current state | `GET /onchain/networks/solana/pools/multi/{addrs}?include=base_token,quote_token,dex` | all (50 addrs/call on Analyst) | `pool_created_at`, `reserve_in_usd`, `pool_fee_percentage`, `volume_usd.h24`, `launchpad_details` (bonding curves). Unknown addresses silently ignored. **No `last_trade_timestamp`.** |
| Price history | `GET /onchain/networks/solana/pools/{addr}/ohlcv/{day|hour|minute}?aggregate=&before_timestamp=&limit=≤1000&currency=usd` | Analyst: Sep 2021→now | Max 6-month range per call; page back with `before_timestamp = oldest-1`. Empty intervals skipped unless `include_empty_intervals=true`. Row = `[ts, o, h, l, c, volume_usd]`. |
| Last trading day (death test) | `…/ohlcv/day?limit=1` (no `before_timestamp`) | Analyst | Because empty intervals are skipped, the newest daily candle = last day with a swap. |
| Inactive tokens | `include_inactive_source=true` on token endpoints (token data, top pools by token, simple token price); returns `last_trade_timestamp` | all | Token-level, not pool-level. Useful for wallet panel / cross-check. |
| Wallet swaps | `GET /onchain/networks/solana/wallets/{addr}/trades?from=&to=&per_page≤300&cursor=` | Analyst+ | Omit from/to → last 7 days; window ≤ 30 days; cursor pagination. Returns `pool_address`, `pool_dex`, amounts, USD prices, `volume_in_usd`, `is_anomalous`. |
| Historical trades (fallback sampler) | `GET /onchain/networks/solana/tokens/{token}/trades/range?from=&to=&per_page=&cursor=` | Analyst+ | Across **all pools** of a token; window ≤ 30 days. |
| Liquidity history | `GET /onchain/networks/solana/pools/{addr}/liquidity_events` | Analyst+ | **Only PumpSwap + Meteora DAMM v2, only from May 2026** → cannot reconstruct reserves for a 2025 cohort. Not used for the core backtest. |
| Young-pool calibration | `GET /onchain/networks/solana/new_pools?include=dex` | all | Pools created in past 48 h; gives reserve vs 24h volume for age-matched slippage calibration. |
| DEX ids | `GET /onchain/networks/solana/dexes` | all | ids seen 9 Dec: raydium, raydium-clmm, raydium-launchlab, orca, meteora, meteora-damm-v2, meteora-dbc, meteora-dlmm-pro, pumpswap, pump-fun, … |
