"""Precompute the "Check your backtest" demo (app/check_demo.json) from the study's LOCAL candle cache: no API calls.

Ten pools from the 2025 cohort with entry / exit times from the published R4 trades ($500, 1 h late): alive winners,
dead pools, ~$0-fill exits, pools that stopped trading, and the exhibit pool with its exit in the print hour. The
check itself is graveyard.checker.run_check, the same code the page runs live; only the candle source differs.
The JSON holds derived per-pool numbers (volumes, ratios, modelled fills), never candles.

  .venv/bin/python scripts/build_check_demo.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from graveyard import config  # noqa: E402
from graveyard.checker import Row, cohort_lookup, run_check, summary  # noqa: E402
from graveyard.engine import H  # noqa: E402
from graveyard.report import cost_model  # noqa: E402

OUT = ROOT / "app" / "check_demo.json"
EXHIBIT = "4zt9qc77cTGVLaiHtxmXNG18kHfFhMScuJTVBgx5PQFk"
EXHIBIT_PRINT_HOUR = pd.Timestamp("2025-06-22T13:00:00Z")  # artefact_check.json: the $2.60 print hour


class CacheSource:
    """Hourly candles from data/cache/ohlcv, cut like the API would: the last 30 candles before `before_ts`."""

    def __init__(self, cache_dir: Path):
        self.dir = cache_dir

    def pools(self, addrs):
        raise AssertionError("demo pools are all in the cohort")

    def daily(self, addr):
        raise AssertionError("demo pools are all in the cohort")

    def hourly(self, addr: str, before_ts: int) -> pd.DataFrame:
        files = sorted(self.dir.glob(f"{addr}_hour1_*.parquet"))
        if not files:
            raise FileNotFoundError(f"no cached hourly candles for {addr}")
        d = pd.concat([pd.read_parquet(f) for f in files]).drop_duplicates("ts").sort_values("ts")
        return d[d.ts < before_ts].tail(30).reset_index(drop=True)


def pick(t: pd.DataFrame) -> pd.DataFrame:
    t = t[t.pool_address != EXHIBIT].sort_values("pool_address")
    groups = [t[t.alive & (t.ret_net > 0)].head(3),
              t[~t.alive & (t.ret_gross > 0) & (t.v24_exit_usd < 1)].head(2),
              t[~t.alive & (t.exit_reason == "stopped_trading") & (t.ret_gross <= 0)].head(2),
              t[~t.alive & (t.exit_reason == "time") & (t.ret_gross <= 0)].head(2)]
    return pd.concat(groups)


def exit_hour(tr) -> pd.Timestamp:
    """The hour whose price the R4 backtest used: the fill candle for time exits, the last candle (sold at its
    close, fill time = its end) when the pool stopped trading."""
    x = pd.Timestamp(tr.exit_ts)
    return x - pd.Timedelta(H, unit="s") if str(tr.exit_reason).endswith(("stopped_trading", "no_next_trade")) else x


def main() -> None:
    res = config.RESULTS_DIR
    t = pd.read_parquet(res / "trades_public.parquet")
    t = t[(t.rule == "R4") & (t.size_usd == 500.0) & (t.lag_bars == 1)]
    ex = t[t.pool_address == EXHIBIT].iloc[0]
    chosen = pick(t)
    rows = [Row(1, EXHIBIT, pd.Timestamp(ex.entry_ts), EXHIBIT_PRINT_HOUR, 500.0,
                {"pool_address": EXHIBIT, "entry_time": str(pd.Timestamp(ex.entry_ts)),
                 "exit_time": str(EXHIBIT_PRINT_HOUR)})]
    for i, tr in enumerate(chosen.itertuples(), 2):
        xe = exit_hour(tr)
        rows.append(Row(i, tr.pool_address, pd.Timestamp(tr.entry_ts), xe, 500.0,
                        {"pool_address": tr.pool_address, "entry_time": str(pd.Timestamp(tr.entry_ts)),
                         "exit_time": str(xe)}))
    cm = cost_model(json.loads((res / "calibration_age.json").read_text()), "q50")
    snap = json.loads((res / "run_meta.json").read_text()).get("snapshot_at")
    cohort = cohort_lookup(pd.read_csv(res / "cohort.csv"), pd.read_parquet(res / "universe_public.parquet"), snap)
    out = run_check(rows, cohort, CacheSource(config.CACHE_DIR / "ohlcv"), cm)
    assert not out.rejected and len(out.results) == len(rows), out.rejected
    results = [{k: (v.isoformat() if isinstance(v, pd.Timestamp) else v) for k, v in x.items()} for x in out.results]
    demo = {"what": "Demo: 10 pools from our 2025 sample, entry and exit times from the published R4 trades ($500, "
                    "1 h late); the exhibit pool exits in its print hour. Precomputed from cached candles, no API call.",
            "built": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d"),
            "rows": [{"line": r.line, "pool_address": r.pool, "entry_time": r.entry.isoformat(),
                      "exit_time": r.exit.isoformat(), "size_usd": r.size} for r in rows],
            "results": results, "summary": summary(out.results, rows)}
    OUT.write_text(json.dumps(demo, indent=1, default=float) + "\n")
    s = demo["summary"]
    print(f"wrote {OUT.relative_to(ROOT)}: {len(results)} pools; dead {s['dead']}/{s['n']}; untradable exits "
          f"{s['untradable']}/{s['exits']}; ~$0 fills {s['zero_fill']}")
    for x in results:
        print(f"  {x['pool'][:6]}… {x['status']:5s} {x['primary']:26s} flags={x['flags']}")


if __name__ == "__main__":
    main()
