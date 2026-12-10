""""Check your backtest" (graveyard/checker.py, app/pages/check.py): FABLE R6 section D cases 1-7 with a mocked
network, plus parser, verdict, budget / 429 and demo-JSON tests. No test makes a real API call."""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from graveyard import checker as ck
from graveyard import config
from graveyard.client import APIError
from graveyard.costs import CostModel
from graveyard.report import cost_model

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "data" / "results"
NOW = pd.Timestamp("2026-12-10T12:00:00Z")
H, D = 3600, 86400
EXHIBIT = "4zt9qc77cTGVLaiHtxmXNG18kHfFhMScuJTVBgx5PQFk"
WSOL_MINT = "So11111111111111111111111111111111111111112"
WALLET = "MfDuWeqSHEqTFVYZ7LoexgAK9dxk7cy4DFJWjWMGVWa"
SOL_USDC = "Czfq3xZZDmsdGdUyrNLtRhGc47cXcZtLG4crryfu44zE"


def addr(i: int, tag: str = "P") -> str:
    """A valid-looking base58 address, unique per (tag, i)."""
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    n, s = i, ""
    for _ in range(6):
        n, r = divmod(n, 58)
        s = alphabet[r] + s
    return tag + "z" * (44 - len(tag) - 6) + s


def CM() -> CostModel:
    return cost_model(json.loads((RES / "calibration_age.json").read_text()), "q50")


# ------------------------------------------------------------------------------------------------ fake network
class FakePool:
    def __init__(self, address, created, vol, price=lambda t: 1.0, reserve=1e6, dex="pumpswap", fee=0.25):
        self.address, self.created, self.vol, self.price = address, pd.Timestamp(created), vol, price
        self.reserve, self.dex, self.fee = reserve, dex, fee

    def hours(self) -> list[list[float]]:
        """Hourly candles from creation to NOW, skipping hours with no trade (as the API does)."""
        out, t = [], int(self.created.floor("h").timestamp())
        while t < int(NOW.timestamp()):
            v = float(self.vol(t))
            if v > 0:
                p = float(self.price(t))
                out.append([t, p, p, p, p, v])
            t += H
        return out

    def days(self) -> list[list[float]]:
        hs = pd.DataFrame(self.hours(), columns=["ts", "o", "h", "l", "c", "v"])
        if hs.empty:
            return []
        hs["d"] = hs.ts // D * D
        g = hs.groupby("d").agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"), v=("v", "sum"))
        return [[int(d), r.o, r.h, r.l, r.c, r.v] for d, r in g.iterrows()]

    def json(self) -> dict:
        return {"id": f"solana_{self.address}", "type": "pool",
                "attributes": {"address": self.address, "name": "X / SOL",
                               "pool_created_at": self.created.isoformat(), "reserve_in_usd": str(self.reserve),
                               "pool_fee_percentage": str(self.fee)},
                "relationships": {"dex": {"data": {"id": self.dex}}}}


class FakeClient:
    """Stands in for CheckClient: answers pools/multi and OHLCV from FakePool objects and counts every call."""

    def __init__(self, pools: list[FakePool], fail: dict | None = None):
        self.pools = {p.address: p for p in pools}
        self.calls_made, self.paths, self.fail = 0, [], fail or {}

    def get(self, path: str, params: dict | None = None) -> dict:
        self.calls_made += 1
        self.paths.append(path)
        for pat, status in self.fail.items():
            if pat in path:
                raise APIError(status, path, "")
        m = re.match(r"/networks/solana/pools/multi/(.+)$", path)
        if m:
            return {"data": [self.pools[a].json() for a in m.group(1).split(",") if a in self.pools]}
        m = re.match(r"/networks/solana/pools/([^/]+)/ohlcv/(day|hour)$", path)
        if m:
            p = self.pools.get(m.group(1))
            if p is None:
                raise APIError(404, path, "")
            rows = p.days() if m.group(2) == "day" else p.hours()
            before = (params or {}).get("before_timestamp")
            if before is not None:
                rows = [r for r in rows if r[0] < before]
            rows = rows[-int(params["limit"]):][::-1]  # newest first, like the API
            return {"data": {"attributes": {"ohlcv_list": rows}}}
        raise AssertionError(f"unexpected call {path}")


def live(pools, daily=None, session_used=0, fail=None):
    client = FakeClient(pools, fail)
    meter = ck.CallMeter(session_used=session_used, daily=daily)
    return ck.LiveSource(client, meter), client


def by_pool(res) -> dict:
    return {x["pool"]: x for x in res.results}


# ================================================================ section D, case 1: blue chips, no times
def test_case1_blue_chips_no_times():
    old = NOW - pd.Timedelta(days=700)
    chips = [FakePool(SOL_USDC, old, lambda t: 2e6, reserve=5e7, dex="raydium-clmm")] + \
            [FakePool(addr(i, "B"), old, lambda t: 5e5, reserve=1e7, dex="orca") for i in range(4)]
    rows, rej = ck.parse_paste("\n".join(p.address for p in chips))
    assert len(rows) == 5 and not rej
    src, client = live(chips)
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert client.calls_made <= 6
    for x in res.results:
        assert x["primary"] == ck.NO_FLAG and x["status"] == "alive"
        assert x["last_trade"] == NOW.strftime("%Y-%m-%d")      # last trade today
        assert x["in_live_search"] == "not checked"
        assert x["modelled_fill_usd"] is None                    # no depth number for SOL/USDC
    s = ck.summary(res.results, rows, 0.995, 0.336, 0.102)
    assert s["survivor_note"] == ck.SURVIVOR_SHORT                # two sentences, no 99.5% claim
    assert "99.5" not in s["survivor_note"]
    assert "OK" not in {x["primary"] for x in res.results}


