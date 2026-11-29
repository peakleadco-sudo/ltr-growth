"""validate_data(): integrity checks on stored records.

Games that fail a *critical* check are flagged in ``games.extra.validation``
and excluded from model training and evaluation. Nothing is "repaired" by
guessing; flagged rows stay visible for inspection.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd
from sqlalchemy import select

from .db.repo import load_games, load_team_stats, read_df
from .db.schema import Game, PlayerStatistics
from .db.session import session_scope

SCORE_RANGES = {"NFL": (0, 80), "NBA": (50, 200)}


def _check_games(league: str, games: pd.DataFrame) -> tuple[list[dict], set[str]]:
    issues: list[dict] = []
    critical: set[str] = set()
    lo, hi = SCORE_RANGES[league]

    def flag(ids, check, severity, msg):
        ids = list(ids)
        if ids:
            issues.append({"check": check, "severity": severity, "count": len(ids), "message": msg, "examples": ids[:10]})
            if severity == "critical":
                critical.update(ids)

    flag(games.loc[games.home_team_id == games.away_team_id, "id"], "self_matchup", "critical", "home team == away team")
    dup = games[games.duplicated(["game_date", "home_team_id", "away_team_id"], keep=False) & games.game_date.notna()]
    flag(dup["id"], "duplicate_game", "critical", "same teams on same date appear more than once")
    fin = games[games.status == "final"]
    flag(fin.loc[fin.home_score.isna() | fin.away_score.isna(), "id"], "final_missing_score", "critical",
         "final game without score")
    bad = fin[(fin.home_score < lo) | (fin.home_score > hi) | (fin.away_score < lo) | (fin.away_score > hi)]
    flag(bad["id"], "score_out_of_range", "critical", f"score outside plausible range {lo}-{hi}")
    if league == "NBA":
        flag(fin.loc[fin.home_score == fin.away_score, "id"], "nba_tie", "critical", "NBA games cannot end tied")
    now = pd.Timestamp.now(tz="UTC")
    if "start_time_utc" in games:
        future_final = fin[fin.start_time_utc.notna() & (fin.start_time_utc > now + pd.Timedelta(hours=1))]
        flag(future_final["id"], "final_in_future", "critical", "game marked final but kickoff is in the future")
    flag(games.loc[games.game_date.isna(), "id"], "missing_date", "critical", "game has no date")
    # team plays twice on same day
    long = pd.concat([games[["id", "game_date", "home_team_id"]].rename(columns={"home_team_id": "team"}),
                      games[["id", "game_date", "away_team_id"]].rename(columns={"away_team_id": "team"})])
    dd = long[long.duplicated(["game_date", "team"], keep=False) & long.game_date.notna()]
    flag(dd["id"].unique(), "team_double_booked", "critical", "a team has two games on the same date")
    return issues, critical


def _check_team_stats(league: str, games: pd.DataFrame) -> tuple[list[dict], set[str]]:
    ts = load_team_stats(league)
    issues: list[dict] = []
    critical: set[str] = set()
    fin = games[games.status == "final"]
    have = ts.groupby("game_id").team_id.nunique() if not ts.empty else pd.Series(dtype=int)
    missing = fin[~fin.id.isin(have[have == 2].index)]
    if len(missing):
        issues.append({"check": "missing_team_stats", "severity": "warning", "count": int(len(missing)),
                       "message": "final game without box-score stats for both teams (excluded from stat features)",
                       "examples": missing.id.tolist()[:10]})
    if league == "NBA" and not ts.empty:
        m = ts.merge(fin[["id", "home_team_id", "home_score", "away_score"]], left_on="game_id", right_on="id")
        m["expected"] = m.home_score.where(m.team_id == m.home_team_id, m.away_score)
        bad = m[(m["pts"] - m["expected"]).abs() > 0]
        if len(bad):
            critical.update(bad.game_id)
            issues.append({"check": "team_pts_vs_score", "severity": "critical", "count": int(bad.game_id.nunique()),
                           "message": "team box-score points disagree with game score", "examples": bad.game_id.tolist()[:10]})
        # independent cross-check: sum of player points == team points
        ps = read_df(
            "select ps.game_id, ps.team_id, sum(cast(ps.stats->>'pts' as float)) as pts "
            "from player_statistics ps join games g on g.id = ps.game_id where g.league_id = 'NBA' "
            "group by ps.game_id, ps.team_id"
        ) if _is_pg() else None
        if ps is not None and not ps.empty:
            x = ps.merge(ts[["game_id", "team_id", "pts"]], on=["game_id", "team_id"], suffixes=("_players", "_team"))
            bad2 = x[(x.pts_players - x.pts_team).abs() > 0.5]
            if len(bad2):
                issues.append({"check": "player_sum_vs_team_pts", "severity": "warning",
                               "count": int(bad2.game_id.nunique()),
                               "message": "sum of player points differs from team points", "examples": bad2.game_id.tolist()[:10]})
            issues.append({"check": "player_sum_vs_team_pts_checked", "severity": "info", "count": int(len(x)),
                           "message": "team-games cross-checked against player box scores", "examples": []})
    return issues, critical


def _is_pg() -> bool:
    from .db.session import get_engine

    return get_engine().dialect.name == "postgresql"


def validate_data(league: str, write_flags: bool = True) -> dict:
    games = load_games(league)
    if games.empty:
        return {"league": league, "games": 0, "issues": [], "critical_games": 0, "ok": False,
                "message": "no games stored"}
    i1, c1 = _check_games(league, games)
    i2, c2 = _check_team_stats(league, games)
    critical = c1 | c2
    if write_flags:
        stamp = dt.datetime.now(dt.timezone.utc).isoformat()
        with session_scope() as s:
            rows = s.execute(select(Game).where(Game.league_id == league)).scalars()
            for g in rows:
                extra = dict(g.extra or {})
                prev = extra.get("validation")
                new = {"excluded": g.id in critical, "checked_at": stamp}
                if prev is None or prev.get("excluded") != new["excluded"]:
                    extra["validation"] = new
                    g.extra = extra
    return {"league": league, "games": int(len(games)), "final_games": int((games.status == "final").sum()),
            "issues": i1 + i2, "critical_games": len(critical), "ok": True,
            "checked_at": dt.datetime.now(dt.timezone.utc).isoformat()}


def excluded_game_ids(games: pd.DataFrame) -> set[str]:
    def ex(e):
        if isinstance(e, str):
            import json

            e = json.loads(e)
        return bool(e and (e.get("validation") or {}).get("excluded"))

    return set(games.loc[games["extra"].map(ex), "id"])


__all__ = ["validate_data", "excluded_game_ids", "PlayerStatistics"]
