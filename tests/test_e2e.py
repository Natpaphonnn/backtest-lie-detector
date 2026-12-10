"""End-to-end, network-free (SYNTHETIC fake API): client retry -> cache -> eligibility -> survival -> naive share ->
k by age -> SOL reference -> all rules x sizes x lags x k -> waterfall / Shapley / grid / bracket -> public files."""
import json

import pandas as pd
import pytest

from graveyard.cache import Cache
from graveyard.client import OnchainClient
from graveyard.fetch import Fetcher
from graveyard.pipeline import discover_trades
from tests.fixtures.fake_api import FakeSession
from tests.fixtures.fake_pipeline import run_fake_pipeline

N_ALIVE, N_DEAD, N_TINY = 36, 44, 3


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("e2e")
    return run_fake_pipeline(tmp, n_boot=100, n_alive=N_ALIVE, n_dead=N_DEAD, n_tiny=N_TINY)


def test_client_retries_429(tmp_path, monkeypatch):
    monkeypatch.setenv("COINGECKO_API_KEY", "")
    monkeypatch.setattr(OnchainClient, "_backoff", staticmethod(lambda attempt, retry_after: None))
    sess = FakeSession(pd.Timestamp.now(tz="UTC"), fail_first=True)
    f = Fetcher(client=OnchainClient(rpm=10_000, session=sess), cache=Cache(tmp_path))
    f.pools_multi(list(sess.pools)[:3])
    assert len(sess.calls) == 2 and sess.calls[0] == sess.calls[1]


def test_universe_survival_and_naive_share(run):
    uni, log = run["universe"], run["log"]
    assert (log["status"] == "low_launch_volume").sum() == N_TINY
    assert len(uni) == N_ALIVE + N_DEAD
    assert uni["alive"].sum() == N_ALIVE and uni["alive_t90"].sum() >= N_ALIVE
    assert not uni["missing"].any()
    # fake megafilter returns alive cohort pools only (mimics D2)
    assert uni.loc[uni.alive, "in_megafilter"].all() and not uni.loc[~uni.alive, "in_megafilter"].any()
    snap = run["fetcher"].cache.read("snapshot", "S")
    assert snap is not None and str(snap["snapshot_at"].iloc[0]) == str(uni["snapshot_at"].iloc[0])


def test_k_by_age_calibration_merges_thin_bucket(run):
    b = run["calibration"]["buckets"]
    assert {k: round(b[k]["q50"], 3) for k in b} == {"0-6h": 0.05, "6-24h": 0.1, "24-48h": 0.2, "2-7d": 0.2,
                                                     "7-30d": 0.5, "30d+": 1.0}
    assert b["24-48h"]["n_own"] < 50 and b["24-48h"]["merged_with"] == ["2-7d"]
    assert b["24-48h"]["n"] == b["24-48h"]["n_own"] + b["2-7d"]["n_own"]
    assert run["calibration"]["version"] == "v2.3" and run["calibration"]["sensitivity_v2_2"]["buckets"]
    wf = pd.read_parquet(run["results"] / "waterfall.parquet")
    assert "k_v2_2" in set(wf["variant"])                     # prereg §13.3 named sensitivity


def test_backtests_use_cache_only_and_write_public_files(run):
    res = run["results"]
    for name in ("grid.parquet", "waterfall.parquet", "shapley.parquet", "bracket.parquet", "trades_public.parquet",
                 "universe_public.parquet", "cohort.csv", "win_rate_table.csv", "executability.csv", "headline.json",
                 "run_meta.json", "survivor_gap_v1.parquet"):
        assert (res / name).exists(), name
    assert len(run["session"].calls) == run["calls_before_backtest"], "backtests must not call the API"
    # no prices / candles in public files
    tp = pd.read_parquet(res / "trades_public.parquet")
    assert not {"entry_mid", "exit_mid", "tokens", "open", "close"} & set(tp.columns)
    assert not {"reserve_usd", "now_reserve_usd", "vol30_now_usd"} & set(pd.read_csv(res / "cohort.csv").columns)


