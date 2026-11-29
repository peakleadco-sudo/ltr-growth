"""FastAPI service. All endpoints except /health require the X-API-Key header.

The web dashboard calls this API from its server only; keys never reach the browser.
"""

from __future__ import annotations

import datetime as dt
import hmac
import logging
import threading
from typing import Any

import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import __version__, registry
from ..agents.core import _jsonable
from ..config import get_settings
from ..db.repo import read_df
from ..db.schema import DataSource, Game, JobRun, Prediction, PredictionResult, Sport, Team
from ..db.session import init_db, session_scope

log = logging.getLogger(__name__)
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="Sports Intelligence Engine", version=__version__, lifespan=lifespan,
              description="Quantitative sports research API: forecasts, backtests, calibration, simulation.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().allowed_origins.split(",") if o.strip()],
                   allow_methods=["GET", "POST"], allow_headers=["X-API-Key", "Content-Type"])


def require_key(x_api_key: str = Header(default="")) -> None:
    key = get_settings().engine_api_key
    if not key:
        raise HTTPException(503, "ENGINE_API_KEY is not configured on the server")
    if not hmac.compare_digest(x_api_key.encode(), key.encode()):
        raise HTTPException(401, "invalid API key")


auth = [Depends(require_key)]


def _df(df: pd.DataFrame) -> list[dict]:
    return _jsonable(df.to_dict("records"))


@app.get("/health")
def health() -> dict:
    ok = True
    try:
        read_df("select 1 as x")
    except Exception:
        ok = False
    return {"status": "ok" if ok else "degraded", "database": ok, "version": __version__,
            "time": dt.datetime.now(dt.timezone.utc).isoformat()}


# ---------------------------------------------------------------- reference
@app.get("/sports", dependencies=auth)
def sports() -> list[dict]:
    from ..providers import PROVIDERS

    df = read_df(select(Sport))
    sdio = PROVIDERS["sportsdataio"].configured("NBA")
    rows = []
    for r in df.to_dict("records"):
        live = {"NFL": True, "NBA": sdio}.get(r["id"], False)
        r["live_forecasting"] = bool(r["active"] and live)
        if r["id"] not in ("NFL", "NBA"):
            r["activation_reason"] = r.get("activation_reason") or "Not yet built: requires a verified data integration and validated models."
        elif r["id"] == "NBA" and not sdio:
            r["live_reason"] = "Historical models validated; live forecasts need SPORTSDATAIO_API_KEY (current-season data)."
        rows.append(r)
    return _jsonable(rows)


@app.get("/teams", dependencies=auth)
def teams(sport: str = "NFL") -> list[dict]:
    return _df(read_df(select(Team).where(Team.league_id == sport.upper()).order_by(Team.name)))


@app.get("/games/upcoming", dependencies=auth)
def upcoming(sport: str = "NFL", days: int = Query(7, ge=1, le=30)) -> list[dict]:
    from ..pipeline import upcoming_games

    g = upcoming_games(sport.upper(), 24 * days)
    if g.empty:
        return []
    latest = read_df("select distinct on (game_id) game_id, id as prediction_id, status, prob_home_win, proj_home_score, "
                     "proj_away_score, research_confidence, confidence_label, created_at, stage from predictions "
                     "where kind='live' order by game_id, created_at desc") if _pg() else _latest_sqlite()
    m = g.merge(latest, left_on="id", right_on="game_id", how="left")
    return _df(m)


def _pg() -> bool:
    from ..db.session import get_engine

    return get_engine().dialect.name == "postgresql"


def _latest_sqlite() -> pd.DataFrame:
    d = read_df("select game_id, id as prediction_id, status, prob_home_win, proj_home_score, proj_away_score, "
                "research_confidence, confidence_label, created_at, stage from predictions where kind='live'")
    return d.sort_values("created_at").groupby("game_id").tail(1) if not d.empty else d


@app.get("/games/{game_id}", dependencies=auth)
def game(game_id: str) -> dict:
    with session_scope() as s:
        g = s.get(Game, game_id)
        if not g:
            raise HTTPException(404, "game not found")
        out = {c.name: getattr(g, c.name) for c in Game.__table__.columns}
    preds = read_df(select(Prediction.id, Prediction.created_at, Prediction.stage, Prediction.status, Prediction.prob_home_win,
                           Prediction.kind).where(Prediction.game_id == game_id).order_by(Prediction.created_at))
    out["predictions"] = _df(preds)
    return _jsonable(out)


# ---------------------------------------------------------------- forecasts
@app.post("/forecast/{game_id}", dependencies=auth)
def forecast(game_id: str, save: bool = True) -> dict:
    from ..pipeline import forecast_game

    sport = game_id.split("-", 1)[0]
    return forecast_game(sport, game_id, stage="manual", save=save)


