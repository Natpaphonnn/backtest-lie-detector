"""Render every Streamlit page on results produced by the network-free fake pipeline (SYNTHETIC data)."""
import json

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from graveyard import config
from graveyard.cache import Cache
from graveyard.client import OnchainClient
from graveyard.costs import CostModel
from graveyard.engine import RULES, run_rule
from graveyard.fetch import Fetcher
from graveyard.pipeline import calibrate, eligible, survival
from graveyard.stats import survivor_gap
from graveyard.universe import DATA_DAYS_AFTER_LAUNCH, UniverseLog
from tests.fixtures.fake_api import FakeSession


@pytest.fixture()
def results_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("COINGECKO_API_KEY", "")
    monkeypatch.setattr(OnchainClient, "_backoff", staticmethod(lambda attempt, retry_after: None))
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(config, "RESULTS_DIR", tmp_path / "results")
    (tmp_path / "results").mkdir()
    sess = FakeSession(pd.Timestamp.now(tz="UTC"), fail_first=False)
    f = Fetcher(client=OnchainClient(rpm=10_000, session=sess), cache=Cache())
    cand = f.pools_multi(list(sess.pools)).assign(stratum="pumpswap")
    ulog = UniverseLog()
    uni = survival(f, eligible(f, cand, 250, ulog))
    cal = calibrate(f, max_pages=5, min_pools=10)
    cm = CostModel(k=cal["k_reserve_per_24h_volume"])

    def load(p):
        t0 = p["pool_created_at"]
        return f.ohlcv_window(p["pool_address"], t0.floor("h"), t0 + pd.Timedelta(days=DATA_DAYS_AFTER_LAUNCH))

    trades, gaps = [], []
    for rule in RULES.values():
        tr = run_rule(uni, load, rule, cm)
        if tr.empty:
            continue
        tr["config"] = "size500_slip1.0_last_price"
        trades.append(tr)
        g = survivor_gap(uni, tr, n_boot=50)
        g["rule"], g["config"], g["scope"] = rule.id, tr["config"].iloc[0], "pooled"
        g["n_all"], g["n_survivors"] = g.attrs["n_all"], g.attrs["n_survivors"]
        gaps.append(g)
    r = tmp_path / "results"
    uni.to_parquet(r / "universe.parquet")
    ulog.frame().to_parquet(r / "universe_log.parquet")
    pd.concat(trades).to_parquet(r / "trades.parquet")
    pd.concat(gaps).to_parquet(r / "gap.parquet")
    (r / "calibration.json").write_text(json.dumps(cal))
    (r / "run_meta.json").write_text(json.dumps({"k": cal["k_reserve_per_24h_volume"], "git_commit": "test",
                                                 "prereg_tag": "prereg-v1", "run_at": "x", "snapshot_at": "x"}))
    st.cache_data.clear()
    yield r
    st.cache_data.clear()


@pytest.mark.parametrize("page", ["universe", "results", "builder", "method", "wallet"])
def test_page_renders_with_results(results_dir, page):
    at = AppTest.from_file(f"../app/pages/{page}.py", default_timeout=60).run()
    assert not at.exception, [e.message for e in at.exception]
    assert any("CoinGecko API" in c.value for c in at.caption), "attribution missing"
    if page in ("universe", "results"):
        assert not at.info, [i.value for i in at.info]  # i.e. not the 'no results yet' state