def test_waterfall_and_attribution_consistent(run):
    wf = pd.read_parquet(run["results"] / "waterfall.parquet")
    p = wf[(wf.variant == "primary") & (wf.rule == "R4") & (wf.size_usd == 500.0)]
    lv = p[p.kind == "level"].sort_values("step")
    assert len(lv) == 4 and len(p[p.kind == "fragility"]) == 2
    assert lv["estimable"].all()                                   # 36 survivors, 80 pools >= 30
    honest_minus_naive = lv.estimate.iloc[-1] - lv.estimate.iloc[0]
    sh = pd.read_parquet(run["results"] / "shapley.parquet")
    s = sh[(sh.rule == "R4") & (sh.size_usd == 500.0) & (sh.variant == "primary")]
    assert s.shapley_estimate.sum() == pytest.approx(honest_minus_naive)
    assert {"primary", "naive_alive_t90", "naive_in_megafilter", "pool_bootstrap", "dead_exit_total_loss", "k_q25", "k_q75",
            "sol_relative"} <= set(wf.variant)
    assert "flat_fee_0.25" not in set(wf.variant)                     # D3: withdrawn (null fees -> identical)
    # dead pools make the hold baseline worse in this synthetic cohort
    assert lv.delta_estimate.iloc[1] < 0


def test_bracket_order_and_executability(run):
    br = pd.read_parquet(run["results"] / "bracket.parquet")
    r = br[(br.rule == "R4") & (br.size_usd == 500.0)].set_index("bound")["estimate"]
    assert r["net_dead_minus_100"] <= r["net"] <= r["gross"]
    ex = pd.read_csv(run["results"] / "executability.csv")
    big = ex[(ex.rule == "R4") & (ex.size_usd == 5000.0)].iloc[0]
    small = ex[(ex.rule == "R4") & (ex.size_usd == 100.0)].iloc[0]
    assert big.not_executable_pools >= small.not_executable_pools


def test_grid_has_fragility_and_indicative_flags(run):
    g = pd.read_parquet(run["results"] / "grid.parquet")
    assert set(g["drop"]) == {"0", "5", "1pct"}
    assert {"mean", "hit", "median"} <= set(g.metric)
    assert set(g.k_q) == {"q25", "q50", "q75"}
    surv = g[(g.universe == "survivors") & g.estimable]
    assert (surv.indicative == (surv.n < 100)).all()


def test_headline_and_meta(run):
    h = json.loads((run["results"] / "headline.json").read_text())
    assert h["naive_share_alive"] == 1.0 and h["naive_share_dead"] == 0.0
    mf = h["megafilter_finding"]
    assert mf["dead"]["k"] == 0 and mf["alive"]["k"] == N_ALIVE and "no longer trade" in mf["text"]
    assert mf["alive"]["ci_low"] <= 1.0 <= mf["alive"]["ci_high"] + 1e-12
    assert "d1_data_informed" in h["statements"] and "No strategy result had been seen" in h["statements"]["d1_data_informed"]
    assert h["d1_tooltip"].startswith("Alive = ≥ $1k volume")
    # §12.3 naive universe: D1 has >= 30 survivors in the headline waterfall -> D1 leads
    assert h["naive_universe"] == "alive" and h["naive_universe_n"]["alive"] >= 30
    # §12.12 missing pools come from the sampling log (1 synthetic no_ohlcv row) + unresolved reported separately
    assert h["missing_pools_lower_bound"] == 1 and h["unresolved_discovered_pools"] == 3
    m = run["meta"]
    assert m["sol_reference_pool"].startswith("SolUsdcPool") and m["n_alive"] == N_ALIVE


def test_secondaries_written(run):
    res = run["results"]
    d1 = pd.read_csv(res / "d1_sensitivity.csv")
    assert {"alive_v1_literal", "alive_100", "alive_1000", "alive_10000", "alive_t90"} <= set(d1.definition)
    assert {"mean", "median"} == set(d1.metric)
    terc = pd.read_csv(res / "activity_terciles.csv")
    assert set(terc.tercile) == {"low", "mid", "high"}
    wf = pd.read_parquet(res / "waterfall.parquet")
    ipw = wf[wf.variant == "ipw"]
    assert len(ipw) == 4 and (ipw.kind == "level").all()            # IPW: levels only, no fragility bars
    prim = wf[wf.variant == "primary"]
    assert prim["not_executable_share"].notna().all() and "one_lag_only_pools" in prim


def test_waterfall_uses_pools_trading_under_both_lags(run):
    tp = pd.read_parquet(run["results"] / "trades_public.parquet")
    hl = json.loads((run["results"] / "headline.json").read_text())
    assert set(zip(tp.rule, tp.size_usd)) == {("R4", hl["headline_size_usd"])}   # only the headline config is public
    for (rule, size), g in tp.groupby(["rule", "size_usd"]):
        assert set(g[g.lag_bars == 0].pool_address) == set(g[g.lag_bars == 1].pool_address)
        assert g["executable"].all()


