"""Typed fetchers for the CoinGecko on-chain endpoints used by the project (see notes/endpoints.md)."""
from __future__ import annotations

from typing import Iterable

import pandas as pd

from .cache import Cache
from .client import APIError, OnchainClient
from .config import NETWORK

OHLCV_COLS = ["ts", "open", "high", "low", "close", "volume_usd"]
MAX_OHLCV_LIMIT = 1000


def _f(x):
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def _rel_id(rel: dict | None) -> str | None:
    if not rel or not rel.get("data"):
        return None
    return rel["data"].get("id")


def parse_pool(item: dict) -> dict:
    """Flatten one pool JSON:API object into a row."""
    a = item.get("attributes", {})
    rel = item.get("relationships", {})
    lp = a.get("launchpad_details") or {}
    vol = a.get("volume_usd") or {}
    tx24 = (a.get("transactions") or {}).get("h24") or {}
    dex = _rel_id(rel.get("dex"))
    base = _rel_id(rel.get("base_token"))
    quote = _rel_id(rel.get("quote_token"))
    return {
        "pool_address": a.get("address"),
        "name": a.get("name"),
        "dex": dex,
        "base_token": base.split("_", 1)[1] if base and "_" in base else base,
        "quote_token": quote.split("_", 1)[1] if quote and "_" in quote else quote,
        "pool_created_at": pd.to_datetime(a.get("pool_created_at"), utc=True),
        "pool_fee_pct": _f(a.get("pool_fee_percentage")),
        "reserve_usd": _f(a.get("reserve_in_usd")),
        "volume_h24_usd": _f(vol.get("h24")),
        "volume_h1_usd": _f(vol.get("h1")),
        "volume_h6_usd": _f(vol.get("h6")),
        "tx_h24": (tx24.get("buys") or 0) + (tx24.get("sells") or 0),
        "fdv_usd": _f(a.get("fdv_usd")),
        "is_bonding_curve": bool(lp),
        "lp_completed": lp.get("completed") if lp else None,
        "lp_migrated_pool": lp.get("migrated_destination_pool_address") if lp else None,
    }


