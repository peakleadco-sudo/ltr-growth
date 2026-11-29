"""NFL ingestion from nflverse into the canonical schema."""

from __future__ import annotations

import datetime as dt
import logging
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..db.repo import upsert
from ..db.schema import Game, HistoricalMarketData, Injury, Lineup, PlayerStatistics, TeamStatistics, WeatherData
from ..db.session import session_scope
from ..providers.base import mark_success
from ..providers.nflverse import NflverseProvider
from ..reference.venues import NFL_STADIUMS
from .common import nfl_team_id, seed_reference

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
SRC = "nflverse"

TEAM_STAT_COLS = [
    "completions", "attempts", "passing_yards", "passing_tds", "passing_interceptions", "sacks_suffered",
    "sack_yards_lost", "passing_epa", "passing_cpoe", "passing_first_downs", "carries", "rushing_yards", "rushing_tds",
    "rushing_epa", "rushing_first_downs", "rushing_fumbles_lost", "sack_fumbles_lost", "receiving_fumbles_lost",
    "def_sacks", "def_interceptions", "def_qb_hits", "def_tackles_for_loss", "penalties", "penalty_yards",
    "fg_made", "fg_att", "pat_made", "pat_att", "special_teams_tds", "passing_20", "rushing_20",
]
PLAYER_STAT_COLS = [
    "completions", "attempts", "passing_yards", "passing_tds", "passing_interceptions", "sacks_suffered", "passing_epa",
    "passing_cpoe", "carries", "rushing_yards", "rushing_tds", "rushing_epa", "receptions", "targets",
    "receiving_yards", "receiving_tds", "receiving_epa", "target_share", "air_yards_share", "wopr",
    "fantasy_points_ppr", "def_tackles_solo", "def_sacks", "def_interceptions", "fg_made", "fg_att",
]


def _kickoff_utc(gameday: str, gametime) -> dt.datetime | None:
    if not isinstance(gameday, str):
        return None
    t = gametime if isinstance(gametime, str) and ":" in gametime else None
    if t is None:
        return None
    hh, mm = (int(x) for x in t.split(":")[:2])
    d = dt.date.fromisoformat(gameday)
    return dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET).astimezone(dt.timezone.utc)


def _novig(home_ml: float, away_ml: float) -> float | None:
    def imp(ml: float) -> float:
        return 100 / (ml + 100) if ml > 0 else -ml / (-ml + 100)

    if any(pd.isna(x) or x == 0 for x in (home_ml, away_ml)):
        return None
    h, a = imp(home_ml), imp(away_ml)
    return h / (h + a)


