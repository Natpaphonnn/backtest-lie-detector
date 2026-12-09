"""End-to-end, network-free: fake API -> client (retry) -> cache -> eligibility -> survival -> calibration
-> all four rules -> survivor gap with bootstrap CIs."""
import pandas as pd
import pytest

from graveyard import client as client_mod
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
def fetcher(tmp_path, monkeypatch):
    monkeypatch.setenv("COINGECKO_API_KEY", "")
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: None)
    sess = FakeSession(pd.Timestamp.now(tz="UTC"))
    return Fetcher(client=OnchainClient(rpm=10_000, session=sess), cache=Cache(tmp_path / "cache")), sess


def test_pipeline_end_to_end(fetcher):
    f, sess = fetcher
    # candidates as `discover` would produce them (megafilter rows)
    cand = f.pools_multi(list(sess.pools))
    assert len(sess.calls) == 2 and sess.calls[0] == sess.calls[1]   # first call got 429, same URL retried
    cand["stratum"] = "pumpswap"
    ulog = UniverseLog()
    uni = eligible(f, cand, target=250, ulog=ulog)
    log = ulog.frame()
    assert (log["status"] == "low_launch_volume").sum() == 1           # the tiny pool is excluded
    assert len(uni) == 7

    uni = survival(f, uni)
    assert uni["alive"].sum() == 4 and (~uni["alive"]).sum() == 3

    cal = calibrate(f, max_pages=5, min_pools=10)
    assert cal["k_reserve_per_24h_volume"] == pytest.approx(0.5)       # fake young pools: reserve = 0.5 x volume
    cm = CostModel(k=cal["k_reserve_per_24h_volume"])

    def load(pool):
        t0 = pool["pool_created_at"]
        return f.ohlcv_window(pool["pool_address"], t0.floor("h"), t0 + pd.Timedelta(days=DATA_DAYS_AFTER_LAUNCH))

    n_calls = len(sess.calls)
    all_trades = []
    for rule in RULES.values():
        tr = run_rule(uni, load, rule, cm, size_usd=500)
        all_trades.append(tr)
        if rule.id == "R4":
            assert len(tr) == 7
            dead = tr[~tr["alive"]]
            assert set(dead["exit_reason"]) == {"died_while_held"}
            assert (dead["ret_net"] < 0).all()
        if not tr.empty:
            g = survivor_gap(uni, tr, n_boot=200)
            assert set(g["universe"]) == {"all", "survivors", "gap"}
            assert g.attrs["n_all"] == len(tr)
    assert len(sess.calls) == n_calls, "backtests must run from the cache only"
    assert not f.cache.manifest().empty
    assert "api-key" not in f.cache.manifest_path.read_text().lower()
