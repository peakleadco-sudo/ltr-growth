"""Resilient HTTP client shared by all providers.

Features: exponential backoff with jitter, Retry-After handling, per-source
rate limiting, response caching (Redis when configured, otherwise disk),
and an ``api_logs`` row for every network attempt.

On failure the caller receives an exception. Stale cached data is *never*
silently substituted: ``get(..., allow_stale=True)`` must be requested
explicitly and the returned ``Response.stale`` flag is set.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .config import get_settings

log = logging.getLogger(__name__)

RETRYABLE = {408, 425, 429, 500, 502, 503, 504}


class ProviderError(RuntimeError):
    def __init__(self, source: str, message: str, status: int | None = None):
        super().__init__(f"[{source}] {message}")
        self.source = source
        self.status = status


class NotConfiguredError(ProviderError):
    """Raised when a provider requires credentials that are not set."""


@dataclass
class Response:
    status: int
    content: bytes
    headers: dict[str, str]
    fetched_at: float
    from_cache: bool = False
    stale: bool = False

    def json(self) -> Any:
        return json.loads(self.content)

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


class _RateLimiter:
    def __init__(self, min_interval_s: float):
        self.min_interval_s = min_interval_s
        self._last = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            delta = time.monotonic() - self._last
            if delta < self.min_interval_s:
                time.sleep(self.min_interval_s - delta)
            self._last = time.monotonic()


class _Cache:
    def __init__(self) -> None:
        s = get_settings()
        self.dir = Path(s.cache_dir)
        self.redis = None
        if s.redis_url:
            try:
                import redis

                self.redis = redis.Redis.from_url(s.redis_url, socket_timeout=2)
                self.redis.ping()
            except Exception as e:  # pragma: no cover - depends on infra
                log.warning("Redis unavailable (%s); using disk cache", e)
                self.redis = None

    def _key(self, key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    def get(self, key: str) -> Response | None:
        k = self._key(key)
        raw: bytes | None = None
        if self.redis is not None:
            try:
                raw = self.redis.get(f"si:http:{k}")
            except Exception:  # pragma: no cover
                raw = None
        if raw is None:
            p = self.dir / f"{k}.bin"
            meta = self.dir / f"{k}.json"
            if p.exists() and meta.exists():
                m = json.loads(meta.read_text())
                return Response(m["status"], p.read_bytes(), m["headers"], m["fetched_at"], from_cache=True)
            return None
        m_len = int.from_bytes(raw[:4], "big")
        m = json.loads(raw[4 : 4 + m_len])
        return Response(m["status"], raw[4 + m_len :], m["headers"], m["fetched_at"], from_cache=True)

    def put(self, key: str, r: Response, ttl_s: int) -> None:
        k = self._key(key)
        meta = json.dumps({"status": r.status, "headers": r.headers, "fetched_at": r.fetched_at}).encode()
        if self.redis is not None and len(r.content) < 50_000_000:
            try:
                self.redis.set(f"si:http:{k}", len(meta).to_bytes(4, "big") + meta + r.content, ex=max(ttl_s * 20, 3600))
            except Exception:  # pragma: no cover
                pass
        (self.dir / f"{k}.bin").write_bytes(r.content)
        (self.dir / f"{k}.json").write_bytes(meta)


_cache: _Cache | None = None
_limiters: dict[str, _RateLimiter] = {}


def _get_cache() -> _Cache:
    global _cache
    if _cache is None:
        _cache = _Cache()
    return _cache


def _log_api(source: str, url: str, status: int | None, ok: bool, latency_ms: float | None,
             attempt: int, from_cache: bool, remaining: int | None, error: str | None) -> None:
    """Persist an api_logs row. Never raises (logging must not break ingestion)."""
    try:
        from .db.schema import ApiLog
        from .db.session import session_scope

        # strip credentials from logged URLs
        safe_url = url
        for marker in ("apiKey=", "key=", "api_key="):
            if marker in safe_url:
                head, _, tail = safe_url.partition(marker)
                rest = tail.split("&", 1)
                safe_url = head + marker + "***" + ("&" + rest[1] if len(rest) > 1 else "")
        with session_scope() as s:
            s.add(ApiLog(source=source, endpoint=safe_url[:500], status_code=status, ok=ok,
                         latency_ms=latency_ms, attempt=attempt, from_cache=from_cache,
                         rate_limit_remaining=remaining, error=(error or None) and error[:2000]))
    except Exception as e:  # pragma: no cover
        log.debug("api log write failed: %s", e)


def _remaining(headers: dict[str, str]) -> int | None:
    for h in ("x-requests-remaining", "x-ratelimit-requests-remaining", "x-ratelimit-remaining",
              "x-rate-limit-remaining"):
        v = headers.get(h)
        if v is not None:
            try:
                return int(float(v))
            except ValueError:
                return None
    return None


def get(source: str, url: str, *, params: dict | None = None, headers: dict | None = None,
        cache_ttl_s: int = 0, min_interval_s: float = 0.0, allow_stale: bool = False,
        timeout_s: float | None = None, log_calls: bool = True) -> Response:
    """GET with retries/backoff/caching/logging.

    cache_ttl_s: serve from cache when younger than this (0 = always fetch).
    allow_stale: when *all* attempts fail, return a cached copy marked stale=True.
    """
    s = get_settings()
    cache_key = url + "?" + json.dumps(params or {}, sort_keys=True)
    cache = _get_cache()
    if cache_ttl_s > 0:
        c = cache.get(cache_key)
        if c is not None and time.time() - c.fetched_at < cache_ttl_s:
            return c

    limiter = _limiters.setdefault(source, _RateLimiter(min_interval_s))
    last_err: str = ""
    last_status: int | None = None
    for attempt in range(1, s.http_max_retries + 2):
        limiter.wait()
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout_s or s.http_timeout_s, follow_redirects=True) as client:
                r = client.get(url, params=params, headers=headers)
            latency = (time.perf_counter() - t0) * 1000
            hdrs = {k.lower(): v for k, v in r.headers.items()}
            rem = _remaining(hdrs)
            full_url = str(r.request.url)
            if r.status_code < 400:
                if log_calls:
                    _log_api(source, full_url, r.status_code, True, latency, attempt, False, rem, None)
                resp = Response(r.status_code, r.content, {k: hdrs[k] for k in list(hdrs)[:40]}, time.time())
                if cache_ttl_s > 0 or allow_stale:
                    cache.put(cache_key, resp, cache_ttl_s or 3600)
                return resp
            last_status = r.status_code
            last_err = f"HTTP {r.status_code}: {r.text[:300]}"
            if log_calls:
                _log_api(source, full_url, r.status_code, False, latency, attempt, False, rem, last_err)
            if r.status_code not in RETRYABLE:
                break
            retry_after = r.headers.get("retry-after")
            delay = float(retry_after) if retry_after and retry_after.isdigit() else None
        except httpx.HTTPError as e:
            latency = (time.perf_counter() - t0) * 1000
            last_err = f"{type(e).__name__}: {e}"
            if log_calls:
                _log_api(source, url, None, False, latency, attempt, False, None, last_err)
            delay = None
        if attempt <= s.http_max_retries:
            backoff = delay if delay is not None else min(60.0, (2 ** (attempt - 1)) + random.random())
            time.sleep(backoff)

    if allow_stale:
        c = cache.get(cache_key)
        if c is not None:
            c.stale = True
            log.warning("[%s] serving STALE cache for %s after failure: %s", source, url, last_err)
            return c
    raise ProviderError(source, f"request failed after retries: {last_err}", last_status)