def test_case1_old_pool_with_times_is_outside_the_calibrated_range():
    old = NOW - pd.Timedelta(days=700)
    p = FakePool(SOL_USDC, old, lambda t: 1e5, reserve=5e7, dex="raydium-clmm")
    row = ck.Row(1, SOL_USDC, NOW - pd.Timedelta(days=10), NOW - pd.Timedelta(days=5), 500.0)
    src, _ = live([p])
    x = ck.run_check([row], {}, src, CM(), now=NOW).results[0]
    assert x["primary"] == ck.NO_FLAG
    assert x["modelled_fill_usd"] is None and x["entry_impact"] is None
    assert "outside the model's calibrated range" in x["why"]


# ================================================================ section D, case 2: last week's memecoins (CSV)
def _memecoins():
    c0 = NOW - pd.Timedelta(days=7)
    c = lambda i: c0 + pd.Timedelta(hours=i)  # noqa: E731
    created = lambda p: int(p.created.floor("h").timestamp())  # noqa: E731
    pools = []
    for i in range(2):  # healthy, trading every hour
        pools.append(FakePool(addr(i, "M"), c(i), lambda t: 5000.0, reserve=50_000))
    for i in range(2, 4):  # traded for 4 days, nothing since, tiny reserve: DEAD NOW
        p = FakePool(addr(i, "M"), c(i), None, reserve=200)
        p.vol = (lambda p: lambda t: 5000.0 if t < created(p) + 4 * D else 0.0)(p)
        pools.append(p)
    for i in range(4, 6):  # traded only the first 30 hours: STOPPED BEFORE EXIT
        p = FakePool(addr(i, "M"), c(i), None, reserve=50)
        p.vol = (lambda p: lambda t: 5000.0 if t < created(p) + 30 * H else 0.0)(p)
        pools.append(p)
    for i in range(6, 8):  # exit hour trades $3 at a printed price 1000x: UNTRADABLE EXIT PRICE
        p = FakePool(addr(i, "M"), c(i), None, reserve=5000)
        xh = lambda p: created(p) + 2 * H + 3 * D  # noqa: E731
        p.vol = (lambda p: lambda t: 3.0 if t == xh(p) else (5000.0 if t < xh(p) else 0.0))(p)
        p.price = (lambda p: lambda t: 1000.0 if t == xh(p) else 1.0)(p)
        pools.append(p)
    p = FakePool(addr(8, "M"), c(8), None, reserve=50_000)  # nothing in the entry hour or the next: NO TRADE AT ENTRY
    p.vol = (lambda p: lambda t: 0.0 if created(p) + 2 * H <= t < created(p) + 4 * H else 5000.0)(p)
    pools.append(p)
    pools.append(FakePool(addr(9, "M"), NOW - pd.Timedelta(hours=20), lambda t: 800.0, reserve=3000))  # < 24 h old
    lines = ["POOL_ADDRESS,ENTRY_TIME,EXIT_TIME,SIZE_USD,my_note"]
    for k, p in enumerate(pools):
        e = p.created.floor("h") + pd.Timedelta(hours=2)
        x = e + pd.Timedelta(days=3)
        lines.append(f"{p.address},{e.isoformat()},{x.isoformat()},500,note{k}")
    return pools, "\n".join(lines).encode()


def test_case2_memecoins_mix_and_report():
    pools, csv = _memecoins()
    rows, rej, err = ck.parse_csv(csv, now=NOW)
    assert err is None
    # the < 24 h pool's exit is 3 days ahead: rejected as future, the rest run
    assert [r.reason for r in rej] == ["exit_time is in the future"] and len(rows) == 9
    src, client = live(pools)
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert client.calls_made <= 31
    x = by_pool(res)
    prim = {i: x[addr(i, "M")]["primary"] for i in range(9)}
    assert prim[0] == prim[1] == ck.NO_FLAG
    assert prim[2] == prim[3] == ck.DEAD_NOW
    assert prim[4] == prim[5] == ck.STOPPED
    assert prim[6] == prim[7] == ck.UNTRADABLE
    assert prim[8] == ck.NO_TRADE_AT_ENTRY
    ex = x[addr(6, "M")]
    assert ex["exit_vol_1h"] == pytest.approx(3.0) and ex["exit_ratio"] == pytest.approx(1000.0)
    assert "$3.00" in ex["why"]
    assert all("modelled" in f for r in res.results for f in r["flags"] if "FILL" in f)
    s = ck.summary(res.results, rows)
    # observed count: the two dust-print exits, the two pools that stopped (nothing traded in the exit hour) and the
    # pool with no trade at entry only if its exit hour was thin (it is not)
    assert s["exits"] == 9 and s["untradable"] == 4
    rep = ck.report(res.results, rows)
    assert {"POOL_ADDRESS", "ENTRY_TIME", "EXIT_TIME", "SIZE_USD", "my_note"} <= set(rep.columns)
    assert {"check_primary", "check_flags", "check_why", "check_exit_vol_1h_usd"} <= set(rep.columns)
    assert len(rep) == 9


def test_case2_pool_younger_than_24h_does_not_crash():
    p = FakePool(addr(1, "Y"), NOW - pd.Timedelta(hours=20), lambda t: 800.0, reserve=3000)
    e = p.created.floor("h") + pd.Timedelta(hours=2)
    row = ck.Row(1, p.address, e, e + pd.Timedelta(hours=6), 500.0)
    src, _ = live([p])
    x = ck.run_check([row], {}, src, CM(), now=NOW).results[0]
    assert x["primary"] in (ck.NO_FLAG, ck.DEAD_NOW) and x["exit_vol_1h"] == pytest.approx(800.0)


