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
    from app.hero import hero_extras
    d4 = json.loads((root / "posthoc_d4.json").read_text())
    html = build_hero_html(hero, extras=hero_extras(json.loads((root / "fourth_lie.json").read_text()), d4))
    assert "39 of 116 · 95% CI 25.0–42.9" in html
    assert "zero price impact on both entry and exit: 11.6%, about 1 in 9 (post-hoc upper bound, D4)" in html
    assert "The graveyard · one square = one trade" in html and "· R4 ·" not in html
    vid = build_hero_html(hero, standalone=True, video=True, extras=hero_extras(None, d4))
    assert "Add the 9,378 pools that died" in vid and "9,494 trades · Solana launch pools, Q2 2025" in vid


def test_posthoc_d4_consistent():
    """D4 (post-hoc) must keep the pre-registered value as its first row, use the published survivor rate, and the
    method page must state its never-entered count."""
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    d4 = json.loads((root / "data" / "results" / "posthoc_d4.json").read_text())
    lead = json.loads((root / "data" / "results" / "fourth_lie.json").read_text())["lead_win_rates"]
    rows = {r["id"]: r for r in d4["rows"]}
    assert d4["post_hoc"] is True and d4["deviation"] == "D4"
    assert round(rows["pre_registered"]["share"], 6) == round(lead["all_after_corrections"]["estimate"], 6)
    assert d4["survivors_gross_on_time"] == lead["survivors_gross_on_time"]["estimate"]
    assert rows["e_no_impact"]["share"] >= rows["pre_registered"]["share"]
    assert f"{d4['never_entered_pools']:,} cohort pools had no trade after the entry time" in \
        (root / "app" / "pages" / "method.py").read_text().replace("\n", " ")
    assert "D4" in (root / "notes" / "prereg.md").read_text()


def test_results_cache_invalidates_when_files_change(tmp_path, monkeypatch):
    """A deploy that changes data/results but not the loader code must not keep serving the old cached results
    (10 Dec: posthoc_d4.json was missing live until a reboot). Uses st.cache_data for real, without clearing it."""
    import json
    import os

    from app.common import load_results, results_fingerprint
    from app.hero import HERO_FILE, load_hero

    import app.common as common

    reads = []
    monkeypatch.setattr(common.json, "loads", lambda s, _f=json.loads: reads.append(1) or _f(s))
    monkeypatch.setattr(config, "RESULTS_DIR", tmp_path)
    head = tmp_path / "headline.json"
    head.write_text(json.dumps({"v": 1}))
    first = load_results()
    assert first["headline"] == {"v": 1} and first["posthoc_d4"] is None and load_hero() is None
    n = len(reads)
    assert load_results()["headline"] == {"v": 1} and len(reads) == n  # unchanged files: served from the cache

    (tmp_path / "posthoc_d4.json").write_text(json.dumps({"rows": []}))  # a new result file appears
    assert load_results()["posthoc_d4"] == {"rows": []}

    fp = results_fingerprint()
    head.write_text(json.dumps({"v": 2}))  # same size, rewritten in place
    os.utime(head, ns=(head.stat().st_atime_ns, head.stat().st_mtime_ns + 1_000_000))
    assert results_fingerprint() != fp and load_results()["headline"] == {"v": 2}

    (tmp_path / HERO_FILE).write_text(json.dumps({"counts": {}}))
    assert load_hero() == {"counts": {}}


def test_live_budget_caps_per_utc_day():
    from app.common import LiveBudget

    day = ["2026-12-14"]
    b = LiveBudget(cap=10, today=lambda: day[0])
    b.spend(7)
    assert b.remaining() == 3
    b.spend(5)
    assert b.remaining() == 0
    day[0] = "2026-12-15"  # new UTC day resets the counter
    assert b.remaining() == 10


def test_wallet_page_pauses_when_daily_budget_is_used(monkeypatch):
    """With a key set but the app-wide daily budget used up, the wallet page makes no call and says so."""
    import graveyard.fetch
    from app.common import live_budget

    class NoCalls:
        def __init__(self, *a, **k):
            raise AssertionError("no API client may be built when the budget is used up")

    monkeypatch.setattr(config, "has_key", lambda: True)
    monkeypatch.setattr(graveyard.fetch, "Fetcher", NoCalls)
    live_budget.clear()
    b = live_budget()
    b.spend(b.cap)
    try:
        at = AppTest.from_file("../app/pages/wallet.py", default_timeout=30)
        at.session_state["wallet_addr"] = "MfDuWeqSHEqTFVYZ7LoexgAK9dxk7cy4DFJWjWMGVWa"
        at.run()
        assert not at.exception
        assert any("paused for today" in i.value for i in at.info)
    finally:
        live_budget.clear()
