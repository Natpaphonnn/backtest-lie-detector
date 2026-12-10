"""Check your backtest: a TOOL, not part of the pre-registered study (spec: AGENT_PROMPT 10 Dec, as edited by FABLE R6
section C). It reads a trader's list of Solana pools (and optional entry / exit times) and flags hours where the data
shows too little trading for the trade as entered. It reuses the study's code and never writes results:

- alive today: `universe.label_alive_vol` (prereg D1: >= $1k volume in 30 days and >= $1k reserve);
- untradable exit price: `posthoc.is_tradable_candle` (the study's post-hoc D3 rule, written after its results: a
  candle is tradable if its USD volume is at least
  the trade size);
- modelled fills: the pre-registered depth model (`costs`, k by pool-age bucket, `engine._v24_before`), only inside
  its calibrated range (pool age <= 888 h, prereg §13.1).

Everything here is pure: the network sits behind a `source` object, so the logic is tested without calls.
"""
from __future__ import annotations

import io
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

import pandas as pd

from .client import APIError, OnchainClient, RateLimiter
from .costs import CostModel, buy_impact, execute_buy, execute_sell, sell_proceeds
from .engine import H, _arrays, _v24_before
from .fetch import OHLCV_COLS, parse_pool
from .posthoc import is_tradable_candle
from .universe import ALIVE_MIN_VOL30_USD, DATA_DAYS_AFTER_LAUNCH, label_alive_vol

# ---------------------------------------------------------------- limits (FABLE R6 §C)
MAX_ROWS = 50
MAX_PASTE_CHARS = 20_000  # the paste box's limit; longer input is refused, never parsed
MAX_REJECTED_SHOWN = 100
MAX_UPLOAD_BYTES = 200_000
SIZE_DEFAULT, SIZE_MIN, SIZE_MAX = 500.0, 10.0, 100_000.0
MODEL_MAX_AGE_H = 24 * DATA_DAYS_AFTER_LAUNCH  # 888 h: the oldest pool age the study's engine ever filled at
ZERO_FILL_FRAC = 0.01  # "~$0 exit fill": modelled proceeds, before the flat network fee, under 1% of position value
COLLAPSE_FRAC = 0.01   # position worth under 1% of the trade size at the exit price: the price, not depth, took it
HOURLY_ROWS, DAILY_ROWS = 30, 31
CALLS_PER_CHECK, CALLS_PER_SESSION = 160, 600
TIME_CAP_S = 60.0
CL_DEX_HINTS = ("clmm", "dlmm", "whirlpool")  # concentrated-liquidity DEX ids (plus "orca": its pools are whirlpools)

# ---------------------------------------------------------------- tags, in order of precedence (FABLE R6 §C 4.5)
NOT_A_POOL, NOT_CHECKED = "NOT A POOL", "NOT CHECKED"
NO_TRADE_AT_ENTRY, STOPPED, UNTRADABLE = "NO TRADE AT ENTRY", "STOPPED BEFORE EXIT", "UNTRADABLE EXIT PRICE"
ZERO_FILL, THIN_ENTRY, DEAD_NOW, NO_FLAG = "~$0 EXIT FILL (modelled)", "THIN ENTRY", "DEAD NOW", "NO FLAG"
PRECEDENCE = (NOT_A_POOL, NOT_CHECKED, NO_TRADE_AT_ENTRY, STOPPED, UNTRADABLE, ZERO_FILL, THIN_ENTRY, DEAD_NOW)
LEGEND = {
    NO_FLAG: "Nothing in the data contradicts the trade as entered. This is not a certificate.",
    DEAD_NOW: "Under $1k traded in the last 30 days or under $1k in reserves today (the study's alive rule).",
    NO_TRADE_AT_ENTRY: "Nothing traded in the entry hour or the hour after it.",
    THIN_ENTRY: "Less than your trade size traded in the entry hour.",
    STOPPED: "No trade in the exit hour or the hour after, and no later trading day on record.",
    UNTRADABLE: "Less than your trade size traded in the exit hour (the study's post-hoc D3 rule), so that hour's "
                "price is not evidence you could have sold your size.",
    ZERO_FILL: "Under the study's depth model, selling returns less than 1% of the position's value (modelled).",
    NOT_A_POOL: "CoinGecko has no Solana pool at this address.",
    NOT_CHECKED: "Not checked this time (limit, timeout or live checks off); run again to continue.",
}
NOT_A_POOL_HINT = ("If this is a token or a wallet, paste the pool address instead; for wallets use Check a wallet.")

