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
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOL_POOL = "SolUsdcPool" + "z" * 30
# reserve / 24h volume of the LIVE fake megafilter pools per age bucket (k by age, prereg §12.5 / §13.1). Queries
# starting at a bucket's youngest edge return 75% drained pools (reserve $0.01, no h1/h6 volume), like the real
# data found in the v2.3 diagnostic. The 24-48 h bucket is deliberately thin so the merge rule is exercised.
BUCKET_RATIO = {0: 0.05, 6: 0.1, 24: 0.15, 48: 0.2, 168: 0.5, 720: 1.0}
THIN_BUCKET_LO = 24


class FakeResponse:
    def __init__(self, status: int, payload: dict | None = None, headers: dict | None = None):
        self.status_code = status
        self._payload = payload or {}
        self.text = json.dumps(self._payload)
        self.headers = headers or {}

    def json(self):
        return self._payload


def make_pools(now: pd.Timestamp, seed: int = 7, n_alive: int = 4, n_dead: int = 3, n_tiny: int = 1) -> list[dict]:
    """Pumpswap pools created in May 2025: survivors, dead (rugged / faded) and ineligible (tiny launch)."""
    rng = np.random.default_rng(seed)
    pools = []
    t_base = pd.Timestamp("2025-05-03T14:10:00Z")
    for i in range(n_alive + n_dead + n_tiny):
        kind = "alive" if i < n_alive else ("dead" if i < n_alive + n_dead else "tiny")
        t0 = t_base + pd.Timedelta(hours=i)
        n = 37 * 24 if kind != "dead" else int(rng.integers(20, 200))
        drift = 0.004 if kind == "alive" else -0.03
        price = 1e-4 * np.exp(np.cumsum(rng.normal(drift, 0.08, n)))
        if kind == "dead":
            price[-3:] *= [0.3, 0.1, 0.02]  # rug at the end
        vol = rng.uniform(2_000, 40_000, n) if kind != "tiny" else rng.uniform(1, 20, n)
        pools.append({"address": f"Pool{i:03d}" + "x" * 30, "kind": kind, "t0": t0,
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
    def __init__(self, now: pd.Timestamp, fail_first: bool = True, **pool_counts):
        self.now = now
        self.pools = {p["address"]: p for p in make_pools(now, **pool_counts)}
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
        if (m := re.search(r"/pools/([^/]+)/ohlcv/(hour|day|minute)$", url)) and m.group(1) != SOL_POOL:
            p = self.pools.get(m.group(1))
            if p is None:
                return FakeResponse(404, {"errors": [{"status": "404"}]})
            if m.group(2) == "minute":  # a trade every 2 min (alive) or every 6 min (others) for the first 4 h
                step = 120 if p["kind"] == "alive" else 360
                start = int(p["t0"].timestamp()) // 60 * 60
                before = int(params.get("before_timestamp") or 2**62)
                lim = int(params.get("limit", 100))
                rows = [[t, 1, 1, 1, 1, 10.0] for t in range(start, start + 4 * H, step) if t <= before]
                return FakeResponse(200, {"data": {"attributes": {"ohlcv_list": rows[-lim:][::-1]}}})
            if m.group(2) == "day":
                # alive pools: $5k/day every day up to last_trade; dead pools: trading days only until last_trade
                first = p["t0"].floor("D")
                days = pd.date_range(first, p["last_trade"].floor("D"), freq="D")
                before = int(params.get("before_timestamp") or 2**62)
                lim = int(params.get("limit", 100))
                rows = [[int(d.timestamp()), 1, 1, 1, 1, 5_000.0] for d in days if int(d.timestamp()) <= before]
                return FakeResponse(200, {"data": {"attributes": {"ohlcv_list": rows[-lim:][::-1]}}})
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
        if url.endswith("/pools/megafilter"):
            page = int(params.get("page", 1))
            amin = float(params.get("pool_created_hour_min", 0))
            if amin > 5_000:  # a cohort-hour lookup: like D2, megafilter returns the alive pools only
                lo = self.now - pd.Timedelta(float(params["pool_created_hour_max"]), unit="h")
                hi = self.now - pd.Timedelta(amin, unit="h")
                items = [_pool_json(p, self.now) for p in self.pools.values()
                         if p["kind"] == "alive" and lo <= p["t0"] <= hi]
                return FakeResponse(200, {"data": items if page == 1 else []})
            lo_b = max(b for b in BUCKET_RATIO if b <= amin + 1e-9)
            amax = float(params.get("pool_created_hour_max", amin + 1))
            edge = abs(amin - lo_b) < 1e-9          # query starts at the bucket's youngest edge
            thin = lo_b == THIN_BUCKET_LO
            if page > 3 or (thin and page > 1):
                return FakeResponse(200, {"data": []})
            ratio = BUCKET_RATIO[lo_b]
            n_items = (10 if edge else 3) if thin else 20
            n_drained = int(0.75 * n_items) if edge else 0   # drained pools crowd the youngest edge
            age_h = amin + 0.5 * (amax - amin)
            items = []
            for j in range(n_items):
                vol = 10_000.0 * (1 + j)
                drained = j < n_drained
                v = {"h1": "0" if drained else str(0.05 * vol), "h6": "0" if drained else str(0.3 * vol),
                     "h24": str(vol)}
                items.append({"id": f"solana_Mf{amin:g}_{page}_{j}", "type": "pool",
                              "attributes": {"address": f"Mf{amin:g}_{page}_{j}",
                                             "pool_created_at": (self.now - pd.Timedelta(age_h, unit="h")).isoformat(),
                                             "reserve_in_usd": str(0.01 if drained else ratio * vol), "volume_usd": v},
                              "relationships": {"dex": {"data": {"id": "pumpswap"}},
                                                "base_token": {"data": {"id": f"solana_M{page}{j}"}},
                                                "quote_token": {"data": {"id": f"solana_{WSOL}"}}}})
            return FakeResponse(200, {"data": items})
        if url.endswith(f"/tokens/{WSOL}/pools"):
            item = {"id": f"solana_{SOL_POOL}", "type": "pool",
                    "attributes": {"address": SOL_POOL, "pool_created_at": "2021-01-01T00:00:00Z",
                                   "reserve_in_usd": "50000000", "volume_usd": {"h24": "90000000"}},
                    "relationships": {"dex": {"data": {"id": "raydium"}},
                                      "base_token": {"data": {"id": f"solana_{WSOL}"}},
                                      "quote_token": {"data": {"id": f"solana_{USDC}"}}}}
            return FakeResponse(200, {"data": [item]})
        if f"/pools/{SOL_POOL}/ohlcv/hour" in url:
            start = int(pd.Timestamp("2025-04-01", tz="UTC").timestamp())
            ts = start + H * np.arange(24 * 140)
            px = 150 + 20 * np.sin(np.arange(len(ts)) / 200)
            before = int(params.get("before_timestamp") or 2**62)
            limit = int(params.get("limit", 100))
            rows = [[int(t), float(v), float(v) + 1, float(v) - 1, float(v), 1e6] for t, v in zip(ts, px) if t <= before]
            return FakeResponse(200, {"data": {"attributes": {"ohlcv_list": rows[-limit:][::-1]}}})
        if "/trades/range" in url:
            t = pd.Timestamp(params["from"], tz="UTC")
            # pools trade from launch until their last candle (dead) or for the whole cohort period (alive)
            items = [{"attributes": {"pool_address": p["address"], "pool_dex": "pumpswap"}}
                     for p in self.pools.values()
                     if p["t0"] - pd.Timedelta(1, unit="min") <= t <= p["t0"] + pd.Timedelta(len(p["price"]), unit="h")]
            items.append({"attributes": {"pool_address": "OldPool" + "q" * 30, "pool_dex": "pumpswap"}})
            return FakeResponse(200, {"data": items, "meta": {"next_cursor": None}})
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
