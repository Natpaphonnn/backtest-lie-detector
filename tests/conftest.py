import pytest
import streamlit as st

from graveyard import config
from graveyard.client import OnchainClient
from tests.fixtures.fake_pipeline import run_fake_pipeline


@pytest.fixture(scope="session")
def results_dir(tmp_path_factory):
    """Public result files from the fake pipeline (SYNTHETIC cohort: 36 alive, 44 dead, 2 tiny)."""
    tmp = tmp_path_factory.mktemp("app")
    return run_fake_pipeline(tmp, n_boot=50, n_alive=36, n_dead=44, n_tiny=2)["results"]


@pytest.fixture()
def use_results(results_dir, monkeypatch):
    """App reads the fake results; no API key; any API call fails the test."""
    monkeypatch.setenv("COINGECKO_API_KEY", "")
    monkeypatch.setattr(OnchainClient, "_backoff", staticmethod(lambda attempt, retry_after: None))

    def no_calls(self, *a, **k):
        raise AssertionError("the app made an API call without a key")
    monkeypatch.setattr(OnchainClient, "get", no_calls)
    monkeypatch.setattr(config, "RESULTS_DIR", results_dir)
    st.cache_data.clear()
    yield results_dir
    st.cache_data.clear()