# ---------------------------------------------------------------- copy (FABLE R6 §C 5)
SURVIVOR_SHORT = ("Every pool on this list still trades. If you chose them from a list of pools that exist today, "
                  "your backtest never saw the ones that died.")


def survivor_long(dead_share: float, surv: float, allg: float) -> str:
    return (f"{SURVIVOR_SHORT} In our sample of Q2 2025 launch pools, {dead_share:.1%} are dead now, and a "
            f"survivor-only test showed {surv:.1%} winning trades against {allg:.1%} across all pools, before costs.")


# ================================================================ input parsing
_B58 = "1-9A-HJ-NP-Za-km-z"
_B58_TOKEN = re.compile(rf"(?<![{_B58}])[{_B58}]{{32,44}}(?![{_B58}])")
_EVM = re.compile(r"0x[0-9a-fA-F]{40}(?![0-9a-fA-F])")


@dataclass
class Row:
    line: int
    pool: str
    entry: pd.Timestamp | None = None
    exit: pd.Timestamp | None = None
    size: float = SIZE_DEFAULT
    raw: dict = field(default_factory=dict)  # the user's own columns, returned in the report


@dataclass
class Rejected:
    line: int
    text: str
    reason: str


def _show(s: str, n: int = 80) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def extract(text: str) -> tuple[list[str], list[str]]:
    """(Solana-looking addresses, EVM addresses) in a piece of text; EVM addresses are removed first so their hex
    tail is never read as base58. Works on URLs and sheet columns."""
    evm = _EVM.findall(text or "")
    rest = _EVM.sub(" ", text or "")
    return _B58_TOKEN.findall(rest), evm


def parse_paste(text: str, size: float = SIZE_DEFAULT) -> tuple[list[Row], list[Rejected]]:
    rows, rej = [], []
    for i, line in enumerate((text or "").splitlines(), 1):
        if not line.strip():
            continue
        addrs, evm = extract(line)
        for _ in evm:
            rej.append(Rejected(i, _show(line), "EVM address: Solana pools only"))
        for a in addrs:
            rows.append(Row(i, a, size=size, raw={"input": _show(line, 200), "pool_address": a}))
        if not addrs and not evm:
            rej.append(Rejected(i, _show(line), "No Solana address on this line"))
    return finalize(rows, rej)


def parse_time(s: str) -> pd.Timestamp | None:
    """ISO 8601 (naive = UTC) or unix seconds. None for blank; ValueError if not understood."""
    s = (s or "").strip()
    if not s:
        return None
    if re.fullmatch(r"\d{9,11}(\.\d+)?", s):
        return pd.to_datetime(float(s), unit="s", utc=True)
    try:
        t = pd.to_datetime(s, utc=True)
    except (ValueError, TypeError, OverflowError) as e:
        raise ValueError(s) from e
    if pd.isna(t):
        raise ValueError(s)
    return t


def _csv_row(line: int, rec, columns, get, now: pd.Timestamp) -> Row | Rejected:
    """One CSV row: a Row to check or a Rejected with its reason."""
    raw = {str(c): rec[c] for c in columns}
    cell = get(rec, "pool_address")
    addrs, evm = extract(cell)
    text = _show(", ".join(f"{k}={v}" for k, v in raw.items()))
    if evm and not addrs:
        return Rejected(line, text, "EVM address: Solana pools only")
    if not addrs:
        return Rejected(line, text, "pool_address is not a Solana address")
    try:
        entry = parse_time(get(rec, "entry_time"))
    except ValueError:
        return Rejected(line, text, "entry_time not understood (use ISO 8601 or unix seconds, UTC)")
    try:
        exit_ = parse_time(get(rec, "exit_time"))
    except ValueError:
        return Rejected(line, text, "exit_time not understood (use ISO 8601 or unix seconds, UTC)")
    if entry is not None and entry > now:
        return Rejected(line, text, "entry_time is in the future")
    if exit_ is not None and exit_ > now:
        return Rejected(line, text, "exit_time is in the future")
    if entry is not None and exit_ is not None and exit_ <= entry:
        return Rejected(line, text, "exit before entry")
    s = get(rec, "size_usd")
    try:
        size = float(s.replace(",", "").replace("$", "")) if s else SIZE_DEFAULT
    except ValueError:
        size = float("nan")
    if not SIZE_MIN <= size <= SIZE_MAX:
        return Rejected(line, text, "size_usd must be between 10 and 100,000")
    return Row(line, addrs[0], entry, exit_, size, raw)


