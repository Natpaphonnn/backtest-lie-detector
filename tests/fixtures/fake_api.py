"""A network-free stand-in for the CoinGecko on-chain API, for the end-to-end test.

All data here is SYNTHETIC (deterministic, seeded) and shaped exactly like the real JSON:API responses
(pools/multi, ohlcv/{hour,day}, new_pools). It is test input only and never shown as a result.
"""
from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd

H = 3600
WSOL = "So11111111111111111111111111111111111111112"


class FakeResponse:
    def __init__(self, status: int, payload: dict | None = None, headers: dict | None = None):
        self.status_code = status
        self._payload = payload or {}
        self.text = json.dumps(self._payload)
        self.headers = headers or {}

    def json(self):
        return self._payload


def make_pools(now: pd.Timestamp, seed: int = 7) -> list[dict]:
    """8 pumpswap pools created in May 2025: 4 survivors, 3 dead (rugged / faded), 1 ineligible (tiny launch)."""
    rng = np.random.default_rng(seed)
    pools = []
    t_base = pd.Timestamp("2025-05-03T14:10:00Z")
    for i in range(8):
        kind = "alive" if i < 4 else ("dead" if i < 7 else "tiny")
        t0 = t_base + pd.Timedelta(hours=i)
        n = 37 * 24 if kind != "dead" else int(rng.integers(20, 200))
        drift = 0.004 if kind == "alive" else -0.03
        price = 1e-4 * np.exp(np.cumsum(rng.normal(drift, 0.08, n)))
        if kind == "dead":
            price[-3:] *= [0.3, 0.1, 0.02]  # rug at the end
        vol = rng.uniform(2_000, 40_000, n) if kind != "tiny" else rng.uniform(1, 20, n)
        pools.append({"address": f"Pool{i:02d}" + "x" * 30, "kind": kind, "t0": t0,
                      "price": price, "vol": vol,
                      "last_trade": (now - pd.Timedelta(days=1)) if kind == "alive" else t0 + pd.Timedelta(hours=n)})
    return pools


def _pool_json(p: dict, now: pd.Timestamp) -> dict:
    alive = p["kind"] == "alive"
    return {"id": f"solana_{p['address']}", "type": "pool",
            "attributes": {"address": p["address"], "name": "MEME / SOL", "pool_created_at": p["t0"].isoformat(),
                           "pool_fee_percentage": "0.25", "reserve_in_usd": "25000" if alive else "12.5",
                           "volume_usd": {"h24": "9000" if alive else "0"}, "fdv_usd": "100000",
                           "transactions": {"h24": {"buys": 10, "sells": 9}}},
            "relationships": {"dex": {"data": {"id": "pumpswap", "type": "dex"}},
                              "base_token": {"data": {"id": f"solana_Tok{p['address'][4:6]}", "type": "token"}},
                              "quote_token": {"data": {"id": f"solana_{WSOL}", "type": "token"}}}}


class FakeSession:
    def __init__(self, now: pd.Timestamp, fail_first: bool = True):
        self.now = now
        self.pools = {p["address"]: p for p in make_pools(now)}
        self.calls: list[str] = []
        self._fail_first = fail_first

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(url)
        if self._fail_first:  # exercise retry/backoff once
            self._fail_first = False
            return FakeResponse(429, {"error": "rate limited"}, {"retry-after": "0"})
        params = params or {}
        if m := re.search(r"/pools/multi/([^/?]+)$", url):
            items = [_pool_json(self.pools[a], self.now) for a in m.group(1).split(",") if a in self.pools]
            return FakeResponse(200, {"data": items})
        if m := re.search(r"/pools/([^/]+)/ohlcv/(hour|day)$", url):
            p = self.pools.get(m.group(1))
            if p is None:
                return FakeResponse(404, {"errors": [{"status": "404"}]})
            if m.group(2) == "day":
                d = int(p["last_trade"].floor("D").timestamp())
                return FakeResponse(200, {"data": {"attributes": {"ohlcv_list": [[d, 1, 1, 1, 1, 100.0]]}}})
            start = int(p["t0"].floor("h").timestamp())
            ts = start + H * np.arange(len(p["price"]))
            before = int(params.get("before_timestamp") or 2**62)
            limit = int(params.get("limit", 100))
            rows, prev = [], p["price"][0]
            for t, c, v in zip(ts, p["price"], p["vol"]):
                rows.append([int(t), prev, max(prev, c), min(prev, c), c, v])
                prev = c
            rows = [r for r in rows if r[0] <= before][-limit:][::-1]  # API returns newest first
            return FakeResponse(200, {"data": {"attributes": {"ohlcv_list": rows}}})
        if url.endswith("/new_pools"):
            page = int(params.get("page", 1))
            if page > 2:
                return FakeResponse(200, {"data": []})
            items = []
            for j in range(20):
                items.append({"id": f"solana_New{page}{j:02d}", "type": "pool",
                              "attributes": {"address": f"New{page}{j:02d}", "pool_created_at": self.now.isoformat(),
                                             "reserve_in_usd": str(10_000 + 500 * j),
                                             "volume_usd": {"h24": str(20_000 + 1_000 * j)}},
                              "relationships": {"dex": {"data": {"id": "pumpswap"}},
                                                "base_token": {"data": {"id": f"solana_T{page}{j}"}},
                                                "quote_token": {"data": {"id": f"solana_{WSOL}"}}}})
            return FakeResponse(200, {"data": items})
        return FakeResponse(404, {"error": f"unrouted {url}"})
