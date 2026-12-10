"""Run the whole pipeline (universe -> survival -> naive share -> pre-T_d activity -> k by age -> SOL -> report)
on the fake API. SYNTHETIC data, for tests only."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from graveyard.cache import Cache
from graveyard.client import OnchainClient
from graveyard.fetch import Fetcher
from graveyard.pipeline import (calibrate_by_age, calibrate_by_age_live, with_v22_sensitivity, eligible, naive_universe_share, pre_td_activity, sol_reference,
                                survival)
from graveyard.report import build_report
from graveyard.universe import COHORT_START, DATA_DAYS_AFTER_LAUNCH, UniverseLog

from .fake_api import FakeSession


def run_fake_pipeline(tmp: Path, n_boot: int = 100, quick: bool = False, cal_override: dict | None = None,
                      **pool_counts):
    sess = FakeSession(pd.Timestamp.now(tz="UTC"), fail_first=False, **pool_counts)
    f = Fetcher(client=OnchainClient(rpm=100_000, session=sess), cache=Cache(tmp / "cache"))
    cand = f.pools_multi(list(sess.pools)).assign(stratum="pumpswap")
    ulog = UniverseLog()
    uni = survival(f, eligible(f, cand, None, ulog))
    uni = naive_universe_share(f, uni)
    uni["active_minutes_pre_td"] = pre_td_activity(f, uni).to_numpy()
    uni["windows_drawn"] = 200
    cal = cal_override or with_v22_sensitivity(calibrate_by_age_live(f), calibrate_by_age(f, min_pools=60))
    sol_pool, sol = sol_reference(f, COHORT_START, pd.Timestamp("2025-08-15", tz="UTC"))
    calls_before_backtest = len(sess.calls)

    def load(pool):
        t0 = pd.Timestamp(pool["pool_created_at"])
        return f.ohlcv_window(pool["pool_address"], t0.floor("h"), t0 + pd.Timedelta(DATA_DAYS_AFTER_LAUNCH, unit="D"))

    res = tmp / "results"
    lg = pd.concat([ulog.frame(), pd.DataFrame([{"pool_address": "Gone" + "g" * 30, "stratum": "pumpswap",
                                                 "status": "no_ohlcv"}])], ignore_index=True)
    meta = build_report(uni, load, cal, res, n_boot=n_boot, quick=quick,
                        provenance={"git_commit": "test", "prereg_v1": "v1", "prereg_v2": "v2", "prereg_v2_1": "v21",
                                    "prereg_v2_2": "v22", "prereg_v2_3": "v23"},
                        sol_ohlcv=sol, sol_pool=sol_pool, ulog=lg,
                        sampling={"unresolved_pools": 3, "windows_drawn": 200, "stopped": "N >= 100",
                                  "truncated_windows": 1, "usdc_usdt_quoted_pools": 0, "snapshot_S": "x"})
    return {"session": sess, "fetcher": f, "universe": uni, "log": ulog.frame(), "calibration": cal,
            "results": res, "meta": meta, "calls_before_backtest": calls_before_backtest, "load": load}
