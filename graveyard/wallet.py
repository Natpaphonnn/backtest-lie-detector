"""'Check a wallet': a Solana wallet's recent swaps -> which pools have since died, and slippage estimates.

Data: /onchain/networks/solana/wallets/{addr}/trades (Analyst+), pools/multi, pool OHLCV (hour, day).
Two slippage estimates per swap, both labelled as estimates:
  - observed: execution price vs the mid of the hourly candle containing the swap (noisy; intrabar moves)
  - modelled: constant-product impact from the cost model with V24 from the pool's hourly volume
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .costs import CostModel, buy_impact
from .fetch import Fetcher
from .universe import QUOTE_TOKENS, label_alive

_B58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
MAX_POOLS = 25
# Wallet panel uses CoinGecko's own "inactive" notion (no valid swaps in the past 7 days, per the
# include_inactive_source changelog) because the wallet's trades are themselves recent.
WALLET_DEAD_AFTER_DAYS = 7


def is_solana_address(s: str) -> bool:
    return bool(_B58.match((s or "").strip()))


def analyze_wallet(f: Fetcher, wallet: str, cm: CostModel, days: int = 30, max_pages: int = 3) -> dict:
    wallet = wallet.strip()
    if not is_solana_address(wallet):
        raise ValueError("not a Solana base58 address")
    now = pd.Timestamp.now(tz="UTC")
    start = (now - pd.Timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")
    trades = f.wallet_trades(wallet, start, now.strftime("%Y-%m-%dT%H:%M"), max_pages=max_pages)
    if trades.empty:
        return {"trades": trades, "pools": pd.DataFrame(), "window_days": days}

    pool_vol = trades.groupby("pool_address")["volume_usd"].sum().sort_values(ascending=False)
    pools = pool_vol.head(MAX_POOLS).index.tolist()
    meta = f.pools_multi(pools).set_index("pool_address") if pools else pd.DataFrame()

    prows = []
    for a in pools:
        ltd = f.last_trade_day(a)
        reserve = meta["reserve_usd"].get(a) if not meta.empty and a in meta.index else None
        prows.append({"pool_address": a, "name": meta["name"].get(a) if a in meta.index else None,
                      "dex": meta["dex"].get(a) if a in meta.index else None,
                      "pool_created_at": meta["pool_created_at"].get(a) if a in meta.index else None,
                      "reserve_usd_now": reserve, "last_trade_day": ltd,
                      "alive_now": label_alive(ltd, reserve, now, max_days=WALLET_DEAD_AFTER_DAYS),
                      "wallet_volume_usd": float(pool_vol[a]),
                      "fee_pct": meta["pool_fee_pct"].get(a) if a in meta.index else None})
    pdf = pd.DataFrame(prows)

    # per-trade slippage estimates (only for analysed pools)
    est = []
    for a in pools:
        tr = trades[trades.pool_address == a]
        t_max = tr["block_timestamp"].max()
        t_min = tr["block_timestamp"].min() - pd.Timedelta(hours=26)
        try:
            o = f.ohlcv_window(a, t_min.floor("h"), t_max.ceil("h"), "hour", 1, use_cache=False)
        except Exception:
            o = pd.DataFrame()
        ts = o["ts"].to_numpy() if not o.empty else np.array([], dtype="int64")
        vcum = np.concatenate([[0.0], np.cumsum(o["volume_usd"].to_numpy())]) if not o.empty else np.array([0.0])
        for _, t in tr.iterrows():
            row = {"tx_hash": t["tx_hash"], "pool_address": a, "block_timestamp": t["block_timestamp"],
                   "kind": t["kind"], "volume_usd": t["volume_usd"], "obs_slippage": np.nan, "model_slippage": np.nan}
            # token being bought/sold = the non-quote side
            if t["kind"] == "buy":
                exec_px = t["price_to_usd"]
            else:
                exec_px = t["price_from_usd"]
            sec = int(t["block_timestamp"].timestamp())
            j = np.searchsorted(ts, sec, side="right") - 1
            if j >= 0 and ts[j] + 3600 > sec and exec_px:
                mid = (o["open"].iat[j] + o["close"].iat[j]) / 2
                if mid > 0:
                    sign = 1 if t["kind"] == "buy" else -1
                    row["obs_slippage"] = sign * (exec_px / mid - 1)
            hi = np.searchsorted(ts, sec, side="left")
            lo = np.searchsorted(ts, sec - 86400, side="left")
            v24 = float(vcum[hi] - vcum[lo]) if ts.size else 0.0
            if t["volume_usd"] and v24 > 0:
                row["model_slippage"] = buy_impact(float(t["volume_usd"]), cm.quote_reserve(v24))
            est.append(row)
    edf = pd.DataFrame(est)
    trades = trades.merge(edf[["tx_hash", "pool_address", "obs_slippage", "model_slippage"]]
                          .drop_duplicates(["tx_hash", "pool_address"]),
                          on=["tx_hash", "pool_address"], how="left")
    trades = trades.merge(pdf[["pool_address", "alive_now"]], on="pool_address", how="left")
    return {"trades": trades, "pools": pdf, "window_days": days,
            "quote_tokens": sorted(QUOTE_TOKENS), "analysed_pools": len(pools)}
