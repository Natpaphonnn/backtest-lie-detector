"""Render every Streamlit page on results produced by the network-free fake pipeline (SYNTHETIC data)."""
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from graveyard import config

PAGES = ["lie_detector", "survivorship", "trades", "universe", "method", "wallet"]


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
    assert any("prereg-v2.3" in c.value for c in at.caption)
    assert any("1 trade in" in m.value for m in at.markdown)          # R4 Q4 lead sentence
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
