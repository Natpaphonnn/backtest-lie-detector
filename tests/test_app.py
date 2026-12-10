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


def test_hero_reproduces_lead_numbers():
    """The page-1 hero ships the committed per-trade file; its counts must equal the published lead rates and the
    hero must say "1 in 28". Uses the real committed results (the hero is not part of the synthetic pipeline)."""
    import json
    from pathlib import Path

    from app.hero import build_hero_html

    root = Path(__file__).resolve().parents[1] / "data" / "results"
    hero = json.loads((root / "hero_trades.json").read_text())
    lead = json.loads((root / "fourth_lie.json").read_text())["lead_win_rates"]
    c = hero["counts"]
    assert round(c["alive_gross_win"] / c["alive"], 6) == round(lead["survivors_gross_on_time"]["estimate"], 6)
    assert round(c["gross_win"] / c["n"], 6) == round(lead["all_gross_on_time"]["estimate"], 6)
    assert round(c["net_win"] / c["n"], 6) == round(lead["all_after_corrections"]["estimate"], 6)
    assert len(hero["f"]) == c["n"] and sum(f & 1 for f in hero["f"]) == c["alive"]
    assert "1 in 28" in build_hero_html(hero)