def parse_csv(data: bytes, now: pd.Timestamp | None = None) -> tuple[list[Row], list[Rejected], str | None]:
    """Rows, rejected rows, and a file-level error (None if the file could be read)."""
    if len(data) > MAX_UPLOAD_BYTES:
        return [], [], f"The file is larger than {MAX_UPLOAD_BYTES // 1000} KB."
    now = now or pd.Timestamp.now(tz="UTC")
    try:
        df = pd.read_csv(io.StringIO(data.decode("utf-8-sig", errors="replace")), dtype=str, keep_default_na=False,
                         skip_blank_lines=True)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError):
        return [], [], "The file could not be read as CSV."
    cols = {str(c).strip().lstrip("﻿").lower(): c for c in df.columns}
    if "pool_address" not in cols:
        return [], [], "The CSV needs a pool_address column (entry_time, exit_time and size_usd are optional)."
    get = lambda rec, k: str(rec[cols[k]]).strip() if k in cols else ""  # noqa: E731
    rows, rej = [], []
    for idx, rec in df.iterrows():
        line = int(idx) + 2  # header is line 1
        try:
            r = _csv_row(line, rec, df.columns, get, now)
        except Exception as e:  # one odd row is listed, never a crash
            r = Rejected(line, _show(" ".join(str(v) for v in rec.values)),
                         f"row could not be read ({type(e).__name__})")
        (rej if isinstance(r, Rejected) else rows).append(r)
    rows, rej = finalize(rows, rej)
    return rows, rej, None


def finalize(rows: list[Row], rej: list[Rejected]) -> tuple[list[Row], list[Rejected]]:
    """Dedupe identical trades (same pool, entry hour, exit hour and size; keep the first) and cap at MAX_ROWS;
    later rows are listed, not dropped silently. Several different trades in one pool are all kept."""
    seen, keep = {}, []
    for r in rows:
        k = row_key(r)
        if k in seen:
            rej.append(Rejected(r.line, r.pool, f"duplicate of line {seen[k]}"))
        elif len(keep) >= MAX_ROWS:
            rej.append(Rejected(r.line, r.pool, f"not run: over the limit ({MAX_ROWS} rows per check)"))
        else:
            seen[k] = r.line
            keep.append(r)
    return keep, sorted(rej, key=lambda x: x.line)


# ================================================================ data access
class BudgetExhausted(RuntimeError):
    pass


class Source(Protocol):
    def pools(self, addrs: list[str]) -> dict[str, dict]: ...
    def daily(self, addr: str) -> pd.DataFrame: ...
    def hourly(self, addr: str, before_ts: int) -> pd.DataFrame: ...


class CallMeter:
    """Per-check, per-session and app-wide daily limits. `daily` is any object with remaining() and spend(n)."""

    def __init__(self, session_used: int = 0, daily=None, per_check: int = CALLS_PER_CHECK,
                 per_session: int = CALLS_PER_SESSION):
        self.check_used, self.session_used, self.daily = 0, session_used, daily
        self.per_check, self.per_session = per_check, per_session

    def check(self) -> None:
        if self.check_used >= self.per_check:
            raise BudgetExhausted(f"call limit for one check reached ({self.per_check})")
        if self.session_used >= self.per_session:
            raise BudgetExhausted(f"call limit for this session reached ({self.per_session})")
        if self.daily is not None and self.daily.remaining() <= 0:
            raise BudgetExhausted("live checks are paused for today (app-wide daily limit)")

    def record(self, n: int) -> None:
        self.check_used += n
        self.session_used += n
        if self.daily is not None:
            self.daily.spend(n)


class CheckClient(OnchainClient):
    """10 s timeout, at most one retry, and a short backoff, so one 429 cannot stall the page (FABLE R6 §C 7).
    The app builds every live client (checker, wallet, trade explorer) this way, on one shared limiter."""

    def __init__(self, rpm: int = 150, limiter: RateLimiter | None = None):
        super().__init__(rpm=rpm, max_retries=1, timeout=10.0, limiter=limiter)

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None) -> None:
        time.sleep(1.0)


def _ohlcv(js: dict) -> pd.DataFrame:
    lst = (((js.get("data") or {}).get("attributes") or {}).get("ohlcv_list")) or []
    df = pd.DataFrame(lst, columns=OHLCV_COLS)
    return df.astype({"ts": "int64", "open": "float64", "high": "float64", "low": "float64", "close": "float64",
                      "volume_usd": "float64"}) if len(df) else df


