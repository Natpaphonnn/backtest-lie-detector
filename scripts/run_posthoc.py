"""POST-HOC run of the tradable-print exit (prereg §9 D3). Runs ONCE; cache-only, no API calls.

Scope (fixed before the run): the headline configuration only, R4 at the headline size ($500), k at q50, both lags,
on exactly the pre-registered paired, executable trades (same entries, cohort, alive rule and cluster bootstrap).

Refuses to run unless HEAD contains the tag `posthoc-v1`, or if any *_posthoc output already exists (no second
version). Writes only data/results/{waterfall_posthoc.parquet, grid_posthoc.parquet, headline_posthoc.json}.
The pre-registered files are never touched.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard.cache import Cache  # noqa: E402
from graveyard.posthoc import OUT, POSTHOC_TAG, build_posthoc  # noqa: E402
from graveyard.universe import DATA_DAYS_AFTER_LAUNCH  # noqa: E402


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=config.ROOT)


def gate(res: Path) -> str:
    tag = git("rev-list", "-n", "1", POSTHOC_TAG)
    if tag.returncode or not tag.stdout.strip():
        sys.exit(f"tag {POSTHOC_TAG} not found: commit the rule and its tests and tag them first.")
    if git("merge-base", "--is-ancestor", tag.stdout.strip(), "HEAD").returncode:
        sys.exit(f"HEAD does not contain {POSTHOC_TAG}.")
    done = [f for f in OUT if (res / f).exists()]
    if done:
        sys.exit(f"post-hoc outputs already exist ({', '.join(done)}): it runs once, no second version.")
    return tag.stdout.strip()


def main() -> None:
    res = config.RESULTS_DIR
    tag_commit = gate(res)
    cal = json.loads((res / "calibration_age.json").read_text())
    uni = pd.read_parquet(config.WORK_DIR / "universe.parquet")
    cache, memo = Cache(), {}

    def load(pool: dict) -> pd.DataFrame:
        a = pool["pool_address"]
        if a not in memo:
            t0 = pd.Timestamp(pool["pool_created_at"])
            s, e = t0.floor("h"), t0 + pd.Timedelta(DATA_DAYS_AFTER_LAUNCH, unit="D")
            memo[a] = cache.read("ohlcv", f"{a}_hour1_{int(s.timestamp())}_{int(e.timestamp())}")
        return memo[a]

    out = build_posthoc(uni, load, cal, res, 2000, {"tag_commit": tag_commit,
                                                    "run_commit": git("rev-parse", "HEAD").stdout.strip()})
    print(json.dumps({k: out[k] for k in ("same_trades_as_preregistered", "n_trades", "stranded_share", "rows",
                                          "mean_plausible")}, indent=2, default=str))


if __name__ == "__main__":
    main()