# ================================================================ section D, case 3: garbage
def test_case3_garbage_is_listed_with_zero_calls():
    rows, rej = ck.parse_paste("hello\n🙂\n'; DROP TABLE\n<script>alert(1)</script>\n\n")
    assert rows == [] and len(rej) == 4
    assert all(r.reason == "No Solana address on this line" for r in rej)


def test_case3_page_shows_garbage_as_text_and_keeps_the_demo(use_results):
    at = AppTest.from_file("../app/pages/check.py", default_timeout=30).run()
    at.text_area(key="check_paste").input("hello\n🙂\n'; DROP TABLE\n<script>alert(1)</script>\n").run()
    at.button[0].click().run()
    assert not at.exception
    assert any("No valid Solana pool addresses found" in e.value for e in at.error)
    assert not any("<script>" in m.value for m in at.markdown)  # user text never goes through markdown
    rejected = at.dataframe[0].value
    assert "<script>alert(1)</script>" in rejected["INPUT"].tolist()
    assert any("Demo: 10 pools" in s.value for s in at.subheader)


# ================================================================ section D, case 4: fifty-one addresses
def test_case4_fifty_one_addresses_time_cap_and_resume():
    cohort = {a: v for a, v in list(ck.cohort_lookup(pd.read_csv(RES / "cohort.csv")).items())[:10]}
    old = NOW - pd.Timedelta(days=60)
    others = [FakePool(addr(i, "F"), old, lambda t: 2000.0, reserve=20_000) for i in range(41)]
    text = "\n".join(list(cohort) + [p.address for p in others])
    rows, rej = ck.parse_paste(text)
    assert len(rows) == 50 and [r.reason for r in rej] == ["not run: over the limit (50 rows per check)"]
    assert rej[0].line == 51
    src, client = live(others)
    ticks = iter([0.0] + [1.0] * 20 + [61.0] * 100)  # 60 s pass after 20 live pools
    done = {}
    res = ck.run_check(rows, cohort, src, CM(), now=NOW, clock=lambda: next(ticks), done=done)
    x = res.results
    assert len(x) == 50 and client.calls_made <= ck.CALLS_PER_CHECK
    assert all(r["primary"] != ck.NOT_CHECKED for r in x if r["pool"] in cohort)  # cohort: no call needed
    nc = [r for r in x if r["primary"] == ck.NOT_CHECKED]
    assert nc and all("run again to continue" in r["why"] for r in nc) and res.note == "time"
    first_paths = set(client.paths)
    src2, client2 = live(others)
    res2 = ck.run_check(rows, cohort, src2, CM(), now=NOW, done=done)
    assert not any(r["primary"] == ck.NOT_CHECKED for r in res2.results)
    refetched = [p for p in client2.paths if "/ohlcv/" in p and p in first_paths]
    assert refetched == []                                       # pools already checked are not fetched again


def test_case4_per_check_call_cap():
    pools = [FakePool(addr(i, "C"), NOW - pd.Timedelta(days=60), lambda t: 2000.0) for i in range(50)]
    rows = [ck.Row(i + 1, p.address, NOW - pd.Timedelta(days=20), NOW - pd.Timedelta(days=10), 500.0)
            for i, p in enumerate(pools)]  # 1 + 50 x 3 = 151 calls planned
    src, client = live(pools)
    src.meter.per_check = 100
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert client.calls_made <= 100
    assert any("limit for one check" in r["why"] for r in res.results if r["primary"] == ck.NOT_CHECKED)


# ================================================================ section D, case 5: CSV with exits on dust prints
EX_ENTRY, EX_PRINT = pd.Timestamp("2025-06-21T16:00:00Z"), pd.Timestamp("2025-06-22T13:00:00Z")


def _exhibit_like(heavy: float = 1.5e6) -> FakePool:
    """Synthetic candles shaped like the exhibit: heavy trading, quiet hours, then one $2.60 print at a price
    ~10,000,000x the last close that traded $500 (the real candles are not in the repo)."""
    last_ok = int(pd.Timestamp("2025-06-21T22:00:00Z").timestamp())
    xh = int(EX_PRINT.timestamp())

    def vol(t):
        return 2.60 if t == xh else (heavy if t <= last_ok else (0.4 if t < xh else 0.0))

    def price(t):
        return 1639.54 if t == xh else 0.000162916

    return FakePool(EXHIBIT, pd.Timestamp("2025-06-20T10:00:00Z"), vol, price, reserve=100, dex="pumpswap")