class LiveSource:
    """CoinGecko on-chain calls for the checker. Nothing is written to disk (no Cache)."""

    def __init__(self, client: OnchainClient, meter: CallMeter, network: str = "solana"):
        self.client, self.meter, self.net = client, meter, network

    def _get(self, path: str, params: dict) -> dict:
        self.meter.check()
        before = self.client.calls_made
        try:
            return self.client.get(path, params)
        finally:
            self.meter.record(self.client.calls_made - before)

    def pools(self, addrs: list[str]) -> dict[str, dict]:
        out = {}
        for i in range(0, len(addrs), 50):
            js = self._get(f"/networks/{self.net}/pools/multi/{','.join(addrs[i:i + 50])}",
                           {"include": "base_token,quote_token,dex"})
            for it in js.get("data", []):
                p = parse_pool(it)
                if p.get("pool_address"):
                    out[p["pool_address"]] = p
        return out

    def _candles(self, addr: str, tf: str, before: int | None, limit: int) -> pd.DataFrame:
        try:
            return _ohlcv(self._get(f"/networks/{self.net}/pools/{addr}/ohlcv/{tf}",
                                    {"aggregate": 1, "limit": limit, "currency": "usd", "before_timestamp": before}))
        except APIError as e:
            if e.status == 404:
                return pd.DataFrame(columns=OHLCV_COLS)
            raise

    def daily(self, addr: str) -> pd.DataFrame:
        return self._candles(addr, "day", None, DAILY_ROWS)

    def hourly(self, addr: str, before_ts: int) -> pd.DataFrame:
        return self._candles(addr, "hour", before_ts, HOURLY_ROWS)


def as_of_text(snapshot_at) -> str | None:
    """'9 Dec 2026' from the study's snapshot time, or None."""
    try:
        t = pd.Timestamp(snapshot_at)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(t) else f"{t.day} {t:%b %Y}"


def cohort_lookup(cohort: pd.DataFrame | None, universe: pd.DataFrame | None = None,
                  snapshot_at=None) -> dict[str, dict]:
    """The no-call path: status (prereg D1 label), DEX, creation time and megafilter visibility from the committed
    cohort.csv; the last trading day from universe_public (days after creation) when present. The status is the
    study's snapshot (`snapshot_at`), not live, and is labelled with that date."""
    if cohort is None or not len(cohort):
        return {}
    created = pd.to_datetime(cohort.pool_created_at, utc=True, format="mixed")
    last = {}
    if universe is not None and "days_to_last_trade" in universe:
        u = universe.dropna(subset=["days_to_last_trade"])
        uc = pd.to_datetime(u.pool_created_at, utc=True, format="mixed")
        lt = uc + pd.to_timedelta(u.days_to_last_trade, unit="D")
        last = {a: int(t.timestamp()) for a, t in zip(u.pool_address, lt)}
    mf = cohort["in_megafilter"] if "in_megafilter" in cohort else pd.Series(False, index=cohort.index)
    truthy = lambda v: str(v).strip().lower() in ("true", "1", "yes")  # noqa: E731
    as_of = as_of_text(snapshot_at)
    return {a: {"dex": d, "pool_created_at": c, "alive": truthy(al), "in_megafilter": truthy(m),
                "last_trade": last.get(a), "pool_fee_pct": None, "as_of": as_of}
            for a, d, c, al, m in zip(cohort.pool_address, cohort.dex, created, cohort.alive, mf)}


# ================================================================ per-pool evaluation
def is_concentrated(dex: str | None) -> bool:
    d = (dex or "").lower()
    return d == "orca" or any(h in d for h in CL_DEX_HINTS)


def _hour(t: pd.Timestamp) -> int:
    return int(t.floor("h").timestamp())