def test_discover_trades_keeps_only_pre_td_cohort_pools(tmp_path, monkeypatch):
    sess = FakeSession(pd.Timestamp.now(tz="UTC"), fail_first=False, n_alive=3, n_dead=2, n_tiny=0)
    f = Fetcher(client=OnchainClient(rpm=10_000, session=sess), cache=Cache(tmp_path))
    t0s = sorted(p["t0"] for p in sess.pools.values())
    # window 30 min after the 3rd launch: pools 1-3 trade then; only those still before their own T_d qualify
    window = (t0s[2] + pd.Timedelta(30, unit="min")).floor("min")
    monkeypatch.setattr("graveyard.universe.sample_minutes", lambda n=200: [window])
    cand = discover_trades(f, n_windows=1)
    from graveyard.universe import decision_time
    expected = {a for a, p in sess.pools.items()
                if p["t0"] <= window + pd.Timedelta(1, unit="min") and window < decision_time(p["t0"])
                and p["t0"] <= window <= p["t0"] + pd.Timedelta(len(p["price"]), unit="h")}
    assert set(cand["pool_address"]) == expected and len(expected) >= 1
    assert all(window < decision_time(t) for t in cand["pool_created_at"])
    assert "OldPool" + "q" * 30 not in set(cand["pool_address"])


def test_too_few_survivors_is_not_estimable(tmp_path):
    r = run_fake_pipeline(tmp_path, n_boot=50, quick=True, n_alive=10, n_dead=40, n_tiny=0)
    wf = pd.read_parquet(r["results"] / "waterfall.parquet")
    p = wf[(wf.variant == "primary") & (wf.rule == "R4") & (wf.size_usd == 500.0) & (wf.kind == "level")].sort_values("step")
    assert not p.estimable.iloc[0] and pd.isna(p.estimate.iloc[0])   # survivors-only naive: n=10 < 30
    assert p.estimable.iloc[1:].all()                                # full-cohort steps: n=50
    h = json.loads((r["results"] / "headline.json").read_text())
    assert h["naive_universe"] is None                               # §12.3 order exhausted -> fallback headline
    assert "share_stopped_before_exit" in h


def test_headline_size_drops_to_100_when_most_500_trades_not_executable(tmp_path):
    thin = {"buckets": {lb: {"n": 60, "n_own": 60, "merged_with": [], "q25": 1e-4, "q50": 1e-4, "q75": 1e-4}
                        for lb in ("0-6h", "6-24h", "24-48h", "2-7d", "7-30d", "30d+")}}
    r = run_fake_pipeline(tmp_path, n_boot=20, quick=True, cal_override=thin, n_alive=6, n_dead=6, n_tiny=0)
    h = json.loads((r["results"] / "headline.json").read_text())
    assert h["not_executable_share_at_500"] > 0.5 and h["headline_size_usd"] == 100.0


def test_win_rate_table_replaces_mean_haircut(run):
    res = run["results"]
    assert not (res / "haircut.csv").exists()
    w = pd.read_csv(res / "win_rate_table.csv")
    assert set(w.metric) == {"hit", "median"} and not any("mean" in c for c in w.columns)
    g = pd.read_parquet(res / "grid.parquet")
    r = w[(w.rule == "R4") & (w.metric == "hit")].iloc[0]
    cell = g[(g.rule == "R4") & (g.size_usd == r.size_usd) & (g.k_q == "q50") & (g["drop"] == "0")
             & (g.metric == "hit") & (g.universe == "all") & g.costs & (g.lag_bars == 1)].iloc[0]
    assert r.all_after_corrections == pytest.approx(cell.estimate)
    hl = json.loads((res / "headline.json").read_text())
    assert "flat 0.25% plus a $0.05 network fee" in hl["statements"]["fees"]


def test_posthoc_run_writes_only_posthoc_files(run, tmp_path):
    """Synthetic dry run of the one post-hoc run (D3): same trades, both bracket ends, pre-registered files untouched."""
    import shutil

    from graveyard.posthoc import OUT, build_posthoc
    res = tmp_path / "results"
    shutil.copytree(run["results"], res)
    before = {f.name: f.read_bytes() for f in res.iterdir()}
    out = build_posthoc(run["universe"], run["load"], run["calibration"], res, n_boot=50)
    after = {f.name for f in res.iterdir()}
    assert after - set(before) == set(OUT)
    assert all((res / n).read_bytes() == b for n, b in before.items())     # nothing pre-registered rewritten
    assert out["same_trades_as_preregistered"]
    lo, hi = out["rows"]
    k = "share winning, all pools, after all three corrections"
    assert lo["bracket_end"] == "low" and hi["bracket_end"] == "high" and lo[k] <= hi[k]
    w = pd.read_parquet(res / "waterfall_posthoc.parquet")
    assert set(w.variant) == {"posthoc_low", "posthoc_high"}
