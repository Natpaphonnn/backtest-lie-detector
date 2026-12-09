"""Backtest Lie Detector (Graveyard Backtester) — Streamlit entry point (Streamlit Community Cloud runs this file)."""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.common import init_secrets  # noqa: E402

st.set_page_config(page_title="Backtest Lie Detector", page_icon="🪦", layout="wide")
init_secrets()

pages = [
    st.Page("app/pages/lie_detector.py", title="Lie detector", icon="🧪", default=True),
    st.Page("app/pages/survivorship.py", title="Survivors vs everyone", icon="📉"),
    st.Page("app/pages/trades.py", title="Trade explorer", icon="🔎"),
    st.Page("app/pages/universe.py", title="The graveyard", icon="🪦"),
    st.Page("app/pages/wallet.py", title="Check a wallet", icon="👛"),
    st.Page("app/pages/method.py", title="Method & pre-registration", icon="📐"),
]
st.navigation(pages).run()
