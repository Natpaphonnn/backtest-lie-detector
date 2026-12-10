"""Export the compact per-trade file behind the page-1 hero ("The Graveyard").

Derived from committed results only (data/results/trades_public.parquet, universe_public.parquet). No prices.
One record per R4 $500 pool, joined across the two pre-registered trades of that pool:
  gross_win = on-time trade, gross return > 0        (the 33.6% / 10.2% steps: gross, on time)
  net_win   = 1 h-late trade, net return > 0         (the 3.6% step: after all three corrections)
The counts must reproduce the published lead win rates exactly, or the export fails.

  .venv/bin/python scripts/export_hero.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "data" / "results"
OUT = R / "hero_trades.json"
EXPECT = {"n": 9494, "alive": 116, "alive_gross_win": 39, "gross_win": 965, "net_win": 341}
ALIVE_DAYS = -999  # sentinel: pool still trading at the snapshot


def build() -> dict:
    t = pd.read_parquet(R / "trades_public.parquet")
    u = pd.read_parquet(R / "universe_public.parquet").set_index("pool_address")
    r4 = t[(t.rule == "R4") & (t.size_usd == 500.0)]
    on_time = r4[r4.lag_bars == 0].set_index("pool_address")
    late = r4[r4.lag_bars == 1].set_index("pool_address")
    if set(on_time.index) != set(late.index) or on_time.index.duplicated().any():
        raise SystemExit("on-time and 1 h-late trades are not one-per-pool on the same pools")
    pools = on_time.index
    alive = on_time.alive.astype(bool)
    gross = on_time.ret_gross > 0
    net = late.ret_net.reindex(pools) > 0
    got = {"n": len(pools), "alive": int(alive.sum()), "alive_gross_win": int((alive & gross).sum()),
           "gross_win": int(gross.sum()), "net_win": int(net.sum())}
    if got != EXPECT:
        raise SystemExit(f"hero counts do not reproduce the published numbers: {got} != {EXPECT}")

    days = u.days_to_last_trade.reindex(pools)
    days = np.where(alive, ALIVE_DAYS, np.round(days.fillna(0).to_numpy(), 1))
    df = pd.DataFrame({"id": [f"{a[:4]}…{a[-4:]}" for a in pools],
                       "dex": on_time.stratum.to_numpy(),
                       "f": alive.astype(int).to_numpy() | (gross.astype(int).to_numpy() << 1)
                            | (net.astype(int).to_numpy() << 2),
                       "days": days,
                       "net": np.round(late.ret_net.reindex(pools).to_numpy() * 1000).astype("int64")})
    df = df.sample(frac=1.0, random_state=7).reset_index(drop=True)  # fixed scatter across the field
    dexes = sorted(df.dex.unique())
    return {"version": 1, "rule": "R4", "size_usd": 500, "counts": got,
            "fields": {"f": "bit0 alive today, bit1 gross win on time, bit2 net win 1 h late",
                       "days": f"days from launch to last trade; {ALIVE_DAYS} = still trading",
                       "net": "net return 1 h late, x1000"},
            "dex": dexes, "id": df.id.tolist(), "d": [dexes.index(x) for x in df.dex],
            "f": df.f.astype(int).tolist(), "days": [float(x) if x % 1 else int(x) for x in df.days],
            "net": df.net.astype(int).tolist()}


def main() -> None:
    out = build()
    OUT.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    print(f"wrote {OUT.relative_to(ROOT)}: {OUT.stat().st_size / 1024:,.0f} KiB, counts {out['counts']}")


if __name__ == "__main__":
    sys.exit(main())