def ingest_schedule(df: pd.DataFrame | None = None) -> dict:
    p = NflverseProvider()
    df = df if df is not None else p.schedule()
    now = dt.datetime.now(dt.timezone.utc)
    games, markets, weather, lineups = [], [], [], []
    for r in df.itertuples(index=False):
        gid = f"NFL-{r.game_id}"
        final = not pd.isna(r.home_score) and not pd.isna(r.away_score)
        st = NFL_STADIUMS.get(r.stadium_id) if isinstance(r.stadium_id, str) else None
        stype = "REG" if r.game_type == "REG" else "POST"
        games.append({
            "id": gid, "league_id": "NFL", "season": int(r.season), "season_type": stype, "week": int(r.week),
            "start_time_utc": _kickoff_utc(r.gameday, r.gametime),
            "game_date": dt.date.fromisoformat(r.gameday) if isinstance(r.gameday, str) else None,
            "home_team_id": nfl_team_id(r.home_team), "away_team_id": nfl_team_id(r.away_team),
            "neutral_site": r.location == "Neutral", "venue_name": r.stadium,
            "venue_latitude": st[0] if st else None, "venue_longitude": st[1] if st else None,
            "roof": r.roof if isinstance(r.roof, str) else None,
            "surface": r.surface.strip() if isinstance(r.surface, str) and r.surface.strip() else None,
            "status": "final" if final else "scheduled",
            "home_score": int(r.home_score) if final else None, "away_score": int(r.away_score) if final else None,
            "overtime": bool(r.overtime) if final and not pd.isna(r.overtime) else None,
            "extra": {"game_type": r.game_type, "home_rest": r.home_rest, "away_rest": r.away_rest,
                      "div_game": r.div_game, "home_qb_id": r.home_qb_id, "away_qb_id": r.away_qb_id,
                      "home_qb_name": r.home_qb_name, "away_qb_name": r.away_qb_name,
                      "home_coach": r.home_coach, "away_coach": r.away_coach, "stadium_id": r.stadium_id,
                      "venue_tz": st[2] if st else None, "venue_elevation_m": st[3] if st else None,
                      "espn_id": r.espn, "pfr_id": r.pfr},
            "source": SRC, "source_updated_at": None, "retrieved_at": now,
        })
        if not pd.isna(r.spread_line) or not pd.isna(r.home_moneyline):
            markets.append({
                "game_id": gid, "snapshot": "closing", "bookmaker": "consensus",
                "home_spread": -float(r.spread_line) if not pd.isna(r.spread_line) else None,
                "total": r.total_line, "home_moneyline": r.home_moneyline, "away_moneyline": r.away_moneyline,
                "home_implied_prob_novig": _novig(r.home_moneyline, r.away_moneyline),
                "source": SRC, "retrieved_at": now})
        if final and not (pd.isna(r.temp) and pd.isna(r.wind)):
            weather.append({
                "game_id": gid, "kind": "observed", "valid_time_utc": _kickoff_utc(r.gameday, r.gametime),
                "temperature_c": (r.temp - 32) * 5 / 9 if not pd.isna(r.temp) else None,
                "wind_speed_kph": r.wind * 1.609344 if not pd.isna(r.wind) else None,
                "source": SRC, "retrieved_at": now})
        for side in ("home", "away"):
            qb = getattr(r, f"{side}_qb_id")
            if isinstance(qb, str):
                lineups.append({"game_id": gid, "team_id": nfl_team_id(getattr(r, f"{side}_team")),
                                "player_id": f"NFL-P-{qb}", "player_name": getattr(r, f"{side}_qb_name"),
                                "position": "QB", "is_starter": True, "is_confirmed": final,
                                "source": SRC, "retrieved_at": now})
    with session_scope() as s:
        upsert(s, Game, games, ["id"])
        upsert(s, HistoricalMarketData, markets, ["game_id", "snapshot", "bookmaker", "source"])
        upsert(s, WeatherData, weather, ["game_id", "kind", "source", "valid_time_utc"])
        upsert(s, Lineup, lineups, ["game_id", "team_id", "player_id", "source"])
    seasons = sorted(df["season"].unique())
    mark_success(p.id, {"schedule_seasons": [int(seasons[0]), int(seasons[-1])]})
    return {"games": len(games), "market_rows": len(markets), "weather_rows": len(weather), "qb_lineups": len(lineups)}


def ingest_team_stats(seasons: list[int]) -> dict:
    p = NflverseProvider()
    now = dt.datetime.now(dt.timezone.utc)
    total = 0
    with session_scope() as s:
        known = {g for (g,) in s.query(Game.id).filter(Game.league_id == "NFL")}
    for season in seasons:
        df = p.team_week_stats(season)
        rows = []
        for r in df.to_dict("records"):
            gid = f"NFL-{r['game_id']}"
            if gid not in known or not isinstance(r.get("team"), str):
                continue
            stats = {c: r.get(c) for c in TEAM_STAT_COLS if c in r}
            stats["season_type"] = r.get("season_type")
            rows.append({"game_id": gid, "team_id": nfl_team_id(r["team"]), "stats": stats, "source": SRC,
                         "retrieved_at": now})
        with session_scope() as s:
            total += upsert(s, TeamStatistics, rows, ["game_id", "team_id", "source"])
        log.info("NFL team stats %s: %d rows", season, len(rows))
    return {"team_stat_rows": total}