@app.get("/predictions", dependencies=auth)
def predictions(sport: str | None = None, kind: str = Query("live", pattern="^(live|backtest)$"),
                limit: int = Query(100, le=1000), offset: int = 0, team: str | None = None) -> dict:
    q = (select(Prediction.id, Prediction.game_id, Prediction.sport_id, Prediction.kind, Prediction.stage,
                Prediction.status, Prediction.created_at, Prediction.event_start_utc, Prediction.prob_home_win,
                Prediction.projected_winner_team_id, Prediction.proj_home_score, Prediction.proj_away_score,
                Prediction.research_confidence, Prediction.confidence_label, Prediction.model_version_id,
                Game.home_team_id, Game.away_team_id, Game.season, Game.game_date,
                PredictionResult.home_score, PredictionResult.away_score, PredictionResult.correct_winner,
                PredictionResult.brier, PredictionResult.log_loss, PredictionResult.margin_error, PredictionResult.total_error)
         .join(Game, Game.id == Prediction.game_id)
         .outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id)
         .where(Prediction.kind == kind))
    if sport:
        q = q.where(Prediction.sport_id == sport.upper())
    if team:
        q = q.where((Game.home_team_id == team) | (Game.away_team_id == team))
    total = read_df(select(Prediction.id).where(Prediction.kind == kind)
                    .where(Prediction.sport_id == sport.upper() if sport else True)).shape[0]
    df = read_df(q.order_by(Game.game_date.desc(), Prediction.created_at.desc()).limit(limit).offset(offset))
    return {"total": total, "items": _df(df), "kind": kind,
            "note": "Backtest rows are retrospective walk-forward predictions, not pre-event forecasts." if kind == "backtest" else
                    "Live predictions were stored before the event started and are never edited or deleted."}


@app.get("/predictions/{pid}", dependencies=auth)
def prediction(pid: str) -> dict:
    with session_scope() as s:
        p = s.get(Prediction, pid)
        if not p:
            raise HTTPException(404, "prediction not found")
        out = {c.name: getattr(p, c.name) for c in Prediction.__table__.columns}
        r = s.execute(select(PredictionResult).where(PredictionResult.prediction_id == pid)).scalar_one_or_none()
        out["result"] = {c.name: getattr(r, c.name) for c in PredictionResult.__table__.columns} if r else None
    return _jsonable(out)


# ---------------------------------------------------------------- analysis
class SimRequest(BaseModel):
    sport: str = "NFL"
    home: str
    away: str
    neutral: bool = False
    date: str | None = None
    overrides: dict[str, float] = Field(default_factory=dict)
    n_sims: int | None = Field(default=None, ge=1000, le=200_000)
    seed: int = 2024


@app.post("/simulate", dependencies=auth)
def simulate(req: SimRequest) -> dict:
    from ..scenarios import simulate_hypothetical

    try:
        return simulate_hypothetical(req.sport.upper(), req.home, req.away, req.neutral, req.date, req.overrides,
                                     req.n_sims, req.seed)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/simulate/options", dependencies=auth)
def simulate_options(sport: str = "NFL") -> dict:
    from ..scenarios import OVERRIDABLE

    return {"overridable": {k: {"min": v[0], "max": v[1]} for k, v in OVERRIDABLE[sport.upper()].items()}}


@app.get("/players/search", dependencies=auth)
def players_search(sport: str = "NFL", q: str = Query(..., min_length=2)) -> list[dict]:
    from ..players import search_players

    return _jsonable(search_players(sport.upper(), q))


@app.get("/players/{player_id}", dependencies=auth)
def player(player_id: str, sport: str = "NFL") -> dict:
    from ..players import player_profile
    from ..research import reports_dir

    out = player_profile(sport.upper(), player_id)
    p = reports_dir() / f"{sport.upper()}_players.json"
    if p.exists():
        import json

        out["projection_validation"] = json.loads(p.read_text())
    return _jsonable(out)


@app.get("/performance", dependencies=auth)
def performance(sport: str | None = None) -> dict:
    from ..pipeline import evaluate_model_performance

    return evaluate_model_performance(sport.upper() if sport else None, persist=False)


@app.get("/backtests/{sport}", dependencies=auth)
def backtest_report(sport: str) -> dict:
    from ..research import load_report

    r = load_report(sport.upper())
    if not r:
        raise HTTPException(404, "no backtest report yet")
    try:
        from ..evaluation import reliability

        pg = pd.read_parquet(r["per_game_path"])
        out = {}
        for t in ("home_win", "margin", "total"):
            champ = r["champions"][t]["champion"]
            d = pg[(pg.target == t) & (pg.model == champ)]
            if t == "home_win":
                d = d[d.actual != 0.5]
                out[t] = {"model": champ, "reliability": reliability(d.pred.values, d.actual.values)}
            else:
                e = d.pred - d.actual
                out[t] = {"model": champ, "abs_error_quantiles": {str(q): float(e.abs().quantile(q)) for q in (0.5, 0.8, 0.95)},
                          "bias": float(e.mean())}
        r["champion_pooled"] = out
    except Exception as e:  # report still useful without the parquet
        r["champion_pooled_error"] = str(e)
    return _jsonable(r)


