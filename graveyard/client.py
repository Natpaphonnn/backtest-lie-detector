"""Minimal CoinGecko on-chain client: rate limiting, retry/backoff, key hygiene.

- With COINGECKO_API_KEY set -> Pro base (`/onchain/...`), header x-cg-pro-api-key.
- Without a key -> public GeckoTerminal base (same path minus `/onchain`), for dev only.
The key is sent only as a header to pro-api.coingecko.com and is never included in
exceptions, logs, or cache metadata.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from collections import deque
from typing import Any

import requests

from . import config

log = logging.getLogger(__name__)

RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class APIError(RuntimeError):
    def __init__(self, status: int, path: str, body: str = ""):
        super().__init__(f"HTTP {status} for {path}: {body[:300]}")
        self.status = status
        self.path = path


class RateLimiter:
    """Sliding-window limiter: at most `rpm` calls in any 60 s window (thread-safe)."""

    def __init__(self, rpm: int):
        self.rpm = max(1, rpm)
        self.calls: deque[float] = deque()
        self.lock = threading.Lock()

    def wait(self) -> None:
        while True:
            with self.lock:
                now = time.monotonic()
                while self.calls and now - self.calls[0] >= 60.0:
                    self.calls.popleft()
                if len(self.calls) < self.rpm:
                    self.calls.append(now)
                    return
                sleep_for = 60.0 - (now - self.calls[0]) + 0.01
            time.sleep(sleep_for)


class OnchainClient:
    def __init__(self, rpm: int | None = None, max_retries: int = 6, timeout: float = 30.0,
                 session: requests.Session | None = None, limiter: RateLimiter | None = None):
        self._key = config.api_key()
        self.pro = self._key is not None
        self.base = config.PRO_BASE if self.pro else config.PUBLIC_GT_BASE
        # A shared limiter (the app passes one per server process) caps all clients together; else one per client.
        self.limiter = limiter or RateLimiter(rpm or (config.DEFAULT_RPM if self.pro else config.KEYLESS_RPM))
        self.max_retries = max_retries
        self.timeout = timeout
        self.session = session or requests.Session()
        self.calls_made = 0

    def __repr__(self) -> str:  # never expose the key
        return f"OnchainClient(pro={self.pro}, calls_made={self.calls_made})"

    def _url(self, onchain_path: str) -> str:
        """`onchain_path` is given WITHOUT the /onchain prefix, e.g. '/networks/solana/pools/X'."""
        if not onchain_path.startswith("/"):
            onchain_path = "/" + onchain_path
        return f"{self.base}/onchain{onchain_path}" if self.pro else f"{self.base}{onchain_path}"

    def get(self, onchain_path: str, params: dict[str, Any] | None = None) -> dict:
        url = self._url(onchain_path)
        headers = {"accept": "application/json"}
        if self.pro:
            headers["x-cg-pro-api-key"] = self._key  # type: ignore[assignment]
        params = {k: v for k, v in (params or {}).items() if v is not None}
        for attempt in range(self.max_retries + 1):
            self.limiter.wait()
            self.calls_made += 1
            try:
                r = self.session.get(url, params=params, headers=headers, timeout=self.timeout)
            except requests.RequestException as e:  # network error: retry
                if attempt >= self.max_retries:
                    raise APIError(-1, onchain_path, type(e).__name__) from None
                self._backoff(attempt, None)
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code in RETRY_STATUS and attempt < self.max_retries:
                self._backoff(attempt, r.headers.get("retry-after"))
                continue
            raise APIError(r.status_code, onchain_path, r.text)
        raise APIError(-1, onchain_path, "retries exhausted")

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None) -> None:
        if retry_after:
            try:
                time.sleep(min(float(retry_after), 120))
                return
            except ValueError:
                pass
        time.sleep(min(60.0, (2 ** attempt) + random.uniform(0, 1)))
