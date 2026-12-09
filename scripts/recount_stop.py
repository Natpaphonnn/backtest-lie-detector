"""Prereg v2.3 §13.5: recount the stopping count N with the current (v2.3) k for every completed stage.

  .venv/bin/python scripts/recount_stop.py

Counts only (provisional D1 label + R4 entry executability at $500, both lags) from cached candles; no exit, no
price and no return is computed or printed. Does not touch the running pull's files; writes
data/results/stopping_recount.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard import universe as U  # noqa: E402
from graveyard.client import OnchainClient  # noqa: E402
from graveyard.fetch import Fetcher  # noqa: E402
from graveyard.report import cost_model  # noqa: E402
from graveyard.staged import StagedPull  # noqa: E402


def main() -> None:
    cal = json.loads((config.RESULTS_DIR / "calibration_age.json").read_text())
    f = Fetcher(client=OnchainClient(rpm=10))
    sp = StagedPull(f, config.WORK_DIR, cost_model(cal, "q50"), k_version=cal.get("version", "v2.2"))
    rows = []
    for rec in sp.state["stages"]:
        for attempt in range(5):  # the running pull may be rewriting eligible.parquet
            try:
                n = sp.count_n(rec["stage"])
                break
            except Exception:  # noqa: BLE001
                time.sleep(5)
        else:
            raise RuntimeError("could not read eligible.parquet")
        rows.append({"stage": rec["stage"], "windows_cum": rec["windows_cum"],
                     "N_logged": rec["N_survivors_executable_both_lags"], "k_logged": rec.get("k_version", "v2.2"),
                     "N_current_k": n, "k_current": sp.k_version, "stop_now": n >= U.TARGET_SURVIVORS})
    ext = int(cal.get("calls", 0)) + int(cal.get("diagnostic_calls", 0))
    out = {"stages": rows, "target": U.TARGET_SURVIVORS, "calls_for_recount": f.client.calls_made,
           "build_calls_incl_external": sp.state["calls_total"] - sp.state["calls_after_stop"] + ext,
           "pull_stopped": sp.state["stopped"], "rule": "prereg §13.5"}
    (config.RESULTS_DIR / "stopping_recount.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
