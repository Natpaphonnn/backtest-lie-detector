"""Backtest Lie Detector (Graveyard Backtester) — Streamlit entry point (Streamlit Community Cloud runs this file)."""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.common import init_secrets, load_results, status_bar, style  # noqa: E402

st.set_page_config(page_title="Backtest Lie Detector", layout="wide")
init_secrets()
style()
status_bar(load_results())

pages = [
    st.Page("app/pages/lie_detector.py", title="Lie detector", default=True),
    st.Page("app/pages/survivorship.py", title="Survivors vs everyone"),
    st.Page("app/pages/trades.py", title="Trade explorer"),
    st.Page("app/pages/universe.py", title="The graveyard"),
    st.Page("app/pages/wallet.py", title="Check a wallet"),
    st.Page("app/pages/check.py", title="Check your backtest"),
    st.Page("app/pages/method.py", title="Method & pre-registration"),
]
st.navigation(pages).run()