def _date(ts: int | float | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    return "—" if ts is None or pd.isna(ts) else pd.Timestamp(int(ts), unit="s", tz="UTC").strftime(fmt)


def _day(ts) -> str:  # last trade is known to the day (daily candles / days_to_last_trade)
    return _date(ts, "%Y-%m-%d")


def status_from_daily(daily: pd.DataFrame, reserve_usd: float | None, now: pd.Timestamp) -> dict:
    """Alive rule of the study (prereg D1) from the last 31 daily candles; newest candle = last trading day."""
    if daily is None or daily.empty:
        return {"alive": False, "last_trade": None, "vol30_usd": 0.0}
    end = int(now.timestamp())
    vol30 = float(daily.loc[(daily.ts >= end - 30 * 86400) & (daily.ts < end), "volume_usd"].sum())
    if (reserve_usd is None or pd.isna(reserve_usd)) and vol30 >= ALIVE_MIN_VOL30_USD:
        # The checker only (the study's rule is unchanged): a busy pool with no reserve figure is not called dead.
        return {"alive": None, "last_trade": int(daily.ts.max()), "vol30_usd": vol30, "reserve_missing": True}
    return {"alive": label_alive_vol(vol30, reserve_usd), "last_trade": int(daily.ts.max()), "vol30_usd": vol30}


def status_word(status: dict) -> str:
    if "alive" not in status or status["alive"] is None:
        return "unknown"
    return "alive" if status["alive"] else "dead"


def status_when(status: dict) -> str:
    """'today' for a live status; 'as of 9 Dec 2026' for one read from the study's cohort file."""
    return f"as of {status['as_of']}" if status.get("as_of") else "today"


def evaluate(row: Row, meta: dict, status: dict, h_entry: pd.DataFrame | None, h_exit: pd.DataFrame | None,
             cm: CostModel) -> dict:
    """Flags for one pool. `meta`: dex, pool_created_at, pool_fee_pct, in_megafilter. `status`: alive, last_trade
    (unix s of the newest candle, day resolution), plus anything known. Candle frames: hourly, may skip empty hours."""
    size, flags, why = row.size, [], []
    created = meta.get("pool_created_at")
    created_s = int(pd.Timestamp(created).timestamp()) if created is not None and not pd.isna(created) else None
    out = {"line": row.line, "pool": row.pool, "dex": meta.get("dex"), "size_usd": size,
           "in_live_search": meta.get("in_megafilter", "not checked"),
           "status": status_word(status), "status_when": status_when(status),
           "last_trade": _day(status.get("last_trade")),
           "entry_vol_1h": None, "exit_vol_1h": None, "exit_ratio": None, "exit_v24": None,
           "modelled_fill_usd": None, "modelled_fill_pct": None, "entry_impact": None, "last_trade_before_exit": None,
           "_created": None if created_s is None else pd.Timestamp(created_s, unit="s", tz="UTC")}
    alive = status.get("alive", False)
    if alive is False:
        flags.append(DEAD_NOW)
        why.append(f"Dead {status_when(status)}: under $1k traded in the last 30 days or under $1k in reserves.")
    elif alive is None:
        why.append(f"Status unknown: CoinGecko gives no reserve figure for this pool, and it traded "
                   f"${status.get('vol30_usd') or 0:,.0f} in the last 30 days, so the alive rule cannot decide. "
                   "Not flagged dead.")
    fee = meta.get("pool_fee_pct")
    tokens = None
    entry_unsupported = False

    def model_note(age_h: float) -> str | None:
        if age_h > MODEL_MAX_AGE_H:
            return (f"The pool was {age_h / 24:,.0f} days old here: outside the model's calibrated range (launch pools "
                    "up to 37 days), so no modelled number.")
        return None

    # ---- entry
    if row.entry is not None and h_entry is not None:
        eh = _hour(row.entry)
        c = h_entry[h_entry.ts < eh + 2 * H].sort_values("ts")
        v0 = float(c.loc[c.ts == eh, "volume_usd"].sum())
        v1 = float(c.loc[c.ts == eh + H, "volume_usd"].sum())
        out["entry_vol_1h"] = v0
        if v0 <= 0 and v1 <= 0:
            flags.append(NO_TRADE_AT_ENTRY)
            why.append("Nothing traded in the entry hour or the hour after it.")
        elif not is_tradable_candle(v0, size):
            flags.append(THIN_ENTRY)
            why.append(f"Only ${v0:,.2f} traded in the entry hour, less than the ${size:,.0f} trade.")
        entry_unsupported = NO_TRADE_AT_ENTRY in flags or THIN_ENTRY in flags
        if entry_unsupported:
            why.append("No position value or modelled exit fill is shown: they would come from the entry price, and "
                       "that hour traded less than your trade size, so the data does not support that price.")
        elif len(c) and created_s is not None:
            ts, o, _, cl, vc = _arrays(c)
            age = (eh - created_s) / H
            note = model_note(age)
            at = c.loc[c.ts == eh]
            mid = float(at.open.iloc[0]) if len(at) else (float(c.loc[c.ts < eh, "close"].iloc[-1])
                                                          if (c.ts < eh).any() else None)
            if note:
                why.append(note)
            elif mid:
                v24 = _v24_before(ts, vc, eh)
                q = cm.quote_reserve(v24, age)
                out["entry_impact"] = buy_impact(size, q)
                tokens = execute_buy(size, mid, v24, fee, cm, age).tokens
                if is_concentrated(meta.get("dex")):
                    why.append("Concentrated-liquidity DEX: modelled impact likely overstated.")

    # ---- exit
    if row.exit is not None and h_exit is not None:
        xh = _hour(row.exit)
        c = h_exit[h_exit.ts < xh + 2 * H].sort_values("ts")
        at = c.loc[c.ts == xh]
        vx = float(at.volume_usd.sum())
        out["exit_vol_1h"] = vx
        before = c[c.ts <= xh]
        out["last_trade_before_exit"] = _date(before.ts.max()) if len(before) else None
        traded_after = bool((c.ts >= xh).any())
        lt = status.get("last_trade")
        later_day = lt is not None and pd.Timestamp(int(lt), unit="s", tz="UTC").floor("D") > row.exit.floor("D")
        if not traded_after and not later_day:
            flags.append(STOPPED)
            why.append("No trade in the exit hour or the hour after, and no later trading day on record"
                       + (f"; last trade {out['last_trade_before_exit']} UTC." if out["last_trade_before_exit"]
                          else "."))
        prior = c[(c.ts < xh) & is_tradable_candle(c.volume_usd, size)]
        untradable = not is_tradable_candle(vx, size)
        if untradable:
            flags.append(UNTRADABLE)
            if len(at) and len(prior):
                ratio = float(at.close.iloc[0]) / float(prior.close.iloc[-1])
                out["exit_ratio"] = ratio
                why.append(f"The exit hour traded ${vx:,.2f}, less than the ${size:,.0f} position (the study's "
                           f"post-hoc D3 rule). Its close is {fmt_ratio(ratio)} the close of the last hour that traded "
                           f"at least ${size:,.0f}.")
            else:
                why.append(f"The exit hour traded ${vx:,.2f}, less than the ${size:,.0f} position (the study's "
                           "post-hoc D3 rule).")
        # modelled sale at the exit candle's price (the price a candle backtest would use)
        px_row = at if len(at) else before.tail(1)
        if len(px_row) and created_s is not None and not entry_unsupported:
            ts, _, _, _, vc = _arrays(c)
            age = (xh - created_s) / H
            note = model_note(age)
            mid = float(px_row.close.iloc[0])
            if note:
                if note not in why:
                    why.append(note)
            elif mid > 0:
                v24 = _v24_before(ts, vc, xh)
                out["exit_v24"] = v24
                toks = tokens if tokens is not None else size / mid
                # Value the position at a price that actually traded the size: the exit candle's close, or, when that
                # hour is untradable (D3), the last close that was (else the dust price inflates the value).
                ref = float(prior.close.iloc[-1]) if untradable and len(prior) else mid
                value = toks * ref
                sell = execute_sell(toks, mid, v24, fee, cm, age)
                # The 1% test measures depth: proceeds after price impact and pool fee but before the flat $0.05
                # network fee, which alone would zero any position worth a few cents.
                depth_out = sell_proceeds(toks * mid * (1 - cm.fee_frac(fee)), cm.quote_reserve(v24, age))
                out["modelled_fill_usd"], out["modelled_fill_pct"] = sell.usd, depth_out / value if value else None
                worth = toks * mid
                if tokens is not None and worth < COLLAPSE_FRAC * size:
                    why.append(f"At this hour's close the position is worth ${worth:,.2f}: the price fell "
                               f"{1 - worth / size:.3%} from your ${size:,.0f} entry, so the trade lost almost "
                               "everything at the price itself, whatever the depth.")
                if value and depth_out < ZERO_FILL_FRAC * value:
                    flags.append(ZERO_FILL)
                    why.append(f"Modelled sale returns ${depth_out:,.2f}, {depth_out / value:.2%} of the position's "
                               f"${value:,.2f} value: the 24 h before the exit traded ${v24:,.0f}, too little for the "
                               "model to absorb the sale (modelled).")
                elif untradable:
                    why.append(f"The depth model calls this exit fillable (modelled ${sell.usd:,.0f}) because the "
                               f"24 h before it traded ${v24:,.0f}; the exit hour itself traded ${vx:,.2f}. That gap "
                               "is the artefact.")
    return finish(out, flags, why)


def fmt_ratio(r: float) -> str:
    return f"{r:,.0f}×" if r >= 10 else f"{r:.3g}×"


def finish(out: dict, flags: list[str], why: list[str]) -> dict:
    flags = [t for t in PRECEDENCE if t in flags]
    out["flags"] = flags
    out["primary"] = flags[0] if flags else NO_FLAG
    out["why"] = " ".join(why) if why else "No flag: nothing in the data contradicts the trade as entered."
    return out


def not_checked(row: Row, reason: str, meta: dict | None = None, status: dict | None = None) -> dict:
    meta, status = meta or {}, status or {}
    out = {"line": row.line, "pool": row.pool, "dex": meta.get("dex"), "size_usd": row.size,
           "in_live_search": meta.get("in_megafilter", "not checked"),
           "status": status_word(status), "status_when": status_when(status),
           "last_trade": _day(status.get("last_trade"))}
    return finish(out, [NOT_CHECKED] + ([DEAD_NOW] if status.get("alive", True) is False else []), [reason])


def not_a_pool(row: Row) -> dict:
    return finish({"line": row.line, "pool": row.pool, "dex": None, "size_usd": row.size,
                   "in_live_search": "not checked", "status": "unknown", "status_when": "today", "last_trade": "—"},
                  [NOT_A_POOL], [f"CoinGecko has no Solana pool at this address. {NOT_A_POOL_HINT}"])


# ================================================================ the check
@dataclass
class CheckResult:
    results: list[dict]
    rejected: list[Rejected]
    calls: int = 0
    note: str | None = None


def run_check(rows: list[Row], cohort: dict[str, dict], source: Source | None, cm: CostModel,
              live_off_reason: str | None = None, now: pd.Timestamp | None = None,
              clock: Callable[[], float] = time.monotonic, time_cap_s: float = TIME_CAP_S,
              done: dict | None = None, progress: Callable[[int, int], None] | None = None) -> CheckResult:
    """`cohort`: address -> {dex, pool_created_at, alive, in_megafilter, last_trade}; read with no API call.
    `source` None (or live_off_reason set) = no live calls: cohort pools still get their status.
    `done`: results of earlier runs in this session, keyed by row_key(); reused, never refetched, and updated.
    `progress(i, n)` is called after each pool."""
    now = now or pd.Timestamp.now(tz="UTC")
    live = source is not None and not live_off_reason
    off = live_off_reason or "Live checks are off."
    t0, rejected, results, note = clock(), [], {}, None
    meter = getattr(source, "meter", None)
    calls0 = meter.check_used if meter else 0

    done = {} if done is None else done
    for r in rows:
        if row_key(r) in done:
            results[r.line, r.pool] = {**done[row_key(r)], "line": r.line}
    rows_left = [r for r in rows if (r.line, r.pool) not in results]
    others = [r.pool for r in rows_left if r.pool not in cohort]
    meta_live: dict[str, dict] = {}
    stop: str | None = None
    status_by_pool: dict[str, dict] = {}       # several trades in one pool: one daily fetch
    hourly_by_window: dict[tuple, pd.DataFrame] = {}  # and one fetch per distinct hourly window

    def hourly(pool: str, before: int) -> pd.DataFrame:
        if (pool, before) not in hourly_by_window:
            hourly_by_window[pool, before] = source.hourly(pool, before)
        return hourly_by_window[pool, before]

    if live and others:
        try:
            meta_live = source.pools(others)
        except BudgetExhausted as e:
            stop = f"Not checked: {e}."
        except APIError as e:
            if e.status == 404:
                meta_live = {}
            else:
                stop = ("Not checked: CoinGecko rate limit; run again to continue." if e.status == 429 else
                        "Not checked: CoinGecko did not answer in time; run again to continue.")

    for i, r in enumerate(rows_left, 1):
        if progress:
            progress(i, len(rows_left))
        if r.pool in cohort:
            c = cohort[r.pool]
            meta = {k: c.get(k) for k in ("dex", "pool_created_at", "pool_fee_pct")}
            meta["in_megafilter"] = "yes" if c.get("in_megafilter") else "no"
            status = {"alive": bool(c.get("alive")), "last_trade": c.get("last_trade"), "as_of": c.get("as_of")}
        elif not live:
            results[r.line, r.pool] = not_checked(r, off)
            continue
        elif stop:
            results[r.line, r.pool] = not_checked(r, stop)
            continue
        elif r.pool not in meta_live:
            results[r.line, r.pool] = not_a_pool(r)
            continue
        else:
            meta, status = dict(meta_live[r.pool]), None
            meta["in_megafilter"] = "not checked"
        created = meta.get("pool_created_at")
        if r.entry is not None and created is not None and not pd.isna(created) and r.entry < pd.Timestamp(created):
            rejected.append(Rejected(r.line, r.pool, f"entry before the pool was created "
                                                     f"({pd.Timestamp(created):%Y-%m-%d %H:%M} UTC)"))
            continue
        needs_candles = r.entry is not None or r.exit is not None or status is None
        if needs_candles and not live:
            results[r.line, r.pool] = not_checked(r, "Status read from the study's cohort file, not live. Entry and "
                                                     f"exit not checked. {off}", meta, status)
            continue
        if stop:
            results[r.line, r.pool] = not_checked(r, stop, meta, status or {})
            continue
        if needs_candles and clock() - t0 > time_cap_s:
            results[r.line, r.pool] = not_checked(r, "Time limit for one check reached; run again to continue "
                                                     "(pools already checked are not fetched again).", meta,
                                                  status or {})
            note = "time"
            continue
        try:
            if status is None:
                if r.pool not in status_by_pool:
                    status_by_pool[r.pool] = status_from_daily(source.daily(r.pool), meta.get("reserve_usd"), now)
                status = status_by_pool[r.pool]
            h_in = hourly(r.pool, _hour(r.entry) + 2 * H) if r.entry is not None else None
            h_out = hourly(r.pool, _hour(r.exit) + 2 * H) if r.exit is not None else None
        except BudgetExhausted as e:
            stop = f"Not checked: {e}."
            results[r.line, r.pool] = not_checked(r, stop, meta, status or {})
            continue
        except APIError as e:
            if e.status == 429:
                stop = "Not checked: CoinGecko rate limit; run again to continue."
                results[r.line, r.pool] = not_checked(r, stop, meta, status or {})
            else:
                results[r.line, r.pool] = not_checked(r, "CoinGecko did not answer in time; run again to continue.",
                                                      meta, status or {})
            continue
        try:
            results[r.line, r.pool] = done[row_key(r)] = evaluate(r, meta, status, h_in, h_out, cm)
        except Exception as e:  # odd data for one pool must never take the page down
            results[r.line, r.pool] = not_checked(r, f"Not checked: this pool's data could not be read "
                                                     f"({type(e).__name__}).", meta, status or {})

    order = {(r.line, r.pool): i for i, r in enumerate(rows)}
    res = [results[k] for k in sorted(results, key=order.get)]
    calls = (meter.check_used - calls0) if meter else 0
    return CheckResult(res, sorted(rejected, key=lambda x: x.line), calls, note)


def row_key(r: Row) -> tuple:
    return (r.pool, None if r.entry is None else _hour(r.entry), None if r.exit is None else _hour(r.exit), r.size)


# ================================================================ summary and report
def summary(results: list[dict], rows: list[Row], dead_share: float | None = None, surv: float | None = None,
            allg: float | None = None) -> dict:
    known = [x for x in results if x["status"] in ("alive", "dead")]
    exits = [x for x in results if x.get("exit_vol_1h") is not None]
    by = {(r.line, r.pool): r for r in rows}
    pools = {x["pool"]: x for x in known}  # several trades in one pool count it once
    whens = {x.get("status_when", "today") for x in pools.values()}
    out = {"n": len(pools), "dead": sum(x["status"] == "dead" for x in pools.values()), "exits": len(exits),
           "when": whens.pop() if len(whens) == 1 else "mixed",
           "untradable": sum(UNTRADABLE in x["flags"] for x in exits),
           "zero_fill": sum(ZERO_FILL in x["flags"] for x in exits), "survivor_note": None}
    if known and len(known) == len([x for x in results if x["primary"] != NOT_A_POOL]) and \
            all(x["status"] == "alive" for x in known):
        entries = [by[x["line"], x["pool"]] for x in known if (x["line"], x["pool"]) in by]
        with_entry = [r for r in entries if r.entry is not None]
        if not with_entry:
            out["survivor_note"] = SURVIVOR_SHORT
        elif len(with_entry) == len(entries) and None not in (dead_share, surv, allg):
            young = 0
            for x in known:
                r = by[x["line"], x["pool"]]
                created = x.get("_created")
                if created is not None and (r.entry - pd.Timestamp(created)) < pd.Timedelta(days=30):
                    young += 1
            if young * 2 >= len(known):
                out["survivor_note"] = survivor_long(dead_share, surv, allg)
    return out


REPORT_COLS = ("check_primary", "check_flags", "check_status", "check_last_trade_utc", "check_in_live_search",
               "check_entry_vol_1h_usd", "check_exit_vol_1h_usd", "check_exit_close_ratio",
               "check_modelled_fill_usd", "check_why")


def report(results: list[dict], rows: list[Row]) -> pd.DataFrame:
    """The user's own columns, with the check's columns appended, one row per checked pool."""
    by = {(x["line"], x["pool"]): x for x in results}
    recs = []
    for r in rows:
        x = by.get((r.line, r.pool))
        if x is None:
            continue
        recs.append({**r.raw, "check_primary": x["primary"], "check_flags": "; ".join(x["flags"]),
                     "check_status": x["status"], "check_last_trade_utc": x["last_trade"],
                     "check_in_live_search": x["in_live_search"], "check_entry_vol_1h_usd": x.get("entry_vol_1h"),
                     "check_exit_vol_1h_usd": x.get("exit_vol_1h"), "check_exit_close_ratio": x.get("exit_ratio"),
                     "check_modelled_fill_usd": x.get("modelled_fill_usd"), "check_why": x["why"]})
    return pd.DataFrame(recs)