def test_case5_exhibit_csv_is_untradable_not_zero_fill():
    """Case 5 (expectation as decided 10 Dec): the exhibit's exit hour fails D3, so the position is valued at the last
    close that traded at least $500, not at the dust print. Against that value the modelled sale is large, so it is
    not "~$0 fill"; the WHY says the depth model calls the exit fillable and that this is the artefact."""
    csv = ("﻿POOL_ADDRESS,ENTRY_TIME,EXIT_TIME,SIZE_USD\n"
           f"{EXHIBIT},{EX_ENTRY.isoformat()},{EX_PRINT.isoformat()},500\n"
           f"{addr(1, 'E')},2025-06-22T10:00:00Z,2025-06-21T10:00:00Z,500\n"
           f"{addr(2, 'E')},{int(EX_ENTRY.timestamp())},{int(EX_PRINT.timestamp())},500\n").encode()
    rows, rej, err = ck.parse_csv(csv, now=NOW)
    assert err is None
    assert [(r.line, r.reason) for r in rej] == [(3, "exit before entry")]
    assert [r.pool for r in rows] == [EXHIBIT, addr(2, "E")]
    assert rows[1].entry == EX_ENTRY and rows[1].exit == EX_PRINT  # unix seconds read as UTC
    other = FakePool(addr(2, "E"), pd.Timestamp("2025-06-01T00:00:00Z"), lambda t: 5000.0)
    src, _ = live([_exhibit_like(), other])
    x = by_pool(ck.run_check(rows, {}, src, CM(), now=NOW))[EXHIBIT]
    assert x["primary"] == ck.UNTRADABLE
    assert x["exit_vol_1h"] == pytest.approx(2.60)
    assert x["exit_ratio"] == pytest.approx(1639.54 / 0.000162916, rel=1e-6)
    assert ck.ZERO_FILL not in x["flags"]
    assert "calls this exit fillable" in x["why"] and "$2.60" in x["why"]
    assert x["modelled_fill_pct"] > ck.ZERO_FILL_FRAC     # proceeds vs the position at the last tradable close


def test_untradable_exit_values_position_at_last_tradable_close():
    """Same candles, but valued at the dust print the position would be worth ~10,000,000x more and the sale would
    look like ~0.1% of it: the rule must use the last tradable close."""
    rows = [ck.Row(1, EXHIBIT, EX_ENTRY, EX_PRINT, 500.0)]
    src, _ = live([_exhibit_like(heavy=1e5)])
    x = ck.run_check(rows, {}, src, CM(), now=NOW).results[0]
    tokens_value_at_print = x["modelled_fill_usd"] / x["modelled_fill_pct"] * (1639.54 / 0.000162916)
    assert x["modelled_fill_usd"] < ck.ZERO_FILL_FRAC * tokens_value_at_print
    assert ck.ZERO_FILL not in x["flags"]


def test_price_collapse_with_heavy_volume_is_not_a_zero_fill():
    """Demo row 7 (12yRqn…): the price falls 99.996% inside the exit hour while $643k trades. The position is worth
    cents; the flat $0.05 network fee must not turn that into a "~$0 EXIT FILL" (a depth flag). The WHY says why."""
    c = NOW - pd.Timedelta(days=10)
    e = c.floor("h") + pd.Timedelta(hours=3)
    x_h = int((e + pd.Timedelta(hours=4)).timestamp())
    p = FakePool(addr(1, "K"), c, lambda t: 6e5 if t == x_h else 1.3e6, reserve=100, dex="raydium-clmm")
    p.price = lambda t: 1.77e-8 if t >= x_h else 4.42e-4
    src, _ = live([p])
    x = ck.run_check([ck.Row(1, p.address, e, e + pd.Timedelta(hours=4), 500.0)], {}, src, CM(), now=NOW).results[0]
    assert ck.ZERO_FILL not in x["flags"] and ck.UNTRADABLE not in x["flags"]
    assert "the price fell 99.99" in x["why"] and "whatever the depth" in x["why"]


def test_zero_fill_when_nothing_traded_in_the_24h_before_exit():
    c = NOW - pd.Timedelta(days=10)
    e = c.floor("h") + pd.Timedelta(hours=3)
    x_h = int((e + pd.Timedelta(days=3)).timestamp())
    p = FakePool(addr(2, "K"), c, lambda t: 5000.0 if t < x_h - 30 * H or t == x_h else 0.0, reserve=100)
    src, _ = live([p])
    x = ck.run_check([ck.Row(1, p.address, e, e + pd.Timedelta(days=3), 500.0)], {}, src, CM(), now=NOW).results[0]
    assert ck.ZERO_FILL in x["flags"] and "too little for the model to absorb" in x["why"]


def test_case5_exhibit_in_precomputed_demo_matches_the_study():
    demo = json.loads((ROOT / "app" / "check_demo.json").read_text())
    ex = next(r for r in demo["results"] if r["pool"] == EXHIBIT)
    assert ex["primary"] == ck.UNTRADABLE and ck.ZERO_FILL not in ex["flags"]
    assert ex["exit_vol_1h"] == pytest.approx(2.60, abs=0.01)
    assert round(ex["exit_ratio"]) == 10_063_707          # the multiple in data/results/artefact_check.json


# ================================================================ section D, case 6: wrong things
def test_case6_evm_mint_and_wallet():
    text = (f"0x52908400098527886E0F7030069857D2E4169EE7\n0xdAC17F958D2ee523a2206206994597C13D831ec7\n"
            f"{WSOL_MINT}\n{WALLET}\n")
    rows, rej = ck.parse_paste(text)
    assert [r.reason for r in rej] == ["EVM address: Solana pools only"] * 2   # rejected before any call
    assert [r.pool for r in rows] == [WSOL_MINT, WALLET]
    src, client = live([])
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert client.calls_made == 1                                              # one batch call
    for x in res.results:
        assert x["primary"] == ck.NOT_A_POOL and x["status"] != "dead"
        assert "paste the pool address" in x["why"] and "Check a wallet" in x["why"]


def test_case6_pools_multi_404_means_not_a_pool():
    rows, _ = ck.parse_paste(WSOL_MINT)
    src, client = live([], fail={"/pools/multi/": 404})
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert res.results[0]["primary"] == ck.NOT_A_POOL and client.calls_made == 1


