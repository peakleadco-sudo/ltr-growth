"""nflverse — public, openly licensed NFL data published on GitHub.

Schedules/results (with archived closing lines, rest days, roof, surface,
kickoff weather, starting QBs), weekly team & player statistics including
EPA, and the official weekly NFL injury reports.
https://github.com/nflverse/nflverse-data
"""

from __future__ import annotations

import pandas as pd

from ..config import get_settings
from .base import Provider, TestResult


class NflverseProvider(Provider):
    id = "nflverse"
    name = "nflverse (public NFL data)"
    purpose = "NFL schedules, results, archived closing lines, team/player stats (EPA), official injury reports"
    base_url = "https://github.com/nflverse/nflverse-data"
    requires_key = False
    docs_url = "https://nflreadr.nflverse.com/articles/index.html"

    def schedule(self, cache_ttl_s: int = 1800) -> pd.DataFrame:
        df, _ = self.get_csv(get_settings().nflverse_schedule_url, cache_ttl_s=cache_ttl_s)
        return df

    def team_week_stats(self, season: int, cache_ttl_s: int = 6 * 3600) -> pd.DataFrame:
        url = f"{get_settings().nflverse_base}/stats_team/stats_team_week_{season}.csv"
        df, _ = self.get_csv(url, cache_ttl_s=cache_ttl_s)
        return df

    def player_week_stats(self, season: int, cache_ttl_s: int = 6 * 3600) -> pd.DataFrame:
        url = f"{get_settings().nflverse_base}/stats_player/stats_player_week_{season}.csv"
        df, _ = self.get_csv(url, cache_ttl_s=cache_ttl_s)
        return df

    def injuries(self, season: int, cache_ttl_s: int = 3600) -> pd.DataFrame:
        url = f"{get_settings().nflverse_base}/injuries/injuries_{season}.csv"
        df, _ = self.get_csv(url, cache_ttl_s=cache_ttl_s)
        return df

    def test_connection(self) -> TestResult:
        try:
            df = self.schedule(cache_ttl_s=0)
            seasons = sorted(df["season"].unique().tolist())
            done = int(df["home_score"].notna().sum())
            return TestResult(self.id, True, "operational",
                              f"schedule rows={len(df)} seasons {seasons[0]}-{seasons[-1]} completed={done}",
                              coverage={"seasons": [int(seasons[0]), int(seasons[-1])], "games": int(len(df))})
        except Exception as e:
            return TestResult(self.id, False, "failing", str(e))
