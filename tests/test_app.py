"""Render every Streamlit page on results produced by the network-free fake pipeline (SYNTHETIC data)."""
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from graveyard import config
from graveyard.client import OnchainClient
from tests.fixtures.fake_pipeline import run_fake_pipeline

PAGES = ["lie_detector", "survivorship", "trades", "universe", "method", "wallet"]


@pytest.fixture(scope="module")
def results_dir(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("app")
    run = run_fake_pipeline(tmp, n_boot=50, n_alive=36, n_dead=44, n_tiny=2)
    return run["results"]


@pytest.fixture()
def use_results(results_dir, monkeypatch):
    monkeypatch.setenv("COINGECKO_API_KEY", "")
    monkeypatch.setattr(OnchainClient, "_backoff", staticmethod(lambda attempt, retry_after: None))
    monkeypatch.setattr(config, "RESULTS_DIR", results_dir)
    st.cache_data.clear()
    yield results_dir
    st.cache_data.clear()


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_with_results(use_results, page):
    at = AppTest.from_file(f"../app/pages/{page}.py", default_timeout=60).run()
    assert not at.exception, [e.message for e in at.exception]
    assert any("CoinGecko API" in c.value for c in at.caption), "attribution missing"
    if page in ("lie_detector", "survivorship", "universe", "trades"):
        assert not at.info, [i.value for i in at.info]  # i.e. not the 'no results yet' state


def test_lie_detector_headline(use_results):
    at = AppTest.from_file("../app/pages/lie_detector.py", default_timeout=60).run()
    assert any("How much of your Solana backtest is real?" in m.value for m in at.markdown)
    assert any("prereg-v2.1" in c.value for c in at.caption)
    for t in at.toggle:  # every switch combination renders
        t.set_value(False)
    at.run()
    assert not at.exception


@pytest.mark.parametrize("page", ["lie_detector", "survivorship", "universe"])
def test_page_without_results(tmp_path, monkeypatch, page):
    monkeypatch.setattr(config, "RESULTS_DIR", tmp_path)
    st.cache_data.clear()
    at = AppTest.from_file(f"../app/pages/{page}.py", default_timeout=30).run()
    assert not at.exception and at.info