def ingest_player_stats(seasons: list[int]) -> dict:
    p = NflverseProvider()
    now = dt.datetime.now(dt.timezone.utc)
    total = 0
    with session_scope() as s:
        gmap = {(g.season, g.week, g.home_team_id): g.id for g in s.query(Game).filter(Game.league_id == "NFL")}
        gmap.update({(g.season, g.week, g.away_team_id): g.id for g in s.query(Game).filter(Game.league_id == "NFL")})
    for season in seasons:
        df = p.player_week_stats(season)
        rows = []
        for r in df.to_dict("records"):
            team = nfl_team_id(r["team"]) if isinstance(r.get("team"), str) else None
            gid = r.get("game_id")
            gid = f"NFL-{gid}" if isinstance(gid, str) else gmap.get((season, int(r["week"]), team))
            stats = {c: r.get(c) for c in PLAYER_STAT_COLS if c in r}
            stats.update(name=r.get("player_display_name") or r.get("player_name"), position=r.get("position"),
                         opponent=r.get("opponent_team"))
            rows.append({"game_id": gid, "player_id": f"NFL-P-{r['player_id']}", "team_id": team, "season": season,
                         "week": int(r["week"]), "stats": stats, "source": SRC, "retrieved_at": now})
        with session_scope() as s:
            total += upsert(s, PlayerStatistics, rows, ["game_id", "player_id", "source"])
    return {"player_stat_rows": total}


def ingest_injuries(seasons: list[int]) -> dict:
    p = NflverseProvider()
    now = dt.datetime.now(dt.timezone.utc)
    total = 0
    for season in seasons:
        try:
            df = p.injuries(season)
        except Exception as e:  # season file may not exist yet
            log.warning("NFL injuries %s unavailable: %s", season, e)
            continue
        mod_col = "date_modified" if "date_modified" in df.columns else None
        rows = {}
        for r in df.to_dict("records"):
            if not isinstance(r.get("gsis_id"), str):
                continue
            key = (int(r["week"]), r["gsis_id"])
            src_ts = pd.to_datetime(r[mod_col], utc=True).to_pydatetime() if mod_col and isinstance(r.get(mod_col), str) else None
            rows[key] = {"league_id": "NFL", "player_id": f"NFL-P-{r['gsis_id']}", "player_name": r.get("full_name"),
                         "position": r.get("position"), "team_id": nfl_team_id(r["team"]), "season": season,
                         "week": int(r["week"]), "report_status": r.get("report_status") if isinstance(r.get("report_status"), str) else None,
                         "practice_status": r.get("practice_status") if isinstance(r.get("practice_status"), str) else None,
                         "injury": r.get("report_primary_injury") if isinstance(r.get("report_primary_injury"), str) else r.get("practice_primary_injury"),
                         "is_confirmed": True, "source": SRC, "source_updated_at": src_ts, "retrieved_at": now}
        with session_scope() as s:
            total += upsert(s, Injury, list(rows.values()), ["league_id", "season", "week", "player_id", "source"])
    return {"injury_rows": total}


def ingest_all(first_season: int = 1999, player_first_season: int = 2018, injury_first_season: int = 2015) -> dict:
    seed_reference()
    sched = NflverseProvider().schedule()
    out = ingest_schedule(sched)
    last = int(sched["season"].max())
    out.update(ingest_team_stats(list(range(max(first_season, 1999), last + 1))))
    out.update(ingest_player_stats(list(range(player_first_season, last + 1))))
    out.update(ingest_injuries(list(range(injury_first_season, last + 1))))
    from .nfl_pbp import ingest_pbp

    out.update(ingest_pbp(list(range(max(first_season, 1999), last + 1))))
    return out


def refresh_current(season: int | None = None) -> dict:
    """Light refresh used by automation: schedule/results, current season stats and injuries."""
    sched = NflverseProvider().schedule(cache_ttl_s=0)
    season = season or int(sched["season"].max())
    out = ingest_schedule(sched)
    out.update(ingest_team_stats([season]))
    out.update(ingest_injuries([season]))
    from .nfl_pbp import ingest_pbp

    out.update(ingest_pbp([season]))
    return out


__all__ = ["ingest_all", "refresh_current", "ingest_schedule", "np"]
