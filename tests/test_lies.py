import numpy as np
import pandas as pd
import pytest

from graveyard.lies import (MIN_N, Resampler, _mean_drop_top, _weighted_median, attribution, combo_values,
                            executable_pairs, fallback_headline, sol_relative, stat, waterfall)


def test_mean_drop_top_respects_multiplicity():
    r = np.array([5.0, 1.0, 0.0, -1.0])
    w = np.array([[1, 1, 1, 1], [3, 1, 1, 1], [0, 0, 2, 2]])
    out = _mean_drop_top(r, r, w, drop=2)
    assert out[0] == pytest.approx((0 - 1) / 2)          # drop 5 and 1
    assert out[1] == pytest.approx((5 + 1 + 0 - 1) / 4)  # 5 appears 3x: drop two copies of 5
    assert out[2] == pytest.approx(-1.0)                 # drop both copies of 0
    assert _mean_drop_top(r, r, np.ones((1, 4), int), 0)[0] == pytest.approx(1.25)


def test_top_one_percent_rounds_up_per_resample():
    r = np.arange(250, dtype=float)                       # n=250 -> ceil(2.5) = 3 removed
    w1 = np.ones((1, 250), int)
    assert _mean_drop_top(r, r, w1, "1pct")[0] == pytest.approx(np.arange(247).mean())
    w2 = np.ones((1, 250), int); w2[0, :50] = 0           # n=200 -> 2 removed
    assert _mean_drop_top(r, r, w2, "1pct")[0] == pytest.approx(np.arange(50, 248).mean())


def test_weighted_median():
    x = np.array([3.0, 1.0, 2.0, 10.0])
    w = np.array([[1, 1, 1, 1], [0, 1, 0, 5], [1, 0, 0, 0]])
    m = _weighted_median(x, w)
    assert m[0] == 2.0 and m[1] == 10.0 and m[2] == 3.0


def _universe(n_clusters=20, per=3):
    rows = []
    for c in range(n_clusters):
        for j in range(per):
            rows.append({"pool_address": f"p{c}_{j}", "stratum": "s" if c % 2 else "t", "cluster": f"c{c}"})
    return pd.DataFrame(rows)


def test_cluster_resampler_moves_whole_clusters():
    u = _universe()
    rs = Resampler(u, n_boot=200, unit="cluster")
    for c in range(20):
        cols = [rs.pos[f"p{c}_{j}"] for j in range(3)]
        assert (rs.W[:, cols] == rs.W[:, cols[:1]]).all()
    s_cols = [rs.pos[a] for a in u[u.stratum == "s"].pool_address]
    assert (rs.W[:, s_cols].sum(axis=1) == len(s_cols)).all()


def _runs(seed=0, n_clusters=60):
    rng = np.random.default_rng(seed)
    u = _universe(n_clusters=n_clusters, per=3)
    n = len(u)
    alive = rng.random(n) < 0.4
    gross = np.where(alive, rng.normal(0.3, 0.2, n), rng.normal(-0.8, 0.1, n))
    t0 = u.assign(alive=alive, ret_gross=gross, ret_net=gross - 0.05 - 0.1 * (~alive),
                  stopped_trading_before_exit=~alive, executable=True)
    t1 = t0.assign(ret_net=t0.ret_net - 0.02, ret_gross=t0.ret_gross - 0.01)
    return u, {0: t0, 1: t1}


def test_not_estimable_below_min_n():
    u = _universe(n_clusters=4, per=2)
    t = u.assign(alive=True, ret_net=0.1, ret_gross=0.1, stopped_trading_before_exit=False)
    wf = waterfall({0: t, 1: t}, Resampler(u, n_boot=50))
    assert len(t) < MIN_N and not wf["estimable"].any() and wf["estimate"].isna().all()