class Fetcher:
    def __init__(self, client: OnchainClient | None = None, cache: Cache | None = None, network: str = NETWORK):
        self.client = client or OnchainClient()
        self.cache = cache or Cache()
        self.network = network

    # ---------- pool metadata ----------
    def pools_multi(self, addresses: Iterable[str], chunk: int | None = None) -> pd.DataFrame:
        """Current state of pools. Analyst allows 50 per call; keyless 30."""
        addrs = list(dict.fromkeys(addresses))
        chunk = chunk or (50 if self.client.pro else 30)
        rows = []
        for i in range(0, len(addrs), chunk):
            part = addrs[i:i + chunk]
            path = f"/networks/{self.network}/pools/multi/{','.join(part)}"
            params = {"include": "base_token,quote_token,dex"}
            js = self.client.get(path, params)
            rows.extend(parse_pool(it) for it in js.get("data", []))
        df = pd.DataFrame(rows)
        df["snapshot_at"] = pd.Timestamp.now(tz="UTC")
        return df

    # ---------- discovery ----------
    def megafilter_page(self, page: int = 1, **filters) -> tuple[pd.DataFrame, dict]:
        params = {"networks": self.network, "include": "base_token,quote_token,dex",
                  "sort": "pool_created_at_desc", "page": page, **filters}
        js = self.client.get("/pools/megafilter", params)
        df = pd.DataFrame([parse_pool(it) for it in js.get("data", [])])
        return df, params

    def new_pools(self, page: int = 1) -> pd.DataFrame:
        js = self.client.get(f"/networks/{self.network}/new_pools",
                             {"include": "base_token,quote_token,dex", "page": page})
        return pd.DataFrame([parse_pool(it) for it in js.get("data", [])])

    # ---------- OHLCV ----------
    def _ohlcv_call(self, addr: str, timeframe: str, aggregate: int, before_ts: int | None, limit: int) -> pd.DataFrame:
        path = f"/networks/{self.network}/pools/{addr}/ohlcv/{timeframe}"
        params = {"aggregate": aggregate, "limit": limit, "currency": "usd", "before_timestamp": before_ts}
        js = self.client.get(path, params)
        lst = (((js.get("data") or {}).get("attributes") or {}).get("ohlcv_list")) or []
        df = pd.DataFrame(lst, columns=OHLCV_COLS)
        return df

    def ohlcv_window(self, addr: str, start: pd.Timestamp, end: pd.Timestamp, timeframe: str = "hour",
                     aggregate: int = 1, use_cache: bool = True) -> pd.DataFrame:
        """All candles with start <= ts <= end, paging backwards with before_timestamp."""
        key = f"{addr}_{timeframe}{aggregate}_{int(start.timestamp())}_{int(end.timestamp())}"
        kind = "ohlcv"
        if use_cache and self.cache.has(kind, key):
            return self.cache.read(kind, key)
        start_s, before = int(start.timestamp()), int(end.timestamp())
        frames = []
        for _ in range(50):  # hard stop
            df = self._ohlcv_call(addr, timeframe, aggregate, before, MAX_OHLCV_LIMIT)
            if df.empty:
                break
            frames.append(df)
            oldest = int(df["ts"].min())
            if oldest <= start_s or len(df) < MAX_OHLCV_LIMIT:
                break
            before = oldest - 1
        out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=OHLCV_COLS)
        out = out.drop_duplicates("ts")
        out = out[(out["ts"] >= start_s) & (out["ts"] <= int(end.timestamp()))].sort_values("ts").reset_index(drop=True)
        out = out.astype({"ts": "int64", "open": "float64", "high": "float64", "low": "float64",
                          "close": "float64", "volume_usd": "float64"})
        self.cache.write(kind, key, out, f"/onchain/networks/{self.network}/pools/{{addr}}/ohlcv/{timeframe}",
                         {"addr": addr, "aggregate": aggregate, "start": start_s, "end": int(end.timestamp())})
        return out

    def daily_activity(self, addr: str, end: pd.Timestamp | None = None, days: int = 30) -> dict:
        """One call: daily candles up to `end` (None = now). Returns last trading day (newest candle; empty days
        are skipped by the API) and USD volume of candles in [end - days, end)."""
        before = int(end.timestamp()) if end is not None else None
        try:
            df = self._ohlcv_call(addr, "day", 1, before, days + 1)
        except APIError as e:
            if e.status == 404:
                return {"last_trade_day": None, "vol_usd": 0.0, "found": False}
            raise
        end_s = int((end or pd.Timestamp.now(tz="UTC")).timestamp())
        if df.empty:
            return {"last_trade_day": None, "vol_usd": 0.0, "found": True}
        win = df[(df["ts"] >= end_s - days * 86400) & (df["ts"] < end_s)]
        return {"last_trade_day": pd.to_datetime(int(df["ts"].max()), unit="s", utc=True),
                "vol_usd": float(win["volume_usd"].astype(float).sum()), "found": True}

    def last_trade_day(self, addr: str) -> pd.Timestamp | None:
        """Newest daily candle (empty days are skipped by the API) = last day with a swap."""
        try:
            df = self._ohlcv_call(addr, "day", 1, None, 1)
        except APIError as e:
            if e.status == 404:
                return None
            raise
        if df.empty:
            return None
        return pd.to_datetime(int(df["ts"].max()), unit="s", utc=True)

    # ---------- wallet ----------
    def wallet_trades(self, wallet: str, start: str | None = None, end: str | None = None,
                      max_pages: int = 5) -> pd.DataFrame:
        path = f"/networks/{self.network}/wallets/{wallet}/trades"
        params: dict = {"per_page": 300}
        if start and end:
            params.update({"from": start, "to": end})
        rows, cursor = [], None
        for _ in range(max_pages):
            js = self.client.get(path, {**params, "cursor": cursor})
            for it in js.get("data", []):
                a = it.get("attributes", {})
                rows.append({
                    "tx_hash": a.get("tx_hash"), "block_timestamp": pd.to_datetime(a.get("block_timestamp"), utc=True),
                    "pool_address": a.get("pool_address"), "pool_dex": a.get("pool_dex"), "kind": a.get("kind"),
                    "from_token": a.get("from_token_address"), "to_token": a.get("to_token_address"),
                    "from_amount": _f(a.get("from_token_amount")), "to_amount": _f(a.get("to_token_amount")),
                    "price_from_usd": _f(a.get("price_from_in_usd")), "price_to_usd": _f(a.get("price_to_in_usd")),
                    "volume_usd": _f(a.get("volume_in_usd")), "is_anomalous": a.get("is_anomalous"),
                })
            cursor = (js.get("meta") or {}).get("next_cursor")
            if not cursor:
                break
        return pd.DataFrame(rows)
