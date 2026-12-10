"""Run the pre-registered backtests (prereg v1 + v2 amendment §10). Cache-only: no API calls.

Grid: rules R1-R4 x size {100, 500, 1000, 5000} x lag {0, 1} x k quartile {q25, q50, q75};
each run is summarised over costs {gross, net} x universe {survivors, all, gap} x top-5 {kept, removed}.
Waterfalls (primary: cluster bootstrap, D1 alive rule, k q50, dead exit = last price) for every rule x size,
plus secondaries for R4 $500: alive at t0+90d, per-pool bootstrap, dead exit = -100%, k q25/q75.

PUBLIC outputs (data/results/, committed — aggregates only, no prices or candles):
  grid.parquet, waterfall.parquet, trades_public.parquet (headline rule x size only; all trades -> work/), cohort.csv, haircut.csv, headline.json,
  universe_public.parquet, survivor_gap_v1.parquet, run_meta.json
Refuses to run unless the newest prereg tag is >= prereg-v2.3 and HEAD contains it (graveyard.gate), and the
staged pull (scripts/staged_pull.py) has stopped and finalized.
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
from graveyard.gate import check_gate  # noqa: E402
from graveyard.report import build_report  # noqa: E402
from graveyard.universe import DATA_DAYS_AFTER_LAUNCH  # noqa: E402



def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=config.ROOT).stdout.strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--quick", action="store_true", help="primary k and $500 only (dev)")
    args = ap.parse_args()

    newest = check_gate(config.ROOT)
    if "§2.3 decision:" not in (config.ROOT / "notes" / "prereg.md").read_text():
        sys.exit("prereg §9 has no '§2.3 decision:' entry yet.")
    summary_path = config.RESULTS_DIR / "sampling_summary.json"
    if not summary_path.exists() or not json.loads(summary_path.read_text()).get("stopped"):
        sys.exit("the staged pull has not stopped/finalized (prereg §12.2) — run scripts/staged_pull.py first.")
    sampling = json.loads(summary_path.read_text())

    uni = pd.read_parquet(config.WORK_DIR / "universe.parquet")
    ulog_path = config.WORK_DIR / "universe_log.parquet"
    ulog = pd.read_parquet(ulog_path) if ulog_path.exists() else None
    cal = json.loads((config.RESULTS_DIR / "calibration_age.json").read_text())
    sol_path = config.WORK_DIR / "sol_ohlcv.parquet"
    sol = pd.read_parquet(sol_path) if sol_path.exists() else None
    sol_ref = config.RESULTS_DIR / "sol_reference.json"
    sol_pool = json.loads(sol_ref.read_text())["pool_address"] if sol_ref.exists() else None
    cache = Cache()
    ohlcv: dict[str, pd.DataFrame] = {}

    def load(pool: dict) -> pd.DataFrame:
        a = pool["pool_address"]
        if a not in ohlcv:
            t0 = pd.Timestamp(pool["pool_created_at"])
            s, e = t0.floor("h"), t0 + pd.Timedelta(DATA_DAYS_AFTER_LAUNCH, unit="D")
            df = cache.read("ohlcv", f"{a}_hour1_{int(s.timestamp())}_{int(e.timestamp())}")
            if df is None:
                raise FileNotFoundError(f"OHLCV not cached for {a}")
            ohlcv[a] = df
        return ohlcv[a]

    prov = {"git_commit": git("rev-parse", "HEAD"), "prereg_v1": git("rev-list", "-n", "1", "prereg-v1"),
            "prereg_v2": git("rev-list", "-n", "1", "prereg-v2"),
            "prereg_v2_1": git("rev-list", "-n", "1", "prereg-v2.1"),
            "prereg_v2_2": git("rev-list", "-n", "1", "prereg-v2.2"),
            "prereg_v2_3": git("rev-list", "-n", "1", "prereg-v2.3"), "prereg_newest": newest}
    meta = build_report(uni, load, cal, config.RESULTS_DIR, args.n_boot, args.quick, prov, sol, sol_pool,
                        ulog=ulog, sampling=sampling, private_dir=config.WORK_DIR)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
