"""NBA historical ingestion (public NBA.com exports) into the canonical schema."""

from __future__ import annotations

import datetime as dt
import logging

import numpy as np
import pandas as pd

from ..db.repo import upsert
from ..db.schema import Game, Lineup, PlayerStatistics, TeamStatistics
from ..db.session import session_scope
from ..providers.base import mark_success
from ..providers.nba_public import NbaPublicProvider
from ..reference.venues import NBA_BUBBLE, NBA_TEAMS
from .common import nba_team_id, seed_reference

log = logging.getLogger(__name__)
SRC = "nba_public"
TEAM_COLS = ["MIN", "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA", "OREB", "DREB", "REB", "AST", "TOV", "STL",
             "BLK", "BLKA", "PF", "PFD", "PTS", "PLUS_MINUS"]
BOX_MAP = {"fieldGoalsMade": "fgm", "fieldGoalsAttempted": "fga", "threePointersMade": "fg3m",
           "threePointersAttempted": "fg3a", "freeThrowsMade": "ftm", "freeThrowsAttempted": "fta",
           "reboundsOffensive": "oreb", "reboundsDefensive": "dreb", "reboundsTotal": "reb", "assists": "ast",
           "steals": "stl", "blocks": "blk", "turnovers": "tov", "foulsPersonal": "pf", "points": "pts",
           "plusMinusPoints": "pm"}


def season_start_year(season_year: str) -> int:
    return int(str(season_year)[:4])


def _minutes(v) -> float:
    if not isinstance(v, str) or not v:
        return 0.0
    if ":" in v:
        m, s = v.split(":")[:2]
        try:
            return float(m) + float(s) / 60
        except ValueError:
            return 0.0
    try:
        return float(v)
    except ValueError:
        return 0.0


def norm_game_id(g) -> str:
    return str(g).split(".")[0].zfill(10)


def build_games(totals: pd.DataFrame) -> tuple[list[dict], list[dict], list[str]]:
    now = dt.datetime.now(dt.timezone.utc)
    t = totals.copy()
    t["GAME_ID"] = t["GAME_ID"].map(norm_game_id)
    t["is_away"] = t["MATCHUP"].str.contains("@")
    t = t.drop_duplicates(["GAME_ID", "TEAM_ID"])
    games, stats, problems = [], [], []
    bubble_start = pd.Timestamp(NBA_BUBBLE["start"])
    bubble_end = pd.Timestamp(NBA_BUBBLE["end"])
    for gid, grp in t.groupby("GAME_ID", sort=False):
        if len(grp) != 2 or grp["is_away"].sum() != 1:
            problems.append(gid)
            continue
        home = grp[~grp["is_away"]].iloc[0]
        away = grp[grp["is_away"]].iloc[0]
        date = pd.Timestamp(str(home["GAME_DATE"])[:10])
        bubble = bubble_start <= date <= bubble_end
        cgid = f"NBA-{gid}"
        hcode = home["TEAM_ABBREVIATION"]
        lat, lon = (NBA_BUBBLE["lat"], NBA_BUBBLE["lon"]) if bubble else (None, None)
        games.append({
            "id": cgid, "league_id": "NBA", "season": season_start_year(home["SEASON_YEAR"]),
            "season_type": home["SEASON_TYPE"], "week": None, "start_time_utc": None,
            "game_date": date.date(), "home_team_id": nba_team_id(hcode),
            "away_team_id": nba_team_id(away["TEAM_ABBREVIATION"]), "neutral_site": bool(bubble),
            "venue_name": "Walt Disney World bubble" if bubble else None,
            "venue_latitude": lat, "venue_longitude": lon, "roof": "indoor", "surface": "hardwood",
            "status": "final", "home_score": int(home["PTS"]), "away_score": int(away["PTS"]),
            "overtime": bool(float(home["MIN"]) > 48.5), "extra": {"nba_game_id": gid},
            "source": SRC, "retrieved_at": now})
        for row in (home, away):
            stats.append({"game_id": cgid, "team_id": nba_team_id(row["TEAM_ABBREVIATION"]),
                          "stats": {c.lower(): row[c] for c in TEAM_COLS}, "source": SRC, "retrieved_at": now})
    return games, stats, problems


def ingest_box_scores(box: pd.DataFrame, known_games: set[str], min_season: int = 2010) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    b = box.copy()
    b["gid"] = "NBA-" + b["gameId"].map(norm_game_id)
    b = b[b["gid"].isin(known_games)]
    b["season"] = b["season_year"].map(season_start_year)
    b = b[b["season"] >= min_season]
    b["mins"] = b["minutes"].map(_minutes)
    b = b.drop_duplicates(["gid", "personId"])
    rows, lineups = [], []
    cols = list(BOX_MAP)
    for r in b.itertuples(index=False):
        d = r._asdict()
        stats = {BOX_MAP[c]: d[c] for c in cols}
        dnp = isinstance(d["comment"], str) and d["comment"].strip() != "" and d["mins"] == 0
        stats.update(name=d["personName"], pos=d["position"] if isinstance(d["position"], str) else None,
                     dnp=bool(dnp), note=d["comment"] if isinstance(d["comment"], str) else None)
        team = nba_team_id(d["teamTricode"])
        pid = f"NBA-P-{d['personId']}"
        rows.append({"game_id": d["gid"], "player_id": pid, "team_id": team, "season": d["season"],
                     "game_date": pd.Timestamp(str(d["game_date"])[:10]).date(), "minutes": d["mins"],
                     "stats": stats, "source": SRC, "retrieved_at": now})
        if isinstance(d["position"], str) and d["position"]:  # NBA.com marks starters with a position
            lineups.append({"game_id": d["gid"], "team_id": team, "player_id": pid, "player_name": d["personName"],
                            "position": d["position"], "is_starter": True, "is_confirmed": True,
                            "source": SRC, "retrieved_at": now})
    n = 0
    for i in range(0, len(rows), 20000):
        with session_scope() as s:
            n += upsert(s, PlayerStatistics, rows[i : i + 20000], ["game_id", "player_id", "source"])
    with session_scope() as s:
        upsert(s, Lineup, lineups, ["game_id", "team_id", "player_id", "source"])
    return {"player_stat_rows": n, "starter_rows": len(lineups)}


def ingest_all(include_box_scores: bool = True, box_min_season: int = 2010) -> dict:
    seed_reference()
    p = NbaPublicProvider()
    totals = p.team_totals()
    unknown = set(totals["TEAM_ABBREVIATION"]) - set(NBA_TEAMS) - {"NJN", "NOH"}
    if unknown:
        raise ValueError(f"Unmapped NBA team codes: {unknown}")
    games, stats, problems = build_games(totals)
    with session_scope() as s:
        upsert(s, Game, games, ["id"])
        upsert(s, TeamStatistics, stats, ["game_id", "team_id", "source"])
    out = {"games": len(games), "team_stat_rows": len(stats), "unpaired_game_ids": len(problems)}
    if include_box_scores:
        out.update(ingest_box_scores(p.box_scores(), {g["id"] for g in games}, box_min_season))
    mark_success(p.id, {"games": len(games)})
    return out


__all__ = ["ingest_all", "np"]
