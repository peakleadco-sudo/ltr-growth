"""Provider base class and connection-test bookkeeping."""

from __future__ import annotations

import datetime as dt
import io
from dataclasses import dataclass, field

import pandas as pd

from .. import http
from ..db.schema import DataSource
from ..db.session import session_scope


@dataclass
class TestResult:
    source: str
    ok: bool
    status: str  # operational | failing | not_configured
    detail: str
    checked_at: dt.datetime = field(default_factory=lambda: dt.datetime.now(dt.timezone.utc))
    rate_limit_remaining: int | None = None
    coverage: dict | None = None


class Provider:
    id: str = ""
    name: str = ""
    purpose: str = ""
    base_url: str = ""
    requires_key: bool = False
    docs_url: str = ""

    def configured(self) -> bool:
        return not self.requires_key

    def _require(self) -> None:
        if not self.configured():
            raise http.NotConfiguredError(self.id, f"{self.name} API key is not configured")

    def test_connection(self) -> TestResult:  # pragma: no cover - overridden
        raise NotImplementedError

    # helpers ------------------------------------------------------------
    def get(self, url: str, **kw) -> http.Response:
        return http.get(self.id, url, **kw)

    def get_csv(self, url: str, *, cache_ttl_s: int = 3600, compression: str | None = None,
                dtype: dict | None = None, allow_stale: bool = False) -> tuple[pd.DataFrame, http.Response]:
        r = self.get(url, cache_ttl_s=cache_ttl_s, allow_stale=allow_stale, timeout_s=300)
        df = pd.read_csv(io.BytesIO(r.content), compression=compression, dtype=dtype, low_memory=False)
        return df, r


def record_test(p: Provider, res: TestResult) -> None:
    with session_scope() as s:
        row = s.get(DataSource, p.id)
        if row is None:
            row = DataSource(id=p.id, name=p.name, purpose=p.purpose, base_url=p.base_url,
                             requires_key=p.requires_key)
            s.add(row)
        row.name, row.purpose, row.base_url, row.requires_key = p.name, p.purpose, p.base_url, p.requires_key
        row.configured = p.configured()
        row.status = res.status
        row.last_test_at = res.checked_at
        if res.ok:
            row.last_success_at = res.checked_at
        else:
            row.last_error_at = res.checked_at
            row.last_error = res.detail[:2000]
        if res.rate_limit_remaining is not None:
            row.rate_limit_remaining = res.rate_limit_remaining
        if res.coverage is not None:
            row.coverage = res.coverage


def mark_success(source_id: str, coverage: dict | None = None) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    with session_scope() as s:
        row = s.get(DataSource, source_id)
        if row is not None:
            row.last_success_at = now
            row.status = "operational"
            if coverage:
                row.coverage = {**(row.coverage or {}), **coverage}


def mark_failure(source_id: str, error: str) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    with session_scope() as s:
        row = s.get(DataSource, source_id)
        if row is not None:
            row.last_error_at = now
            row.last_error = error[:2000]
            row.status = "failing"
