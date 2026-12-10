"""FABLE R4 / prereg D3: derive win_rate_table.csv and fourth_lie.json from the committed pre-registered results
(no rerun, no trimming) and replace the headline.json statements with the D3 / R4 Q5 wording.

  .venv/bin/python scripts/derive_r4_tables.py

Also counts, from the private candle cache if present, the pools with no candle at or after T_d (counts only).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard.derived import derive_r4  # noqa: E402
from graveyard.report import STATEMENTS  # noqa: E402


def no_candle_after_td(uni: pd.DataFrame) -> dict | None:
    from graveyard.cache import Cache
    from graveyard.universe import DATA_DAYS_AFTER_LAUNCH, decision_time
    c, n, n_lag1, n_alive = Cache(), 0, 0, 0
    for p in uni.itertuples():
        t0 = pd.Timestamp(p.pool_created_at)
        s, e = t0.floor("h"), t0 + pd.Timedelta(DATA_DAYS_AFTER_LAUNCH, unit="D")
        o = c.read("ohlcv", f"{p.pool_address}_hour1_{int(s.timestamp())}_{int(e.timestamp())}")
        if o is None:
            return None
        td = int(decision_time(t0).timestamp())
        if not (o.ts >= td).any():
            n += 1
            n_alive += bool(p.alive)
        n_lag1 += not (o.ts >= td + 3600).any()
    return {"pools": int(len(uni)), "no_candle_at_or_after_T_d": n, "no_candle_at_or_after_T_d_plus_1h": n_lag1,
            "of_which_alive_today": n_alive}


def main() -> None:
    upath = config.WORK_DIR / "universe.parquet"
    nc = no_candle_after_td(pd.read_parquet(upath)) if upath.exists() else None
    out = derive_r4(config.RESULTS_DIR, no_candle=nc, statements=STATEMENTS)
    print(json.dumps({k: out[k] for k in ("artefact", "no_candle_after_T_d")}, indent=2))
    print({k: round(v["estimate"], 4) for k, v in out["lead_win_rates"].items()})


if __name__ == "__main__":
    main()
