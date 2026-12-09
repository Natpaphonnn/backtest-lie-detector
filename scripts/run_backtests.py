"""Run the pre-registered backtests on the built universe (notes/prereg.md §5–§7). Cache-only: no API calls.

Primary config: size $500, slippage x1, dead exit = last price. Secondary configs vary ONE thing at a time:
size {100, 1000, 5000}; slippage {x0.5, x2}; dead exit = total loss.
Outputs (data/results/): trades.parquet, gap.parquet (pooled + per stratum), run_meta.json

Refuses to run until prereg §9 records the §2.3 discovery-source decision.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard.cache import Cache  # noqa: E402
from graveyard.costs import CostModel  # noqa: E402
from graveyard.engine import RULES, run_rule  # noqa: E402
from graveyard.stats import survivor_gap  # noqa: E402
from graveyard.universe import DATA_DAYS_AFTER_LAUNCH  # noqa: E402

PRIMARY = {"size_usd": 500.0, "slippage_mult": 1.0, "dead_exit": "last_price"}
SECONDARY = ([{"size_usd": s} for s in (100.0, 1000.0, 5000.0)]
             + [{"slippage_mult": m} for m in (0.5, 2.0)]
             + [{"dead_exit": "total_loss"}])


def config_id(c: dict) -> str:
    return f"size{int(c['size_usd'])}_slip{c['slippage_mult']}_{c['dead_exit']}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--primary-only", action="store_true")
    args = ap.parse_args()

    prereg = (config.ROOT / "notes" / "prereg.md").read_text()
    if "§2.3 decision:" not in prereg:
        sys.exit("prereg §9 has no '§2.3 decision:' entry yet — run scripts/probe_megafilter.py and log it first.")

    res = config.RESULTS_DIR
    uni = pd.read_parquet(res / "universe.parquet")
    k = json.loads((res / "calibration.json").read_text())["k_reserve_per_24h_volume"]
    cache = Cache()

    ohlcv: dict[str, pd.DataFrame] = {}

    def load(pool: dict) -> pd.DataFrame:
        a = pool["pool_address"]
        if a not in ohlcv:
            t0 = pd.Timestamp(pool["pool_created_at"])
            start, end = t0.floor("h"), t0 + pd.Timedelta(days=DATA_DAYS_AFTER_LAUNCH)
            key = f"{a}_hour1_{int(start.timestamp())}_{int(end.timestamp())}"
            df = cache.read("ohlcv", key)
            if df is None:
                raise FileNotFoundError(f"OHLCV not cached for {a}; run build_universe first")
            ohlcv[a] = df
        return ohlcv[a]

    configs = [PRIMARY] + ([] if args.primary_only else [{**PRIMARY, **s} for s in SECONDARY])
    trades_all, gaps = [], []
    for c in configs:
        cid = config_id(c)
        cm = CostModel(k=k, slippage_mult=c["slippage_mult"])
        for rule in RULES.values():
            tr = run_rule(uni, load, rule, cm, c["size_usd"], c["dead_exit"])
            if tr.empty:
                print(f"{cid} {rule.id}: no trades")
                continue
            tr["config"] = cid
            trades_all.append(tr)
            scopes = [("pooled", uni, tr)] + [(s, uni[uni.stratum == s], tr[tr.stratum == s])
                                              for s in sorted(uni.stratum.unique())]
            for scope, u, t in scopes:
                if t.empty:
                    continue
                g = survivor_gap(u, t, n_boot=args.n_boot)
                g["rule"], g["config"], g["scope"] = rule.id, cid, scope
                g["n_all"], g["n_survivors"] = g.attrs["n_all"], g.attrs["n_survivors"]
                gaps.append(g)
            print(f"{cid} {rule.id}: {len(tr)} trades", flush=True)

    pd.concat(trades_all, ignore_index=True).to_parquet(res / "trades.parquet", index=False)
    pd.concat(gaps, ignore_index=True).to_parquet(res / "gap.parquet", index=False)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=config.ROOT).stdout.strip()
    meta = {"git_commit": commit, "prereg_tag": "prereg-v1", "k": k, "n_pools": int(len(uni)),
            "n_alive": int(uni["alive"].sum()), "snapshot_at": str(uni["snapshot_at"].iloc[0]),
            "n_boot": args.n_boot, "configs": [config_id(c) for c in configs],
            "run_at": pd.Timestamp.now(tz="UTC").isoformat()}
    (res / "run_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
