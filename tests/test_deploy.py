"""Streamlit Community Cloud readiness (SYNTHETIC results): pinned requirements, committed aggregates only,
static-results fallback without a key, cold start < 5 s."""
import re
import subprocess
import time
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from app.common import CSVS, JSONS, PARQUETS, STATIC_ONLY

ROOT = Path(__file__).resolve().parent.parent


def test_requirements_are_pinned():
    lines = [ln.split("#")[0].strip() for ln in (ROOT / "requirements.txt").read_text().splitlines()]
    reqs = [ln for ln in lines if ln]
    assert reqs and all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[0-9][0-9A-Za-z.]*", r) for r in reqs), reqs
    assert {r.split("==")[0].lower() for r in reqs} >= {"streamlit", "pandas", "altair", "pyarrow"}


def test_result_files_are_committable_and_cache_is_not():
    names = ([f"data/results/{n}.parquet" for n in PARQUETS] + [f"data/results/{n}.json" for n in JSONS]
             + [f"data/results/{n}.csv" for n in CSVS])
    ignored = subprocess.run(["git", "check-ignore", *names], cwd=ROOT, capture_output=True, text=True).stdout
    assert ignored.strip() == "", f"result files would be git-ignored: {ignored}"
    for p in ("data/cache/ohlcv/x.parquet", "data/cache/work/universe.parquet", ".env", ".streamlit/secrets.toml"):
        assert subprocess.run(["git", "check-ignore", "-q", p], cwd=ROOT).returncode == 0, p


def test_app_reads_only_results_dir():
    src = (ROOT / "app" / "common.py").read_text()
    assert "config.RESULTS_DIR" in src and "CACHE_DIR" not in src and "WORK_DIR" not in src
    for page in (ROOT / "app" / "pages").glob("*.py"):
        t = page.read_text()
        assert "CACHE_DIR" not in t and "WORK_DIR" not in t and "read_parquet" not in t, page.name


def test_entry_point_cold_start_without_key(use_results):
    st.cache_data.clear()
    t = time.perf_counter()
    at = AppTest.from_file("../streamlit_app.py", default_timeout=30).run()
    elapsed = time.perf_counter() - t
    assert not at.exception, [e.message for e in at.exception]
    assert any("Backtest Lie Detector" in x.value for x in at.title)
    assert elapsed < 5.0, f"cold start {elapsed:.2f} s"


def test_static_only_fallback_without_key(use_results):
    at = AppTest.from_file("../app/pages/wallet.py", default_timeout=30).run()
    assert any(STATIC_ONLY in w.value for w in at.warning)
    at = AppTest.from_file("../app/pages/trades.py", default_timeout=30).run()
    assert not at.exception and any(STATIC_ONLY in c.value for c in at.caption)


def test_missing_secrets_file_is_harmless(use_results, monkeypatch):
    from app import common
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    common.init_secrets()               # no secrets.toml in the test env: must not raise