@app.get("/research/{sport}/{name}", dependencies=auth)
def research_file(sport: str, name: str) -> dict:
    import json

    from ..research import reports_dir

    if name not in ("players", "factors", "weather"):
        raise HTTPException(404, "unknown report")
    p = reports_dir() / f"{sport.upper()}_{name}.json"
    if not p.exists():
        raise HTTPException(404, "report not generated yet")
    return json.loads(p.read_text())


@app.get("/models", dependencies=auth)
def models(sport: str | None = None) -> list[dict]:
    return _jsonable(registry.history(sport.upper() if sport else None))


@app.post("/models/rollback/{version_id}", dependencies=auth)
def rollback(version_id: str) -> dict:
    try:
        return registry.rollback(version_id)
    except (KeyError, FileNotFoundError) as e:
        raise HTTPException(404, str(e))


# ---------------------------------------------------------------- integrations
@app.get("/integrations", dependencies=auth)
def integrations() -> dict:
    from ..providers import PROVIDERS

    src = {r["id"]: r for r in read_df(select(DataSource)).to_dict("records")}
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
    logs = read_df("select source, ok, status_code, latency_ms, created_at, error from api_logs where created_at >= %(t)s"
                   if _pg() else "select source, ok, status_code, latency_ms, created_at, error from api_logs",
                   {"t": since} if _pg() else None)
    out = []
    for pid, p in PROVIDERS.items():
        s = src.get(pid, {})
        lg = logs[logs.source == pid] if not logs.empty else logs
        errs = lg[~lg.ok] if not lg.empty else lg
        out.append({"id": pid, "name": p.name, "purpose": p.purpose, "requires_key": p.requires_key,
                    "configured": p.configured(), "status": s.get("status", "untested") if p.configured() else "not_configured",
                    "last_test_at": s.get("last_test_at"), "last_success_at": s.get("last_success_at"),
                    "last_error_at": s.get("last_error_at"), "last_error": s.get("last_error"),
                    "rate_limit_remaining": s.get("rate_limit_remaining"), "coverage": s.get("coverage"),
                    "calls_24h": int(len(lg)), "errors_24h": int(len(errs)),
                    "avg_latency_ms": float(lg.latency_ms.mean()) if len(lg) and lg.latency_ms.notna().any() else None,
                    "recent_errors": _df(errs.sort_values("created_at").tail(5)) if len(errs) else [],
                    "docs": p.docs_url})
    missing = [o["name"] for o in out if not o["configured"]]
    return _jsonable({"providers": out, "missing_integrations": missing,
                      "official_sources_note": "Official league sites (NFL.com, NBA.com, ...) are not scraped. NFL injury "
                      "reports come from the official league report via nflverse; NBA historical data are NBA.com exports."})


@app.post("/integrations/test", dependencies=auth)
def integrations_test() -> dict:
    from ..jobs import test_integrations

    return test_integrations()


# ---------------------------------------------------------------- jobs
_running: dict[str, threading.Thread] = {}


@app.post("/jobs/{name}", dependencies=auth)
def run_job(name: str, sport: str = "NFL", wait: bool = False) -> dict:
    from ..jobs import JOBS
    from ..jobs import run_job as rj

    if name not in JOBS:
        raise HTTPException(404, f"unknown job; available: {sorted(JOBS)}")
    if wait:
        try:
            return _jsonable(rj(name, sport.upper()))
        except Exception as e:
            raise HTTPException(500, f"{type(e).__name__}: {e}")
    key = f"{name}:{sport}"
    if key in _running and _running[key].is_alive():
        raise HTTPException(409, "job already running")
    t = threading.Thread(target=lambda: _safe(rj, name, sport.upper()), daemon=True)
    t.start()
    _running[key] = t
    return {"started": key}


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception:
        log.exception("job failed")


@app.get("/jobs", dependencies=auth)
def jobs(limit: int = 50) -> list[dict]:
    return _df(read_df(select(JobRun).order_by(JobRun.started_at.desc()).limit(limit)))


@app.get("/overview", dependencies=auth)
def overview(sport: str = "NFL") -> dict[str, Any]:
    sport = sport.upper()
    games = upcoming(sport, 7)
    inj = read_df("select team_id, player_name, position, report_status, injury, week, source_updated_at, retrieved_at "
                  "from injuries where league_id=%(lg)s and season=(select max(season) from injuries where league_id=%(lg)s) "
                  "and week=(select max(week) from injuries where league_id=%(lg)s and season=(select max(season) from injuries where league_id=%(lg)s)) "
                  "and report_status is not null order by team_id" if _pg() else
                  "select team_id, player_name, position, report_status, injury, week from injuries where 0", {"lg": sport} if _pg() else None)
    src = read_df(select(DataSource.id, DataSource.status, DataSource.last_success_at))
    return _jsonable({"sport": sport, "upcoming": games, "injuries": _df(inj), "freshness": _df(src),
                      "generated_at": dt.datetime.now(dt.timezone.utc)})
