"""Graveyard Backtester — Streamlit entry point (Streamlit Community Cloud runs this file)."""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.common import init_secrets  # noqa: E402

st.set_page_config(page_title="Graveyard Backtester", page_icon="🪦", layout="wide")
init_secrets()

pages = [
    st.Page("app/pages/universe.py", title="Universe & graveyard", icon="🪦", default=True),
    st.Page("app/pages/results.py", title="Results: survivors vs all", icon="📉"),
    st.Page("app/pages/builder.py", title="Strategy builder", icon="🛠️"),
    st.Page("app/pages/wallet.py", title="Check a wallet", icon="👛"),
    st.Page("app/pages/method.py", title="Method & assumptions", icon="📐"),
]
st.navigation(pages).run()
