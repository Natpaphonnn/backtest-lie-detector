"""Run the whole pipeline (universe -> survival -> naive share -> k by age -> SOL -> report) on the fake API.
SYNTHETIC data, for tests only."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from graveyard.cache import Cache
from graveyard.client import OnchainClient
from graveyard.fetch import Fetcher
from graveyard.pipeline import calibrate_by_age, eligible, naive_universe_share, sol_reference, survival
from graveyard.report import build_report
from graveyard.universe import COHORT_START, DATA_DAYS_AFTER_LAUNCH, UniverseLog

from .fake_api import FakeSession


def run_fake_pipeline(tmp: Path, n_boot: int = 100, quick: bool = False, **pool_counts):
    sess = FakeSession(pd.Timestamp.now(tz="UTC"), fail_first=False, **pool_counts)
    f = Fetcher(client=OnchainClient(rpm=100_000, session=sess), cache=Cache(tmp / "cache"))
    cand = f.pools_multi(list(sess.pools)).assign(stratum="pumpswap")
    ulog = UniverseLog()
    uni = survival(f, eligible(f, cand, 250, ulog))
    uni = naive_universe_share(f, uni)
    cal = calibrate_by_age(f, min_pools=30)
    sol_pool, sol = sol_reference(f, COHORT_START, pd.Timestamp("2025-08-15", tz="UTC"))
    calls_before_backtest = len(sess.calls)

    def load(pool):
        t0 = pd.Timestamp(pool["pool_created_at"])
        return f.ohlcv_window(pool["pool_address"], t0.floor("h"), t0 + pd.Timedelta(DATA_DAYS_AFTER_LAUNCH, unit="D"))

    res = tmp / "results"
    meta = build_report(uni, load, cal, res, n_boot=n_boot, quick=quick,
                        provenance={"git_commit": "test", "prereg_v1": "v1", "prereg_v2": "v2", "prereg_v2_1": "v21"},
                        sol_ohlcv=sol, sol_pool=sol_pool)
    return {"session": sess, "fetcher": f, "universe": uni, "log": ulog.frame(), "calibration": cal,
            "results": res, "meta": meta, "calls_before_backtest": calls_before_backtest}
