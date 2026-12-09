# k calibration diagnostic and v2.3 fix (9 Dec 2026, before any backtest)

k is the reserve proxy in R = k × V24 (prereg §11.2): k = `reserve_in_usd` / `volume_usd.h24` from megafilter,
by pool-age bucket. No backtest had been run and no strategy return was computed or viewed at any point here. Only
pool fields were used (age, `reserve_in_usd`, `volume_usd.h1/h6/h24`). All numbers below are aggregates. The raw
megafilter pages are CoinGecko data and are not committed.

## Trigger

The v2.2 calibration gave a 6–24 h q50 of 6.4e-05, far below its neighbours: 0.018 for 0–6 h and 0.17 for 24–48 h.

## Diagnostic

I re-ran the exact v2.2 queries (168 calls, 10 RPM, 9 Dec 2026 ~05:00 UTC). The re-run reproduced the outlier: the
6–24 h q50 was 9.2e-05.

| Bucket | Pools | Ages actually sampled (h) | reserve q25 / q50 / q75 ($) | 24 h volume q25 / q50 / q75 ($) | k q25 / q50 / q75 | Drained (reserve < $100) |
|---|---|---|---|---|---|---|
| 0–6 h | 218 | 0.0–1.1 | 0.006 / 1.3 / 3,800 | 334 / 12,500 / 54,800 | 1.2e-06 / 0.018 / 0.26 | 67% |
| 6–24 h | 216 | 6.0–6.7 | 0.0001 / 0.036 / 1.6 | 576 / 11,500 / 116,000 | 6.9e-09 / 9.2e-05 / 0.046 | 84% |
| 24–48 h | 209 | 24.0–25.2 | 0.002 / 0.63 / 12 | 0.5 / 2,750 / 43,600 | 1.4e-07 / 0.064 / 3.0 | 79% |
| 2–7 d | 98 | 48–53 | 127 / 1,320 / 3,490 | 2.8 / 41 / 2,590 | 1.8 / 9.9 / 123 | 24% |
| 7–30 d | 32 | 168–174 | 1,230 / 1,610 / 2,750 | 4.0 / 33 / 278 | 8.2 / 41 / 345 | 6% |
| 30 d+ | 202 | 720–820 | 1,210 / 2,460 / 12,100 | 2.4 / 35 / 418 | 9.4 / 79 / 893 | 13% |

**Volume field.** `attributes.volume_usd.h24` is in USD and covers the rolling 24 h before the query. For every
pool under 24 h old it equals the volume since launch. Checks: h24 ≥ h6 ≥ h1 for 100% of pools, and no pool was
outside its bucket's age limits.

**Not a code error.** Every bucket uses the same field and the same units, and reserve and volume come from the
same API record, so there is no join.

**Cause 1: drained pools.** Most young pools in the sample had already been drained: reserve under $100 (median
$0.006 in 6–24 h) while still showing the 24 h volume they traded before the drain. Once drained pools are more
than half the sample, the median k is a drained pool's ratio (about 1e-06). The rationale in §11.2, "k describes
pools that are still trading", did not hold. In the 6–24 h sample, median 1 h volume was $0, and only 12% of the
24 h volume fell in the last 6 h.

**Cause 2: youngest-edge sampling.** `sort=pool_created_at_desc` with a stop at 200 pools sampled each bucket only
at its youngest edge. For example, "6–24 h" was really pools aged 6.0–6.7 h, which is about when many pump.fun
graduates have just been drained.

## Fix (prereg v2.3, §13)

- **Live pools only:** in scope, `reserve_in_usd` ≥ $100, `volume_usd.h1` or `volume_usd.h6` > 0, and 24 h volume > 0.
- **Spread across each bucket:** 12 equal-width age sub-ranges per bucket, the first 17 live pools of each, at most
  15 pages per sub-range. The 30 d+ bucket is sampled over 720–888 h, the last age the engine has candles for.
- **Thin-bucket rule unchanged.**
- **v2.2 values kept:** as the named sensitivity `k_v2_2`.
- **Stopping count:** the stopping count N is recounted with the new k (§13.5).

## Before / after

| Bucket | v2.2 n (incl. merge) | v2.2 q50 | v2.3 n | v2.3 q25 / q50 / q75 | v2.3 sampled ages (h) | v2.3 short sub-ranges (of 12) |
|---|---|---|---|---|---|---|
| 0–6 h | 219 | 0.0176 | 199 | 0.0285 / **0.18** / 1.81 | 0–6 | 2 |
| 6–24 h | 219 | 6.36e-05 | 161 | 0.0168 / **0.0458** / 0.337 | 6–24 | 6 |
| 24–48 h | 204 | 0.173 | 139 | 0.208 / **2.21** / 51.3 | 24–48 | 9 |
| 2–7 d | 92 | 6.84 | 98 | 1.45 / **11.4** / 233 | 48–168 | 11 |
| 7–30 d | 247 (merged with 30 d+) | 63.4 | 192 | 3.51 / **21.1** / 129 | 168–720 | 1 |
| 30 d+ | 247 (merged with 7–30 d) | 63.4 | 174 | 5.39 / **30.5** / 499 | 720–888 | 6 |

The v2.3 run used 714 megafilter calls at 10 RPM (9 Dec 2026, 05:12–06:30 UTC). No bucket is thin, so
there are no merges. "Short" sub-ranges gave fewer than 17 live pools in 15 pages, mostly in 24–48 h and 2–7 d,
where few pools are still trading.

The v2.3 k values are still not monotone in age: 6–24 h (0.046) is below 0–6 h (0.18). These are the data as
sampled under the pre-registered method, and nothing was tuned. For pools under 24 h old, the denominator is the
volume since launch, which is smallest for the youngest pools.

## Stopping count N with the new k (counts only)

| Stage | Windows (cum.) | Eligible (cum.) | Provisional survivors | N under v2.2 k (logged) | N under v2.3 k (recount) |
|---|---|---|---|---|---|
| 1 | 200 | 6,393 | 42 | 42 | 42 |
| 2 | 400 | 12,037 | – | 76 | 76 (first recount that counts) |
| 3 | 600 | 17,229 | – | – (process restarted on v2.3 code) | 94 |
| 4 | 800 | 22,612 | – | – | **116 → stop** |

At stage 1, N does not depend on k: every provisional survivor's $500 R4 entry is executable under either k, so
N is limited by the number of survivors (42 of 6,393 eligible, 0.66%). Under §13.5 the first recount that counts
is at the end of stage 2, the first boundary after the v2.3 calibration finished. The stage-1 recount is for
information only. At stage 2 the counts agree (76 < 100), so the pull continues, exactly as the running process
decided. The recount used 0 API calls (cached candles only).