# ================================================================ section D, case 7: no key / daily cap
def test_case7_no_key_cohort_from_file_others_off():
    cohort = ck.cohort_lookup(pd.read_csv(RES / "cohort.csv"), pd.read_parquet(RES / "universe_public.parquet"))
    rows = [ck.Row(1, EXHIBIT), ck.Row(2, SOL_USDC)]
    res = ck.run_check(rows, cohort, None, CM(), live_off_reason="Live checks are off: no key.", now=NOW)
    x = by_pool(res)
    assert x[EXHIBIT]["status"] == "dead" and x[EXHIBIT]["primary"] == ck.DEAD_NOW
    assert x[EXHIBIT]["in_live_search"] in ("yes", "no")
    assert x[SOL_USDC]["primary"] == ck.NOT_CHECKED and "Live checks are off" in x[SOL_USDC]["why"]


def test_case7_daily_cap_blocks_every_call():
    from app.common import LiveBudget
    b = LiveBudget(cap=5)
    b.spend(5)
    pools = [FakePool(addr(i, "Q"), NOW - pd.Timedelta(days=60), lambda t: 2000.0) for i in range(3)]
    rows, _ = ck.parse_paste("\n".join(p.address for p in pools))
    src, client = live(pools, daily=b)
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert client.calls_made == 0
    assert all(r["primary"] == ck.NOT_CHECKED and "paused for today" in r["why"] for r in res.results)


def test_case7_page_without_key_makes_no_call(use_results):
    at = AppTest.from_file("../app/pages/check.py", default_timeout=30).run()
    assert not at.exception and any("Demo: 10 pools" in s.value for s in at.subheader)
    demo = at.dataframe[0].value                                 # the demo table renders, short ids, all columns
    assert list(demo.columns) == ["LINE", "POOL", "FLAG", "ALSO FLAGGED", "EXIT-HOUR $", "EXIT PRICE ÷ LAST TRADABLE",
                                  "MODELLED FILL $"]
    assert demo["POOL"].iloc[0] == "4zt9…PQFk" and demo["EXIT PRICE ÷ LAST TRADABLE"].iloc[0] == "10,063,707×"
    assert any(EXHIBIT in t.value and "$2.60" in t.value for t in at.text)  # full address + reason in the WHY line
    at.text_area(key="check_paste").input(f"{SOL_USDC}\n{EXHIBIT}\n").run()
    at.button[0].click().run()                                   # use_results fails the test on any API call
    assert not at.exception
    table = at.dataframe[0].value
    assert set(table["FLAG"]) == {ck.NOT_CHECKED}
    assert any("Live checks are off" in c.value for c in at.caption)


def test_case7_page_pauses_when_daily_budget_is_used(use_results, monkeypatch):
    from app.common import live_budget
    import graveyard.checker

    class NoClient:
        def __init__(self, *a, **k):
            raise AssertionError("no API client may be built when the budget is used up")

    monkeypatch.setattr(config, "has_key", lambda: True)
    monkeypatch.setattr(graveyard.checker, "CheckClient", NoClient)
    live_budget.clear()
    b = live_budget()
    b.spend(b.cap)
    try:
        at = AppTest.from_file("../app/pages/check.py", default_timeout=30).run()
        at.text_area(key="check_paste").input(SOL_USDC).run()
        at.button[0].click().run()
        assert not at.exception
        assert any("paused for today" in c.value for c in at.caption)
    finally:
        live_budget.clear()


# ================================================================ budget, 429, client
def test_rate_limit_429_marks_the_rest_not_checked():
    pools = [FakePool(addr(i, "R"), NOW - pd.Timedelta(days=60), lambda t: 2000.0) for i in range(3)]
    rows, _ = ck.parse_paste("\n".join(p.address for p in pools))
    src, client = live(pools, fail={"/ohlcv/day": 429})
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert all(r["primary"] == ck.NOT_CHECKED and "rate limit" in r["why"] for r in res.results)
    assert client.calls_made == 2                                  # batch + the one call that got the 429


def test_session_cap():
    pools = [FakePool(addr(i, "S"), NOW - pd.Timedelta(days=60), lambda t: 2000.0) for i in range(3)]
    rows, _ = ck.parse_paste("\n".join(p.address for p in pools))
    src, client = live(pools, session_used=ck.CALLS_PER_SESSION - 2)
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert client.calls_made == 2
    assert any("limit for this session" in r["why"] for r in res.results)


def test_check_client_settings():
    c = ck.CheckClient()
    assert c.timeout == 10.0 and c.max_retries == 1


def test_live_source_meter_counts_retries(monkeypatch):
    class TwoCalls:
        calls_made = 0

        def get(self, path, params=None):
            self.calls_made += 2  # one retry inside the client
            return {"data": []}

    meter = ck.CallMeter()
    ck.LiveSource(TwoCalls(), meter).pools([WSOL_MINT])
    assert meter.check_used == 2 and meter.session_used == 2


# ================================================================ parser
def test_parse_paste_urls_dedupe_and_size():
    text = (f"https://www.geckoterminal.com/solana/pools/{EXHIBIT}\n"
            f"https://solscan.io/account/{EXHIBIT}#defi\n"
            f"{SOL_USDC} , note\n")
    rows, rej = ck.parse_paste(text, size=1000.0)
    assert [r.pool for r in rows] == [EXHIBIT, SOL_USDC] and all(r.size == 1000.0 for r in rows)
    assert [r.reason for r in rej] == ["duplicate of line 1"]


