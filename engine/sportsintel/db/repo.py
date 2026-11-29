"""Bulk upsert + DataFrame loaders (dialect-aware: PostgreSQL and SQLite)."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .schema import Base, Game, Team, TeamStatistics
from .session import get_engine


def _clean(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, (np.floating,)):
        return None if np.isnan(v) else float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, pd.Timestamp):
        return None if pd.isna(v) else v.to_pydatetime()
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def upsert(session: Session, model: type[Base], rows: Iterable[dict], conflict_cols: Sequence[str],
           update_cols: Sequence[str] | None = None, chunk: int = 1000) -> int:
    rows = [{k: _clean(v) for k, v in r.items()} for r in rows]
    if not rows:
        return 0
    table = model.__table__
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    cols = list(rows[0].keys())
    upd = [c for c in (update_cols or cols) if c not in conflict_cols and c != "id"]
    n = 0
    for i in range(0, len(rows), chunk):
        part = rows[i : i + chunk]
        stmt = insert(table).values(part)
        if upd:
            stmt = stmt.on_conflict_do_update(index_elements=list(conflict_cols),
                                              set_={c: getattr(stmt.excluded, c) for c in upd})
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=list(conflict_cols))
        session.execute(stmt)
        n += len(part)
    return n


def read_df(sql_or_stmt, params: dict | None = None) -> pd.DataFrame:
    with get_engine().connect() as conn:
        return pd.read_sql(sql_or_stmt, conn, params=params)


def load_games(league: str) -> pd.DataFrame:
    stmt = select(Game).where(Game.league_id == league)
    df = read_df(stmt)
    if not df.empty:
        df["game_date"] = pd.to_datetime(df["game_date"])
        df["start_time_utc"] = pd.to_datetime(df["start_time_utc"], utc=True)
    return df


def load_team_stats(league: str, source: str | None = None) -> pd.DataFrame:
    stmt = (select(TeamStatistics.game_id, TeamStatistics.team_id, TeamStatistics.stats, TeamStatistics.source)
            .join(Game, Game.id == TeamStatistics.game_id).where(Game.league_id == league))
    if source:
        stmt = stmt.where(TeamStatistics.source == source)
    df = read_df(stmt)
    if df.empty:
        return df
    stats = pd.json_normalize(df["stats"].map(lambda x: x if isinstance(x, dict) else __import__("json").loads(x)))
    return pd.concat([df[["game_id", "team_id", "source"]].reset_index(drop=True), stats], axis=1)


def load_teams(league: str) -> pd.DataFrame:
    return read_df(select(Team).where(Team.league_id == league))
