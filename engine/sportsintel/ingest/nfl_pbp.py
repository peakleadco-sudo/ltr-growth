"""NFL play-by-play aggregation (nflverse) -> compact team-game statistics.

Raw play-by-play is not stored (≈50k plays/season); only per team-game
aggregates are kept in `team_statistics` with source 'nflverse_pbp':

  offense: plays, success rate, EPA/play, early-down EPA/play, dropback EPA,
           rush EPA, red-zone touchdown rate (drives reaching the 20),
           pressure rate allowed ((sacks + QB hits) / dropbacks; NaN in seasons
           where QB hits were not charted), pass rate over expected (PROE)
  QB:      primary passer id/name, his dropbacks and total QB EPA in the game
           (used for the point-in-time quarterback rating feature)
"""

from __future__ import annotations

import datetime as dt
import io
import logging

import numpy as np
import pandas as pd

from ..config import get_settings
from ..db.repo import upsert
from ..db.schema import Game, TeamStatistics
from ..db.session import session_scope
from ..providers.nflverse import NflverseProvider
from .common import nfl_team_id

log = logging.getLogger(__name__)
SRC = "nflverse_pbp"
COLS = ["game_id", "posteam", "defteam", "play_type", "epa", "success", "down", "qb_dropback", "sack", "qb_hit",
        "pass", "rush", "passer_player_id", "passer_player_name", "rusher_player_id", "qb_epa", "pass_oe",
        "drive_inside20", "fixed_drive", "fixed_drive_result", "qb_scramble"]


def load_season(season: int) -> pd.DataFrame:
    p = NflverseProvider()
    url = f"{get_settings().nflverse_base}/pbp/play_by_play_{season}.csv.gz"
    r = p.get(url, cache_ttl_s=6 * 3600 if season >= dt.date.today().year - 1 else 30 * 86400, timeout_s=300)
    return pd.read_csv(io.BytesIO(r.content), compression="gzip", usecols=lambda c: c in COLS, low_memory=False)


def aggregate(pbp: pd.DataFrame) -> pd.DataFrame:
    d = pbp[pbp.posteam.notna() & pbp.play_type.isin(["pass", "run"]) & pbp.epa.notna()].copy()
    if d.empty:
        return pd.DataFrame()
    hits_charted = bool(pbp["qb_hit"].fillna(0).sum() > 0)
    d["early"] = d["down"].isin([1, 2])
    g = d.groupby(["game_id", "posteam"])
    out = pd.DataFrame({
        "plays": g.size(),
        "success_rate": g["success"].mean(),
        "epa_play": g["epa"].mean(),
        "early_down_epa": d[d.early].groupby(["game_id", "posteam"])["epa"].mean(),
        "dropback_epa": d[d.qb_dropback == 1].groupby(["game_id", "posteam"])["epa"].mean(),
        "rush_epa": d[(d.rush == 1) & (d.qb_dropback != 1)].groupby(["game_id", "posteam"])["epa"].mean(),
        "dropbacks": d.groupby(["game_id", "posteam"])["qb_dropback"].sum(),
        "proe": d[d.early].groupby(["game_id", "posteam"])["pass_oe"].mean() / 100.0,
    })
    pr = d[d.qb_dropback == 1].groupby(["game_id", "posteam"])[["sack", "qb_hit"]].sum()
    out["pressure_rate"] = ((pr["sack"] + pr["qb_hit"]) / out["dropbacks"]) if hits_charted else np.nan
    # red zone: share of drives that reached the opponent 20 and ended in a touchdown
    drv = pbp[pbp.posteam.notna() & pbp.fixed_drive.notna()].groupby(["game_id", "posteam", "fixed_drive"]).agg(
        inside20=("drive_inside20", "max"), result=("fixed_drive_result", "last"))
    rz = drv[drv.inside20 == 1]
    out["rz_trips"] = rz.groupby(["game_id", "posteam"]).size()
    out["rz_td_rate"] = rz.assign(td=(rz.result == "Touchdown").astype(float)).groupby(["game_id", "posteam"])["td"].mean()
    out["rz_trips"] = out["rz_trips"].fillna(0)
    # primary quarterback = passer with the most dropbacks; QB EPA includes his scrambles/sacks
    qd = d[d.qb_dropback == 1]
    if not qd.empty:
        prim = (qd.groupby(["game_id", "posteam", "passer_player_id"]).size().rename("n").reset_index()
                .sort_values("n").groupby(["game_id", "posteam"]).tail(1).set_index(["game_id", "posteam"]))
        names = qd.dropna(subset=["passer_player_id"]).groupby("passer_player_id")["passer_player_name"].last()
        qb_plays = d.merge(prim["passer_player_id"].rename("qb").reset_index(), on=["game_id", "posteam"])
        mine = qb_plays[(qb_plays.passer_player_id == qb_plays.qb) | (qb_plays.rusher_player_id == qb_plays.qb)]
        qagg = mine.groupby(["game_id", "posteam"]).agg(qb_plays=("qb_epa", "size"), qb_epa_total=("qb_epa", "sum"))
        out = out.join(prim["passer_player_id"].rename("qb_id")).join(qagg)
        out["qb_name"] = out["qb_id"].map(names)
    return out.reset_index()


def ingest_pbp(seasons: list[int]) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    with session_scope() as s:
        known = {g for (g,) in s.query(Game.id).filter(Game.league_id == "NFL")}
    total = 0
    for season in seasons:
        try:
            agg = aggregate(load_season(season))
        except Exception as e:  # season file may not exist yet
            log.warning("pbp %s unavailable: %s", season, e)
            continue
        rows = []
        for r in agg.to_dict("records"):
            gid = f"NFL-{r.pop('game_id')}"
            team = r.pop("posteam")
            if gid not in known or not isinstance(team, str):
                continue
            rows.append({"game_id": gid, "team_id": nfl_team_id(team), "stats": r, "source": SRC, "retrieved_at": now})
        with session_scope() as s:
            total += upsert(s, TeamStatistics, rows, ["game_id", "team_id", "source"])
        log.info("pbp %s: %d team-games", season, len(rows))
    return {"pbp_team_games": total}