def test_parse_csv_limits_and_errors():
    assert ck.parse_csv(b"x" * (ck.MAX_UPLOAD_BYTES + 1))[2] == "The file is larger than 200 KB."
    assert ck.parse_csv(b"pool_address\n" + b"x" * (ck.MAX_UPLOAD_BYTES - 20))[2] is None
    assert "pool_address column" in ck.parse_csv(b"address,when\nabc,1\n")[2]
    csv = (f"pool_address,entry_time,size_usd\n{EXHIBIT},not a time,500\n{SOL_USDC},,5\n"
           f"{addr(1)},2025-01-01,abc\n").encode()
    rows, rej, err = ck.parse_csv(csv, now=NOW)
    assert err is None and rows == []
    assert [r.reason for r in rej] == ["entry_time not understood (use ISO 8601 or unix seconds, UTC)",
                                       "size_usd must be between 10 and 100,000",
                                       "size_usd must be between 10 and 100,000"]


def test_parse_csv_future_and_size_default():
    future = (NOW + pd.Timedelta(days=1)).isoformat()
    csv = f"pool_address,entry_time,exit_time\n{EXHIBIT},{future},\n{SOL_USDC},,\n".encode()
    rows, rej, _ = ck.parse_csv(csv, now=NOW)
    assert [r.reason for r in rej] == ["entry_time is in the future"]
    assert rows[0].size == ck.SIZE_DEFAULT and rows[0].entry is None


def test_entry_before_pool_creation_is_rejected():
    p = FakePool(addr(1, "N"), NOW - pd.Timedelta(days=5), lambda t: 2000.0)
    row = ck.Row(4, p.address, NOW - pd.Timedelta(days=6), NOW - pd.Timedelta(days=1), 500.0)
    src, _ = live([p])
    res = ck.run_check([row], {}, src, CM(), now=NOW)
    assert res.results == [] and res.rejected[0].line == 4
    assert res.rejected[0].reason.startswith("entry before the pool was created")


# ================================================================ verdicts
def test_primary_tag_precedence():
    out = ck.finish({}, [ck.DEAD_NOW, ck.THIN_ENTRY, ck.ZERO_FILL, ck.UNTRADABLE, ck.STOPPED], ["x"])
    assert out["primary"] == ck.STOPPED
    assert out["flags"] == [ck.STOPPED, ck.UNTRADABLE, ck.ZERO_FILL, ck.THIN_ENTRY, ck.DEAD_NOW]
    assert ck.finish({}, [], [])["primary"] == ck.NO_FLAG


def test_d3_rule_is_the_studys():
    from graveyard.posthoc import is_tradable_candle
    assert ck.is_tradable_candle is is_tradable_candle
    assert is_tradable_candle(500.0, 500.0) and not is_tradable_candle(499.99, 500.0)
    assert list(is_tradable_candle(np.array([1.0, 600.0]), 500.0)) == [False, True]


def test_thin_entry_shows_no_value_derived_from_the_entry_price():
    """FABLE R7 #3: after THIN ENTRY / NO TRADE AT ENTRY no position value, modelled fill or ~$0 flag (all would come
    from the entry price), and the WHY says why."""
    c = NOW - pd.Timedelta(days=10)
    e = c.floor("h") + pd.Timedelta(days=2)
    eh = int(e.timestamp())
    p = FakePool(addr(1, "T"), c, lambda t: 10.0 if t == eh else 5000.0, reserve=50_000)
    p.price = lambda t: 1e-7 if t == eh else 1.0           # a $10 print at a price far from the rest
    src, _ = live([p])
    x = ck.run_check([ck.Row(1, p.address, e, e + pd.Timedelta(days=1), 500.0)], {}, src, CM(), now=NOW).results[0]
    assert ck.THIN_ENTRY in x["flags"] and ck.ZERO_FILL not in x["flags"]
    assert x["modelled_fill_usd"] is None and x["modelled_fill_pct"] is None and x["entry_impact"] is None
    assert "No position value or modelled exit fill is shown" in x["why"] and "position's $" not in x["why"]


def test_concentrated_liquidity_note():
    c = NOW - pd.Timedelta(days=10)
    p = FakePool(addr(2, "T"), c, lambda t: 5000.0, reserve=50_000, dex="raydium-clmm")
    e = c.floor("h") + pd.Timedelta(days=2)
    src, _ = live([p])
    x = ck.run_check([ck.Row(1, p.address, e, e + pd.Timedelta(days=1), 500.0)], {}, src, CM(), now=NOW).results[0]
    assert x["primary"] == ck.NO_FLAG and "impact likely overstated" in x["why"]


def test_odd_data_gives_not_checked_never_an_error(monkeypatch):
    """FABLE R7 #6: an exception while evaluating one pool marks that row NOT CHECKED; the others still run."""
    pools = [FakePool(addr(i, "O"), NOW - pd.Timedelta(days=60), lambda t: 2000.0) for i in range(3)]
    rows = [ck.Row(i + 1, p.address, NOW - pd.Timedelta(days=20), NOW - pd.Timedelta(days=10), 500.0)
            for i, p in enumerate(pools)]
    real = ck.evaluate

    def flaky(row, *a, **k):
        if row.pool == pools[1].address:
            raise ZeroDivisionError("odd candle")
        return real(row, *a, **k)

    monkeypatch.setattr(ck, "evaluate", flaky)
    src, _ = live(pools)
    x = by_pool(ck.run_check(rows, {}, src, CM(), now=NOW))
    assert x[pools[1].address]["primary"] == ck.NOT_CHECKED
    assert "could not be read (ZeroDivisionError)" in x[pools[1].address]["why"]
    assert x[pools[0].address]["primary"] == x[pools[2].address]["primary"] == ck.NO_FLAG


