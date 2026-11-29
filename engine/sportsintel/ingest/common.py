"""Reference seeding: sports, leagues, teams, provider registry rows, ID cross-references."""

from __future__ import annotations

from ..db.repo import upsert
from ..db.schema import DataSource, EntityXref, League, Sport, Team
from ..db.session import init_db, session_scope
from ..reference.venues import (
    NBA_FRANCHISE_ALIASES,
    NBA_TEAMS,
    NFL_FRANCHISE_ALIASES,
    NFL_STADIUMS,
    NFL_TEAMS,
)

SPORTS = [
    ("NFL", "American Football (NFL)"), ("NBA", "Basketball (NBA)"), ("WNBA", "Basketball (WNBA)"),
    ("MLB", "Baseball (MLB)"), ("NHL", "Ice Hockey (NHL)"), ("NCAAF", "NCAA Football"),
    ("NCAAB", "NCAA Basketball"), ("MMA", "UFC / MMA"), ("EPL", "Premier League"),
    ("UCL", "UEFA Champions League"), ("MLS", "Major League Soccer"), ("INTL_SOCCER", "International Soccer"),
    ("ATP", "ATP Tennis"), ("WTA", "WTA Tennis"),
]


def nfl_team_id(code: str) -> str:
    return f"NFL-{NFL_FRANCHISE_ALIASES.get(code, code)}"


def nba_team_id(code: str) -> str:
    return f"NBA-{NBA_FRANCHISE_ALIASES.get(code, code)}"


def seed_reference() -> None:
    init_db()
    from ..providers import PROVIDERS

    with session_scope() as s:
        upsert(s, Sport, [{"id": sid, "name": name} for sid, name in SPORTS], ["id"], update_cols=["name"])
        upsert(s, League, [{"id": sid, "sport_id": sid, "name": name, "level": "college" if sid.startswith("NCAA") else "pro"}
                           for sid, name in SPORTS], ["id"])
        teams = []
        for code, (name, stadium) in NFL_TEAMS.items():
            lat, lon, tz, elev = NFL_STADIUMS[stadium]
            teams.append({"id": nfl_team_id(code), "league_id": "NFL", "abbreviation": code, "name": name,
                          "venue_name": stadium, "latitude": lat, "longitude": lon, "timezone": tz, "altitude_m": elev})
        for code, (name, lat, lon, tz, elev) in NBA_TEAMS.items():
            teams.append({"id": nba_team_id(code), "league_id": "NBA", "abbreviation": code, "name": name,
                          "venue_name": None, "latitude": lat, "longitude": lon, "timezone": tz, "altitude_m": elev})
        upsert(s, Team, teams, ["id"])
        xref = []
        for code in list(NFL_TEAMS) + list(NFL_FRANCHISE_ALIASES):
            xref.append({"entity_type": "team", "provider": "nflverse", "provider_id": code, "canonical_id": nfl_team_id(code)})
        for code in list(NBA_TEAMS) + list(NBA_FRANCHISE_ALIASES):
            xref.append({"entity_type": "team", "provider": "nba_public", "provider_id": code, "canonical_id": nba_team_id(code)})
        upsert(s, EntityXref, xref, ["entity_type", "provider", "provider_id"])
        upsert(s, DataSource, [{"id": p.id, "name": p.name, "purpose": p.purpose, "base_url": p.base_url,
                                "requires_key": p.requires_key, "configured": p.configured()}
                               for p in PROVIDERS.values()], ["id"],
               update_cols=["name", "purpose", "base_url", "requires_key", "configured"])
