"""Recompute the three headline win rates from the committed per-trade file, in about a second, with no API key.

    python scripts/verify_headline.py

Reads data/results/trades_public.parquet (rule R4: buy $500 two hours after launch, hold 30 days; one row per
trade, on time and 1 hour late) and counts trades with a return above zero:
  - pools alive today, before costs, on time       (ret_gross > 0, lag 0, alive)
  - all pools, before costs, on time               (ret_gross > 0, lag 0)
  - all pools, after fees, price impact and 1 h    (ret_net > 0, lag 1)
then checks each against data/results/fourth_lie.json, which the pre-registered run wrote. Exit code 1 on any
mismatch. This re-counts committed trades; it does not re-run the study (that needs the API and ~120,000 calls).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

RES = Path(__file__).resolve().parent.parent / "data" / "results"


def recompute(res: Path = RES) -> list[tuple[str, int, int, float, float]]:
    t = pd.read_parquet(res / "trades_public.parquet")
    t = t[(t.rule == "R4") & (t.size_usd == 500.0)]
    on_time, late = t[t.lag_bars == 0], t[t.lag_bars == 1]
    alive = on_time[on_time.alive]
    lead = json.loads((res / "fourth_lie.json").read_text())["lead_win_rates"]
    rows = [("Pools alive today, before costs", alive.ret_gross > 0, "survivors_gross_on_time"),
            ("All pools, before costs", on_time.ret_gross > 0, "all_gross_on_time"),
            ("All pools, after fees, price impact and a 1-hour delay", late.ret_net > 0, "all_after_corrections")]
    return [(label, int(won.sum()), len(won), float(won.mean()), float(lead[key]["estimate"]))
            for label, won, key in rows]


def main() -> int:
    ok = True
    for label, k, n, rate, published in recompute():
        same = rate == published and n > 0
        ok &= same
        print(f"{label:<57} {k:>5,} of {n:>5,} = {rate:6.1%}   "
              f"{'matches' if same else 'DIFFERS FROM'} fourth_lie.json ({published:.1%})")
    print("OK: all three reproduce exactly." if ok else "MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
