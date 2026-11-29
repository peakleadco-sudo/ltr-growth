"""Public NBA historical dataset (NBA.com stats exports, 2010-11 to 2023-24).

Repository: https://github.com/NocturneBear/NBA-Data-2010-2024 — team game
totals and player box scores (including DNP records) for regular season
and playoffs. Historical only; current-season NBA data requires
SportsDataIO or API-Sports credentials.
"""

from __future__ import annotations

import pandas as pd

from ..config import get_settings
from .base import Provider, TestResult


class NbaPublicProvider(Provider):
    id = "nba_public"
    name = "NBA historical dataset (public, NBA.com exports)"
    purpose = "NBA team game totals and player box scores 2010-11 through 2023-24 for model training/backtests"
    base_url = "https://github.com/NocturneBear/NBA-Data-2010-2024"
    requires_key = False

    def _url(self, name: str) -> str:
        return f"{get_settings().nba_public_base}/{name}"

    def team_totals(self) -> pd.DataFrame:
        frames = []
        for name, stype in (("regular_season_totals_2010_2024.csv", "REG"), ("play_off_totals_2010_2024.csv", "POST")):
            df, _ = self.get_csv(self._url(name), cache_ttl_s=7 * 86400, dtype={"GAME_ID": str})
            df["SEASON_TYPE"] = stype
            frames.append(df)
        return pd.concat(frames, ignore_index=True)

    def box_scores(self) -> pd.DataFrame:
        frames = []
        names = [(f"regular_season_box_scores_2010_2024_part_{i}.csv", "REG") for i in (1, 2, 3)]
        names.append(("play_off_box_scores_2010_2024.csv", "POST"))
        for name, stype in names:
            df, _ = self.get_csv(self._url(name), cache_ttl_s=7 * 86400, dtype={"gameId": str})
            df["season_type"] = stype
            frames.append(df)
        return pd.concat(frames, ignore_index=True)

    def test_connection(self) -> TestResult:
        try:
            r = self.get(self._url("README.md"), cache_ttl_s=0)
            ok = r.status == 200 and b"NBA" in r.content
            return TestResult(self.id, ok, "operational" if ok else "failing",
                              "dataset reachable (historical 2010-11..2023-24)" if ok else "unexpected content",
                              coverage={"seasons": ["2010-11", "2023-24"]})
        except Exception as e:
            return TestResult(self.id, False, "failing", str(e))