def test_odd_csv_row_is_rejected_not_raised(monkeypatch):
    real = ck.parse_time

    def flaky(s):
        if s == "boom":
            raise OverflowError("odd")
        return real(s)

    monkeypatch.setattr(ck, "parse_time", flaky)
    csv = f"pool_address,entry_time\n{EXHIBIT},boom\n{SOL_USDC},\n".encode()
    rows, rej, err = ck.parse_csv(csv, now=NOW)
    assert err is None and [r.pool for r in rows] == [SOL_USDC]
    assert rej[0].line == 2 and rej[0].reason == "row could not be read (OverflowError)"


def test_page_says_nothing_is_stored_and_sits_second_in_the_sidebar(use_results):
    at = AppTest.from_file("../app/pages/check.py", default_timeout=30).run()
    assert any(c.value == "Nothing you paste is saved by this app." for c in at.caption)
    pages = re.findall(r'st\.Page\("app/pages/(\w+)\.py"', (ROOT / "streamlit_app.py").read_text())
    assert pages[:2] == ["lie_detector", "check"]


def test_survivorship_note_needs_young_pools_and_times():
    rows = [ck.Row(i, addr(i, "V"), NOW - pd.Timedelta(days=20)) for i in range(4)]
    res = [{"line": r.line, "pool": r.pool, "status": "alive", "primary": ck.NO_FLAG, "flags": [],
            "_created": NOW - pd.Timedelta(days=25)} for r in rows]
    s = ck.summary(res, rows, 0.995, 0.336, 0.102)
    assert s["survivor_note"].startswith(ck.SURVIVOR_SHORT) and "99.5%" in s["survivor_note"]
    assert "33.6%" in s["survivor_note"] and "10.2%" in s["survivor_note"]
    old = [{**x, "_created": NOW - pd.Timedelta(days=400)} for x in res]
    assert ck.summary(old, rows, 0.995, 0.336, 0.102)["survivor_note"] is None
    res[0]["status"] = "dead"
    assert ck.summary(res, rows, 0.995, 0.336, 0.102)["survivor_note"] is None


# ================================================================ demo JSON
def test_demo_json_is_derived_and_complete():
    demo = json.loads((ROOT / "app" / "check_demo.json").read_text())
    assert len(demo["rows"]) == 10 and len(demo["results"]) == 10
    prims = {r["primary"] for r in demo["results"]}
    assert {ck.NO_FLAG, ck.UNTRADABLE, ck.DEAD_NOW} <= prims
    assert any(ck.ZERO_FILL in r["flags"] for r in demo["results"])            # at least one ~$0-fill exit
    assert any(r["status"] == "alive" for r in demo["results"])
    text = json.dumps(demo)
    assert "ohlcv" not in text.lower()                                          # derived numbers only, no candles
    s = demo["summary"]
    assert s["untradable"] == sum(ck.UNTRADABLE in r["flags"] for r in demo["results"])
    assert "prereg D3" not in text and "post-hoc D3 rule" in text
    for r in demo["results"]:
        if ck.THIN_ENTRY in r["flags"] or ck.NO_TRADE_AT_ENTRY in r["flags"]:
            assert r["modelled_fill_usd"] is None and "position's $" not in r["why"]


# ================================================================ abuse limits (FABLE R8 group 1)
def test_paste_box_is_capped_and_rejected_table_shows_at_most_100(use_results):
    at = AppTest.from_file("../app/pages/check.py", default_timeout=30).run()
    assert at.text_area(key="check_paste").max_chars == ck.MAX_PASTE_CHARS == 20_000
    at.text_area(key="check_paste").input("\n".join(f"junk{i}" for i in range(150))).run()
    at.button[0].click().run()
    assert not at.exception
    assert len(at.dataframe[0].value) == ck.MAX_REJECTED_SHOWN == 100
    assert any("and 50 more" in c.value for c in at.caption)
    assert any("Not run (150)" in c.value for c in at.caption)


