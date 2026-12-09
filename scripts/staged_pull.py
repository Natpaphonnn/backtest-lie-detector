"""Full staged universe pull (prereg §12.2, §12.7). Resumable; <= 200 RPM; never computes returns.

  .venv/bin/python scripts/staged_pull.py            # calibrate k (once), run stages until the stopping rule fires,
                                                     # then label everything once at S and finalize
  .venv/bin/python scripts/staged_pull.py --status   # print the stage table (counts only)

PRIVATE outputs (data/cache/work/, gitignored): staged/*, universe.parquet, universe_log.parquet, sol_ohlcv.parquet
PUBLIC outputs (data/results/): calibration_age.json, sampling_summary.json (counts only), sol_reference.json
Does not run backtests and does not compute or print any return.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graveyard import config  # noqa: E402
from graveyard import universe as U  # noqa: E402
from graveyard.fetch import Fetcher  # noqa: E402
from graveyard.pipeline import calibrate_by_age_live  # noqa: E402
from graveyard.report import cost_model  # noqa: E402
from graveyard.staged import StagedPull  # noqa: E402

log = logging.getLogger("staged_pull")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()
    res, work = config.RESULTS_DIR, config.WORK_DIR
    res.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(work / "staged_pull.log")])
    if args.status:
        p = work / "staged" / "state.json"
        print(p.read_text() if p.exists() else "no staged pull yet")
        return
    if not config.has_key():
        sys.exit("needs the Analyst key in COINGECKO_API_KEY (.env)")
    f = Fetcher()
    log.info("client RPM cap: %s", f.client.rpm if hasattr(f.client, "rpm") else config.DEFAULT_RPM)

    cal_path = res / "calibration_age.json"
    if not cal_path.exists():  # calibrated once, before stage 1 (the stopping count needs the q50 k); §13.1
        cal = calibrate_by_age_live(f)
        cal_path.write_text(json.dumps(cal, indent=2))
        log.info("k by age: %s", {b: (v.get("n"), round(v.get("q50", float("nan")), 5)) for b, v in cal["buckets"].items()})
    cal = json.loads(cal_path.read_text())

    sp = StagedPull(f, work, cost_model(cal, "q50"), k_version=cal.get("version", "v2.2"))
    # §13.4: calibration / diagnostic calls made outside this pull count toward the 120k build cap
    sp.state["calls_external"] = max(sp.state.get("calls_external", 0),
                                     int(cal.get("calls", 0)) + int(cal.get("diagnostic_calls", 0)))
    if cal_path.exists() and sp.state["calls_total"] == 0:
        sp.state["calls_total"] = f.client.calls_made  # count the calibration calls as build calls
        sp._calls_seen = f.client.calls_made
    state = sp.run()
    log.info("stopped: %s after %d windows, %d build calls", state["stopped"], sp.windows_drawn, sp.build_calls)

    end = U.COHORT_END + pd.Timedelta(U.DATA_DAYS_AFTER_LAUNCH + 1, unit="D")
    uni = sp.finalize(sol_window=(U.COHORT_START, end))
    uni.to_parquet(work / "universe.parquet", index=False)
    ulog = pd.read_parquet(sp.dir / "ulog.parquet") if (sp.dir / "ulog.parquet").exists() else pd.DataFrame()
    unres = pd.read_parquet(sp.dir / "unresolved.parquet") if (sp.dir / "unresolved.parquet").exists() else None
    if unres is not None and len(unres):
        ulog = pd.concat([ulog, pd.DataFrame({"pool_address": unres["pool_address"],
                                              "stratum": unres["pool_dex"].map(U.DEX_TO_STRATUM),
                                              "status": "unresolved_pools_multi"})], ignore_index=True)
    ulog.to_parquet(work / "universe_log.parquet", index=False)
    if (sp.dir / "sol_ohlcv.parquet").exists():
        pd.read_parquet(sp.dir / "sol_ohlcv.parquet").to_parquet(work / "sol_ohlcv.parquet", index=False)
        (res / "sol_reference.json").write_text(json.dumps({"pool_address": sp.state.get("sol_reference_pool")}))
    summary = sp.public_summary()
    summary["cohort_pools"] = int(len(uni))
    summary["cohort_by_stratum"] = uni.groupby("stratum").size().to_dict()
    summary["sampling_log"] = ulog.groupby(["stratum", "status"]).size().rename("pools").reset_index().to_dict("records")
    (res / "sampling_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    sp._tick("final")
    log.info("finalized: %d pools; calls total %d (after stop %d)", len(uni), sp.state["calls_total"],
             sp.state["calls_after_stop"])


if __name__ == "__main__":
    main()
