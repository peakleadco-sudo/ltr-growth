"""Provider registry."""

from __future__ import annotations

from .base import Provider, TestResult, record_test
from .commercial import ApiSportsProvider, OddsApiProvider, OpenMeteoProvider, SportsDataIOProvider
from .llm import AnthropicProvider
from .nba_public import NbaPublicProvider
from .nflverse import NflverseProvider

PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        SportsDataIOProvider(), ApiSportsProvider(), OddsApiProvider(), OpenMeteoProvider(),
        NflverseProvider(), NbaPublicProvider(), AnthropicProvider(),
    )
}


def test_all() -> list[TestResult]:
    out = []
    for p in PROVIDERS.values():
        res = p.test_connection()
        record_test(p, res)
        out.append(res)
    return out
