"""Staged pull (prereg §12.2, §12.7), pre-T_d qualification (§12.1), k merge rule (§12.5), IPW (§12.4).
All data SYNTHETIC (tests/fixtures/fake_api.py)."""
import numpy as np
import pandas as pd
import pytest

from graveyard import universe as U
from graveyard.cache import Cache
from graveyard.client import OnchainClient
from graveyard.costs import CostModel
from graveyard.fetch import Fetcher
from graveyard.pipeline import RelabelError, merge_thin_buckets, survival
from graveyard.staged import StagedPull
from tests.fixtures.fake_api import FakeSession

H = pd.Timedelta(1, unit="h")


def test_stage_windows_are_d2_then_disjoint_fixed_draws():
    s1, s2, s3 = U.stage_windows(1), U.stage_windows(2), U.stage_windows(3)
    assert s1 == U.sample_minutes(200)
    assert len(set(s1) | set(s2) | set(s3)) == 600
    assert U.stage_windows(2) == s2                         # deterministic
    assert all(U.COHORT_START <= t < U.COHORT_END for t in s1 + s2 + s3)


def test_qualifies_only_before_decision_time():
    t0 = pd.Timestamp("2025-05-03T14:10:00Z")              # T_d = 16:00
    assert U.qualifies(pd.Timestamp("2025-05-03T14:09:00Z"), t0)    # created within the window minute
    assert U.qualifies(pd.Timestamp("2025-05-03T15:59:00Z"), t0)
    assert not U.qualifies(pd.Timestamp("2025-05-03T16:00:00Z"), t0)
    assert not U.qualifies(pd.Timestamp("2025-05-03T14:08:00Z"), t0)  # window before launch
    assert not U.qualifies(pd.Timestamp("2025-07-01T00:30:00Z"), pd.Timestamp("2025-07-01T00:10:00Z"))  # not cohort


def test_merge_thin_buckets_up_then_down():
    r = {"0-6h": [1.0] * 60, "6-24h": [2.0] * 10, "24-48h": [3.0] * 20, "2-7d": [4.0] * 30,
         "7-30d": [5.0] * 70, "30d+": [6.0] * 5}
    m = merge_thin_buckets(r, 50)
    assert m["0-6h"]["merged_with"] == [] and m["0-6h"]["q50"] == 1.0
    assert m["6-24h"]["merged_with"] == ["24-48h", "2-7d"] and m["6-24h"]["n"] == 60   # merged until >= 50
    assert m["2-7d"]["q50"] == m["6-24h"]["q50"] == 3.5                                  # median of the union
    assert m["30d+"]["merged_with"] == ["7-30d"] and m["30d+"]["n"] == 75                # oldest thin -> downward
    assert merge_thin_buckets({"0-6h": [1.0] * 10}, 50)["30d+"]["n"] == 10               # all thin -> one group


def test_ipw_weights():
    w = U.ipw_weights([1, 10, 100, 0], windows_drawn=200, cap_q=1.0)
    assert w[0] == pytest.approx(U.COHORT_MINUTES / 200) and w[3] == w[0]                # A floored at 1
    assert w[1] == pytest.approx(U.COHORT_MINUTES / 2000)
    assert np.all(U.ipw_weights(np.arange(1, 200), 200) <= np.quantile(U.COHORT_MINUTES / (200 * np.arange(1, 200)), 0.99) + 1e-9)


def _setup(tmp_path, **counts):
    sess = FakeSession(pd.Timestamp.now(tz="UTC"), fail_first=False, **counts)
    f = Fetcher(client=OnchainClient(rpm=100_000, session=sess), cache=Cache(tmp_path / "cache"))
    t0s = sorted(p["t0"] for p in sess.pools.values())
    # window 30 min after launch i catches pools i and i-1 before their T_d
    win = {s: [(t0s[2 * s - 1] + pd.Timedelta(30, unit="min")).floor("min")] for s in range(1, 5)}
    return sess, f, win


def test_staged_pull_stops_on_survivor_count_and_resumes(tmp_path):
    sess, f, win = _setup(tmp_path, n_alive=4, n_dead=4, n_tiny=0)
    sp = StagedPull(f, tmp_path / "work", CostModel(k=1.0), target=4, stage_windows=win.__getitem__)
    st = sp.run()
    assert st["stopped"] == "N >= 4" and len(st["stages"]) == 2
    assert [s["N_survivors_executable_both_lags"] for s in st["stages"]] == [2, 4]
    assert st["calls_total"] == len(sess.calls)                       # every API call counted
    elig = pd.read_parquet(sp.dir / "eligible.parquet")
    assert not {"ret_net", "ret_gross", "exit_mid", "entry_mid", "proceeds_usd"} & set(elig.columns)  # no returns
    # resume: a new instance on the same work dir does nothing more and makes no calls
    n_calls = len(sess.calls)
    sp2 = StagedPull(f, tmp_path / "work", CostModel(k=1.0), target=4, stage_windows=win.__getitem__)
    assert sp2.run()["stopped"] == "N >= 4" and len(sess.calls) == n_calls


def test_staged_pull_window_and_call_caps(tmp_path):
    _, f, win = _setup(tmp_path, n_alive=4, n_dead=4, n_tiny=0)
    st = StagedPull(f, tmp_path / "w1", CostModel(k=1.0), target=99, max_windows=2,
                    stage_windows=win.__getitem__).run()
    assert st["stopped"] == "windows >= 2" and len(st["stages"]) == 2
    st = StagedPull(f, tmp_path / "w2", CostModel(k=1.0), target=99, max_calls=1,
                    stage_windows=win.__getitem__).run()
    assert st["stopped"] == "calls >= 1" and len(st["stages"]) == 1


def test_finalize_labels_once_at_S_and_guards_relabel(tmp_path):
    sess, f, win = _setup(tmp_path, n_alive=4, n_dead=4, n_tiny=0)
    sp = StagedPull(f, tmp_path / "work", CostModel(k=1.0), target=4, stage_windows=win.__getitem__)
    sp.run()
    uni = sp.finalize()
    S = pd.Timestamp(sp.state["S"])
    assert (pd.to_datetime(uni["snapshot_at"], utc=True) == S).all()
    assert {"alive", "alive_100", "alive_1000", "alive_10000", "in_megafilter", "active_minutes_pre_td"} <= set(uni)
    assert not {"prov_alive", "exec_lag0", "exec_lag1"} & set(uni)       # provisional labels never leave the pull
    assert (uni["windows_drawn"] == 2).all() and uni["cluster"].str.startswith("pumpswap|").all()
    with pytest.raises(RelabelError):
        survival(f, uni, snapshot=S + H)
    survival(f, uni, snapshot=S)                                       # same S is allowed (idempotent rerun)
    summ = sp.public_summary()
    assert summ["windows_drawn"] == 2 and summ["usdc_usdt_quoted_pools"] == 0 and summ["stopped"] == "N >= 4"