def test_tracebacks_are_hidden_from_visitors():
    import tomllib
    cfg = tomllib.loads((Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml").read_text())
    assert cfg["client"]["showErrorDetails"] == "none"


def test_one_rate_limiter_per_process_for_every_live_tool():
    from app.common import live_client, live_limiter
    a, b = live_client(), live_client()
    assert a.limiter is b.limiter is live_limiter()
    assert a.timeout == 10.0 and a.max_retries == 1
    pages = Path(__file__).resolve().parent.parent / "app" / "pages"
    for name in ("check.py", "wallet.py", "trades.py"):
        src = (pages / name).read_text()
        assert "live_client()" in src, name
        assert "Fetcher()" not in src and "CheckClient()" not in src, name  # no client with its own limiter


def test_wallet_page_shows_a_message_not_a_traceback_on_odd_data(monkeypatch):
    import graveyard.fetch
    import graveyard.wallet
    from app.common import live_budget

    class Dummy:
        def __init__(self, *a, client=None, **k):
            self.client = client

    def boom(*a, **k):
        raise KeyError("pool_address")

    monkeypatch.setattr(config, "has_key", lambda: True)
    monkeypatch.setattr(graveyard.fetch, "Fetcher", Dummy)
    monkeypatch.setattr(graveyard.wallet, "analyze_wallet", boom)
    live_budget.clear()
    try:
        at = AppTest.from_file("../app/pages/wallet.py", default_timeout=30)
        at.session_state["wallet_addr"] = "MfDuWeqSHEqTFVYZ7LoexgAK9dxk7cy4DFJWjWMGVWa"
        at.run()
        assert not at.exception
        assert any("could not be read" in e.value for e in at.error)
    finally:
        live_budget.clear()


def test_wallet_lookups_per_session():
    src = (Path(__file__).resolve().parent.parent / "app" / "pages" / "wallet.py").read_text()
    assert "MAX_WALLET_LOOKUPS = 3" in src and "about 30 calls" not in src


# ================================================================ checker correctness (FABLE R8 group 2)
def test_several_trades_in_one_pool_are_all_checked_and_share_the_daily_fetch():
    p = FakePool(addr(1, "T"), NOW - pd.Timedelta(days=40), lambda t: 2000.0, reserve=5e4)
    e0 = p.created.floor("h") + pd.Timedelta(hours=2)
    trades = [(e0, e0 + pd.Timedelta(days=3)), (e0 + pd.Timedelta(days=3), e0 + pd.Timedelta(days=9)),
              (e0 + pd.Timedelta(days=10), e0 + pd.Timedelta(days=12)), (e0, e0 + pd.Timedelta(days=3))]  # last = dup
    csv = ("pool_address,entry_time,exit_time,size_usd\n" + "".join(
        f"{p.address},{a.isoformat()},{b.isoformat()},500\n" for a, b in trades)).encode()
    rows, rej, err = ck.parse_csv(csv, now=NOW)
    assert err is None and len(rows) == 3
    assert [(r.line, r.reason) for r in rej] == [(5, "duplicate of line 2")]   # only the identical trade
    src, client = live([p])
    res = ck.run_check(rows, {}, src, CM(), now=NOW)
    assert len(res.results) == 3 and all(x["primary"] == ck.NO_FLAG for x in res.results)
    assert sum("/ohlcv/day" in q for q in client.paths) == 1                      # one daily fetch for the pool
    # windows: entry 1, exit 1 = entry 2 (re-buy in the hour of the sale, fetched once), exit 2, entry 3, exit 3
    assert sum("/ohlcv/hour" in q for q in client.paths) == 5
    s = ck.summary(res.results, rows)
    assert s["n"] == 1 and s["exits"] == 3                                        # the pool counts once


def test_same_pool_pasted_twice_is_a_duplicate():
    rows, rej = ck.parse_paste(f"{SOL_USDC}\n{SOL_USDC}")
    assert len(rows) == 1 and rej[0].reason == "duplicate of line 1"


def test_null_reserve_with_busy_volume_is_unknown_not_dead():
    p = FakePool(addr(1, "N"), NOW - pd.Timedelta(days=60), lambda t: 2000.0, reserve=None)
    rows, _ = ck.parse_paste(p.address)
    src, _ = live([p])
    x = ck.run_check(rows, {}, src, CM(), now=NOW).results[0]
    assert x["status"] == "unknown" and ck.DEAD_NOW not in x["flags"] and x["primary"] == ck.NO_FLAG
    assert "no reserve figure" in x["why"] and "Not flagged dead" in x["why"]
    # the study's own rule is untouched: a missing reserve still fails it
    from graveyard.universe import label_alive_vol
    assert label_alive_vol(1e6, None) is False


def test_null_reserve_with_little_volume_is_still_dead():
    st_ = ck.status_from_daily(pd.DataFrame({"ts": [int(NOW.timestamp()) - D], "volume_usd": [10.0]}), None, NOW)
    assert st_["alive"] is False


def test_not_checked_with_unknown_status_is_not_flagged_dead():
    x = ck.not_checked(ck.Row(1, SOL_USDC, None, None, 500.0), "why", {}, {"alive": None})
    assert x["status"] == "unknown" and ck.DEAD_NOW not in x["flags"]


def test_stopped_and_untradable_wording():
    assert ck.LEGEND[ck.STOPPED] == "No trade in the exit hour or the hour after, and no later trading day on record."
    assert "not evidence you could have sold your size" in ck.LEGEND[ck.UNTRADABLE]
    assert "could have sold at" not in ck.LEGEND[ck.UNTRADABLE]
    pools, csv = _memecoins()
    rows, _, _ = ck.parse_csv(csv, now=NOW)
    src, _ = live(pools)
    x = by_pool(ck.run_check(rows, {}, src, CM(), now=NOW))[addr(4, "M")]
    assert x["primary"] == ck.STOPPED
    assert "No trade in the exit hour or the hour after, and no later trading day on record" in x["why"]
    assert "at or after" not in x["why"]


def test_cohort_status_is_labelled_with_the_snapshot_date():
    cohort = ck.cohort_lookup(pd.read_csv(RES / "cohort.csv"), None, "2026-12-09T11:26:13Z")
    a = next(iter(cohort))
    x = ck.run_check([ck.Row(1, a, None, None, 500.0)], cohort, None, CM(), now=NOW).results[0]
    assert x["status_when"] == "as of 9 Dec 2026"
    assert ck.summary([x], [ck.Row(1, a, None, None, 500.0)])["when"] == "as of 9 Dec 2026"
    demo = json.loads((Path(__file__).resolve().parent.parent / "app" / "check_demo.json").read_text())
    assert all(r["status_when"] == "as of 9 Dec 2026" for r in demo["results"])
    assert "today" not in " ".join(r["why"] for r in demo["results"] if ck.DEAD_NOW in r["flags"]).split("Dead")[1][:4]


def test_upload_box_states_the_time_convention_and_several_trades(use_results):
    at = AppTest.from_file("../app/pages/check.py", default_timeout=30).run()
    cap = " ".join(c.value for c in at.caption)
    assert "several trades in one pool are fine" in cap
    assert "If your backtest fills at a candle's close, give that candle's start time." in cap