def test_waterfall_v21_structure_and_paired_steps():
    u, runs = _runs()
    wf = waterfall(runs, Resampler(u, n_boot=300))
    levels = wf[wf.kind == "level"].reset_index(drop=True)
    assert list(levels.correction.fillna("naive")) == ["naive", "dead_pools", "costs", "late_1h"]
    assert levels.label.iloc[-1].endswith("= after all three corrections (pre-registered)")
    t0, t1 = runs[0], runs[1]
    assert levels.estimate.iloc[0] == pytest.approx(t0.ret_gross[t0.alive].mean())
    assert levels.estimate.iloc[3] == pytest.approx(t1.ret_net.mean())
    # each fixed-order step change lies within its min-max whisker over the 6 orderings
    for _, r in levels.iloc[1:].iterrows():
        assert r.whisker_min - 1e-12 <= r.delta_estimate <= r.whisker_max + 1e-12
    frag = wf[wf.kind == "fragility"]
    assert len(frag) == 2 and (frag.delta_estimate < 0).all()   # removing winners lowers the mean
    assert (levels.indicative == (levels.n < 100)).all()


def test_shapley_efficiency_and_symmetry():
    u, runs = _runs(1)
    rs = Resampler(u, n_boot=200)
    vals = combo_values(runs, rs)
    a = attribution(vals)
    naive = vals[frozenset()][0]
    honest = vals[frozenset({"dead_pools", "costs", "late_1h"})][0]
    assert a.shapley_estimate.sum() == pytest.approx(honest - naive)
    # same identity inside every bootstrap resample (paired)
    boot_sum = sum(np.mean([vals[frozenset(p[:p.index(c)]) | {c}][1] - vals[frozenset(p[:p.index(c)])][1]
                            for p in __import__("itertools").permutations(("dead_pools", "costs", "late_1h"))],
                           axis=0) for c in ("dead_pools", "costs", "late_1h"))
    np.testing.assert_allclose(boot_sum, vals[frozenset({"dead_pools", "costs", "late_1h"})][1] - vals[frozenset()][1])


def test_executable_pairs_removes_pool_from_all_lags():
    u, runs = _runs()
    r0 = runs[0].copy(); r0.loc[0, "executable"] = False
    out, counts = executable_pairs({0: r0, 1: runs[1]})
    bad = r0.loc[0, "pool_address"]
    assert counts["not_executable_pools"] == 1
    assert bad not in set(out[0].pool_address) and bad not in set(out[1].pool_address)


def test_median_stat_and_hit():
    u, runs = _runs()
    rs = Resampler(u, n_boot=100)
    p, b, n = stat(runs[0], rs, "ret_net", value="median")
    assert p == pytest.approx(np.sort(runs[0].ret_net.to_numpy())[(len(runs[0]) - 1) // 2])
    ph, _, _ = stat(runs[0], rs, "ret_net", value="hit")
    assert ph == pytest.approx((runs[0].ret_net > 0).mean())


def test_sol_relative():
    H = 3600
    base = int(pd.Timestamp("2025-05-01", tz="UTC").timestamp())
    sol = pd.DataFrame({"ts": base + H * np.arange(10), "open": 100.0 + 10 * np.arange(10),
                        "close": 105.0 + 10 * np.arange(10)})
    t = pd.DataFrame({"entry_ts": [pd.Timestamp(base, unit="s", tz="UTC")],
                      "exit_ts": [pd.Timestamp(base + 5 * H, unit="s", tz="UTC")],
                      "ret_gross": [0.5], "ret_net": [0.5]})
    out = sol_relative(t, sol)
    assert out.r_sol.iloc[0] == pytest.approx(150 / 100 - 1)
    assert out.ret_net.iloc[0] == pytest.approx(0.0)       # token +50% while SOL +50% -> 0 relative


def test_fallback_headline():
    t = pd.DataFrame({"ret_net": [2.0, 1.0, 0.5, 0.2, 0.1, -0.5, -0.9, -1.0],
                      "stopped_trading_before_exit": [0, 0, 0, 0, 0, 1, 1, 0]})
    h = fallback_headline(t)
    assert h["share_stopped_before_exit"] == pytest.approx(2 / 8)
    assert h["mean_without_top5"] == pytest.approx((-0.5 - 0.9 - 1.0) / 3)
