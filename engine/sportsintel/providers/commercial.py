"""Credentialed / external providers: SportsDataIO, API-Sports, The Odds API, Open-Meteo.

Each adapter returns the provider's raw records plus a normaliser to the
canonical schema. Status is only reported "operational" after
``test_connection()`` succeeds against the live service.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..config import get_settings
from ..http import NotConfiguredError
from .base import Provider, TestResult

SDIO_MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def _sdio_date(d: dt.date) -> str:
    return f"{d.year}-{SDIO_MONTHS[d.month - 1]}-{d.day:02d}"


class SportsDataIOProvider(Provider):
    id = "sportsdataio"
    name = "SportsDataIO"
    purpose = "Primary feed: schedules, scores, team/player game stats, injuries, starting lineups, depth charts, news"
    base_url = "https://api.sportsdata.io/v3"
    requires_key = True
    docs_url = "https://sportsdata.io/developers/api-documentation"

    def key_for(self, sport: str) -> str:
        s = get_settings()
        specific = {"nfl": s.sportsdataio_nfl_api_key, "nba": s.sportsdataio_nba_api_key}.get(sport, "")
        return specific or s.sportsdataio_api_key

    def configured(self, sport: str | None = None) -> bool:
        if get_settings().sportsdataio_trial:
            return False  # trial data is scrambled — treated as not configured for forecasting
        if sport:
            return bool(self.key_for(sport.lower()))
        return bool(self.key_for("nfl") or self.key_for("nba"))

    def _get(self, path: str, ttl: int = 300) -> Any:
        sport = path.split("/", 1)[0]
        key = self.key_for(sport)
        if not key or get_settings().sportsdataio_trial:
            raise NotConfiguredError(self.id, f"SportsDataIO {sport.upper()} key not configured (or trial mode)")
        headers = {"Ocp-Apim-Subscription-Key": key}
        return self.get(f"{self.base_url}/{path}", headers=headers, cache_ttl_s=ttl, min_interval_s=0.25).json()

    # NBA ---------------------------------------------------------------
    def nba_games_by_date(self, d: dt.date) -> list[dict]:
        return self._get(f"nba/scores/json/GamesByDate/{_sdio_date(d)}")

    def nba_team_game_stats_by_date(self, d: dt.date) -> list[dict]:
        return self._get(f"nba/stats/json/TeamGameStatsByDate/{_sdio_date(d)}")

    def nba_player_game_stats_by_date(self, d: dt.date) -> list[dict]:
        return self._get(f"nba/stats/json/PlayerGameStatsByDate/{_sdio_date(d)}")

    def nba_starting_lineups_by_date(self, d: dt.date) -> list[dict]:
        return self._get(f"nba/projections/json/StartingLineupsByDate/{_sdio_date(d)}", ttl=120)

    def nba_injured_players(self) -> list[dict]:
        return self._get("nba/projections/json/InjuredPlayers", ttl=600)

    def nba_news(self) -> list[dict]:
        return self._get("nba/scores/json/News", ttl=600)

    # NFL ---------------------------------------------------------------
    def nfl_scores_by_week(self, season: int, week: int, season_type: str = "REG") -> list[dict]:
        return self._get(f"nfl/scores/json/ScoresByWeek/{season}{season_type}/{week}")

    def nfl_team_game_stats(self, season: int, week: int, season_type: str = "REG") -> list[dict]:
        return self._get(f"nfl/scores/json/TeamGameStats/{season}{season_type}/{week}")

    def nfl_depth_charts(self) -> list[dict]:
        return self._get("nfl/scores/json/DepthCharts", ttl=3600)

    def nfl_news(self) -> list[dict]:
        return self._get("nfl/scores/json/News", ttl=600)

    def test_connection(self) -> TestResult:
        if get_settings().sportsdataio_trial:
            return TestResult(self.id, False, "not_configured",
                              "trial mode: SportsDataIO trial data is scrambled and is never used for forecasts")
        if not self.configured():
            return TestResult(self.id, False, "not_configured", "SPORTSDATAIO_NFL_API_KEY / SPORTSDATAIO_NBA_API_KEY not set")
        detail, ok = [], True
        for sport, path in (("nfl", "nfl/scores/json/Teams"), ("nba", "nba/scores/json/teams")):
            if not self.key_for(sport):
                detail.append(f"{sport.upper()}: no key")
                continue
            try:
                detail.append(f"{sport.upper()}: {len(self._get(path, ttl=0))} teams")
            except Exception as e:
                ok = False
                detail.append(f"{sport.upper()}: {e}")
        return TestResult(self.id, ok, "operational" if ok else "failing", "; ".join(detail))


class ApiSportsProvider(Provider):
    id = "apisports"
    name = "API-Sports"
    purpose = "Secondary feed: fixtures, scores, standings, team/player stats — used for cross-verification"
    base_url = "https://api-sports.io"
    requires_key = True
    docs_url = "https://api-sports.io/documentation"
    HOSTS = {"NBA": "https://v2.nba.api-sports.io", "NFL": "https://v1.american-football.api-sports.io"}

    def configured(self) -> bool:
        return bool(get_settings().apisports_api_key)

    def _get(self, league: str, path: str, params: dict | None = None, ttl: int = 300) -> dict:
        self._require()
        headers = {"x-apisports-key": get_settings().apisports_api_key}
        body = self.get(f"{self.HOSTS[league]}/{path}", params=params, headers=headers, cache_ttl_s=ttl,
                        min_interval_s=6.5).json()  # free tier: 10 requests/minute
        if body.get("errors"):
            from ..http import ProviderError

            raise ProviderError(self.id, f"API error: {body['errors']}")
        return body

    def games_by_date(self, league: str, d: dt.date) -> list[dict]:
        params = {"date": d.isoformat()}
        if league == "NFL":
            params["league"] = "1"
        return self._get(league, "games", params)["response"]

    def test_connection(self) -> TestResult:
        if not self.configured():
            return TestResult(self.id, False, "not_configured", "APISPORTS_API_KEY not set")
        try:
            body = self._get("NBA", "status", ttl=0)
            req = body.get("response", {}).get("requests", {})
            remaining = None
            if req:
                remaining = int(req.get("limit_day", 0)) - int(req.get("current", 0))
            return TestResult(self.id, True, "operational", f"account status ok: {req}", rate_limit_remaining=remaining)
        except Exception as e:
            return TestResult(self.id, False, "failing", str(e))


class OddsApiProvider(Provider):
    """Historical market data for research benchmarks only (never used for wagering)."""

    id = "oddsapi"
    name = "The Odds API"
    purpose = "Historical market snapshots for calibration benchmarks and retrospective research (no wagering)"
    base_url = "https://api.the-odds-api.com/v4"
    requires_key = True
    docs_url = "https://the-odds-api.com/liveapi/guides/v4/"
    SPORT_KEYS = {"NBA": "basketball_nba", "NFL": "americanfootball_nfl"}

    def configured(self) -> bool:
        return bool(get_settings().odds_api_key)

    def historical_odds(self, league: str, at: dt.datetime, markets: str = "h2h,spreads,totals") -> dict:
        """Snapshot of archived odds at timestamp `at` (requires a paid Odds API plan)."""
        self._require()
        params = {"apiKey": get_settings().odds_api_key, "regions": "us", "markets": markets,
                  "oddsFormat": "american", "date": at.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        return self.get(f"{self.base_url}/historical/sports/{self.SPORT_KEYS[league]}/odds", params=params,
                        cache_ttl_s=30 * 86400, min_interval_s=1.0).json()

    def test_connection(self) -> TestResult:
        if not self.configured():
            return TestResult(self.id, False, "not_configured", "ODDS_API_KEY not set")
        try:
            r = self.get(f"{self.base_url}/sports", params={"apiKey": get_settings().odds_api_key})
            rem = r.headers.get("x-requests-remaining")
            return TestResult(self.id, True, "operational", f"sports listed={len(r.json())}",
                              rate_limit_remaining=int(float(rem)) if rem else None)
        except Exception as e:
            return TestResult(self.id, False, "failing", str(e))


class OpenMeteoProvider(Provider):
    id = "openmeteo"
    name = "Open-Meteo"
    purpose = "Stadium weather: forecasts (live) and archived forecasts/observations (backtests)"
    base_url = "https://api.open-meteo.com/v1"
    requires_key = False
    docs_url = "https://open-meteo.com/en/docs"
    HOURLY = "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m"

    def _params(self, lat: float, lon: float, start: dt.date, end: dt.date) -> dict:
        p = {"latitude": lat, "longitude": lon, "hourly": self.HOURLY, "timezone": "UTC",
             "start_date": start.isoformat(), "end_date": end.isoformat(), "wind_speed_unit": "kmh"}
        if get_settings().openmeteo_api_key:
            p["apikey"] = get_settings().openmeteo_api_key
        return p

    def _host(self, sub: str = "api") -> str:
        # commercial subscriptions use the "customer-" hosts together with &apikey=
        return f"https://customer-{sub}.open-meteo.com" if get_settings().openmeteo_api_key else f"https://{sub}.open-meteo.com"

    def forecast(self, lat: float, lon: float, day: dt.date) -> dict:
        return self.get(f"{self._host()}/v1/forecast", params=self._params(lat, lon, day, day), cache_ttl_s=1800).json()

    def historical_forecast(self, lat: float, lon: float, day: dt.date) -> dict:
        """What the forecast said at the time (avoids look-ahead in backtests)."""
        return self.get(f"{self._host('historical-forecast-api')}/v1/forecast",
                        params=self._params(lat, lon, day, day), cache_ttl_s=30 * 86400).json()

    @staticmethod
    def at_hour(payload: dict, when_utc: dt.datetime) -> dict | None:
        h = payload.get("hourly") or {}
        times = h.get("time") or []
        target = when_utc.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:00")
        if target not in times:
            return None
        i = times.index(target)
        return {"temperature_c": h["temperature_2m"][i], "humidity_pct": h["relative_humidity_2m"][i],
                "precipitation_mm": h["precipitation"][i], "wind_speed_kph": h["wind_speed_10m"][i],
                "wind_direction_deg": h["wind_direction_10m"][i], "valid_time": target}

    def test_connection(self) -> TestResult:
        try:
            d = self.forecast(40.81, -74.07, dt.date.today())
            ok = "hourly" in d
            return TestResult(self.id, ok, "operational" if ok else "failing",
                              "forecast endpoint responded" if ok else str(d)[:300])
        except Exception as e:
            return TestResult(self.id, False, "failing", str(e))
