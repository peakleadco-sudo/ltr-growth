"""Automation jobs (invoked by n8n via the API, or by the built-in scheduler)."""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from contextlib import contextmanager

from .config import get_settings

log = logging.getLogger(__name__)
_lock = threading.Lock()
SPORTS_LIVE = ("NFL", "NBA")


@contextmanager
def exclusive(name: str, ttl_s: int = 3 * 3600):
    """Prevent overlapping heavy jobs (Redis lock when configured, process lock otherwise)."""
    s = get_settings()
    if s.redis_url:
        try:
            import redis

            r = redis.Redis.from_url(s.redis_url)
            key = f"si:lock:{name}"
            if not r.set(key, "1", nx=True, ex=ttl_s):
                raise RuntimeError(f"job {name} already running")
            try:
                yield
            finally:
                r.delete(key)
            return
        except RuntimeError:
            raise
        except Exception as e:  # redis unavailable -> fall back
            log.warning("redis lock unavailable: %s", e)
    if not _lock.acquire(blocking=False):
        raise RuntimeError("another job is running")
    try:
        yield
    finally:
        _lock.release()


def refresh_data(sport: str = "NFL") -> dict:
    from . import pipeline as p

    out = {"sports_data": p.fetch_sports_data(sport)}
    for name, fn in (("player_statistics", p.fetch_player_statistics), ("injuries", p.fetch_injury_reports),
                     ("lineups", p.fetch_starting_lineups), ("weather", p.fetch_weather_data),
                     ("market", p.fetch_historical_market_data)):
        try:
            out[name] = fn(sport)
        except Exception as e:  # recorded, never silently replaced by stale data
            out[name] = {"status": "error", "error": str(e)}
    out["validation"] = {k: v for k, v in p.validate_data(sport).items() if k != "issues"}
    p.invalidate_feature_cache()
    return out


def hourly_news(sport: str = "NFL") -> dict:
    from . import pipeline as p

    out = {"injuries": p.fetch_injury_reports(sport), "lineups": p.fetch_starting_lineups(sport)}
    p.invalidate_feature_cache()
    return out


def morning(sport: str = "NFL") -> dict:
    from . import pipeline as p

    out = {"refresh": refresh_data(sport)}
    out["forecasts"] = p.run_stage_predictions(sport, "morning")
    return out


def stage_check(sport: str = "NFL") -> dict:
    from . import pipeline as p

    return p.run_stage_predictions(sport, None)


def post_event(sport: str = "NFL") -> dict:
    from . import pipeline as p

    out = {"sports_data": p.fetch_sports_data(sport)}
    out["results"] = p.collect_final_results(sport)
    p.invalidate_feature_cache()
    from .research import save_report

    save_report(sport, "performance", p.evaluate_model_performance(sport, persist=False))
    return out


def weekly_report(sport: str = "NFL") -> dict:
    from . import pipeline as p
    from .research import reports_dir

    from .research import save_report

    perf = p.evaluate_model_performance(sport, persist=True)
    save_report(sport, "performance", perf)
    stamp = dt.date.today().isoformat()
    (reports_dir() / f"{sport}_weekly_{stamp}.json").write_text(json.dumps(perf, indent=2, default=str))
    return {"live_n": perf["live"]["overall"].get("n"), "proposals": perf["optimization"]["data"]["proposals"]}


def monthly_retrain_check(sport: str = "NFL") -> dict:
    from . import pipeline as p

    with exclusive(f"retrain:{sport}"):
        out = {"challenger": p.train_challenger_model(sport)}
        out["promotion"] = p.promote_challenger_if_justified(sport)
    return out


def test_integrations(sport: str = "ALL") -> dict:
    from .providers import test_all

    return {r.source: {"ok": r.ok, "status": r.status, "detail": r.detail} for r in test_all()}


JOBS = {"refresh_data": refresh_data, "hourly_news": hourly_news, "morning": morning, "stage_check": stage_check,
        "post_event": post_event, "weekly_report": weekly_report, "monthly_retrain_check": monthly_retrain_check,
        "test_integrations": test_integrations}


def run_job(name: str, sport: str = "NFL") -> dict:
    from .pipeline import job

    if name not in JOBS:
        raise KeyError(name)
    with job(f"{name}:{sport}") as j:
        j.detail = JOBS[name](sport)
    return {"job_run_id": j.id, "detail": j.detail}


def start_scheduler(blocking: bool = True):  # pragma: no cover - long-running
    """Built-in alternative to n8n (use one or the other, not both)."""
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger

    sch = (BlockingScheduler if blocking else BackgroundScheduler)(timezone="UTC")

    def safe(name, sport):
        try:
            run_job(name, sport)
        except Exception:
            log.exception("job %s failed", name)

    for sport in ("NFL",):  # NBA live jobs activate once SportsDataIO is configured
        sch.add_job(safe, CronTrigger(hour=11, minute=7), args=["morning", sport], id=f"morning_{sport}")
        sch.add_job(safe, CronTrigger(minute=23), args=["hourly_news", sport], id=f"news_{sport}")
        sch.add_job(safe, CronTrigger(minute="*/15"), args=["stage_check", sport], id=f"stage_{sport}")
        sch.add_job(safe, CronTrigger(hour="3,5,7,9", minute=41), args=["post_event", sport], id=f"post_{sport}")
        sch.add_job(safe, CronTrigger(day_of_week="tue", hour=13, minute=17), args=["weekly_report", sport], id=f"weekly_{sport}")
        sch.add_job(safe, CronTrigger(day=2, hour=14, minute=11), args=["monthly_retrain_check", sport], id=f"monthly_{sport}")
    sch.add_job(safe, CronTrigger(hour="*/6", minute=3), args=["test_integrations", "ALL"], id="integrations")
    sch.start()
    return sch


# ---------------------------------------------------------------------------
# On-demand request queue (dashboard -> engine_requests -> runner)
# ---------------------------------------------------------------------------
def process_requests(limit: int = 20) -> dict:
    """Process queued `engine_requests` (used by the GitHub Actions on-demand workflow)."""
    from sqlalchemy import select

    from .agents.core import _jsonable
    from .db.schema import EngineRequest
    from .db.session import session_scope

    done = []
    for _ in range(limit):
        with session_scope() as s:
            q = select(EngineRequest).where(EngineRequest.status == "queued").order_by(EngineRequest.created_at).limit(1)
            if s.get_bind().dialect.name == "postgresql":
                q = q.with_for_update(skip_locked=True)
            req = s.execute(q).scalar_one_or_none()
            if req is None:
                break
            req.status, req.started_at = "running", dt.datetime.now(dt.timezone.utc)
            rid, kind, params = req.id, req.kind, dict(req.params or {})
        try:
            result = _run_request(kind, params)
            status, err = "done", None
        except Exception as e:  # recorded on the request row
            log.exception("request %s failed", rid)
            result, status, err = None, "failed", f"{type(e).__name__}: {e}"
        with session_scope() as s:
            r = s.get(EngineRequest, rid)
            r.status, r.result, r.error = status, _jsonable(result), err
            r.finished_at = dt.datetime.now(dt.timezone.utc)
        done.append({"id": rid, "kind": kind, "status": status})
    return {"processed": done}


ALLOWED_REQUEST_JOBS = {"refresh_data", "morning", "post_event", "weekly_report", "test_integrations"}


def _run_request(kind: str, params: dict):
    if kind == "simulate":
        from .scenarios import simulate_hypothetical

        return simulate_hypothetical(str(params.get("sport", "NFL")).upper(), params["home"], params["away"],
                                     bool(params.get("neutral", False)), params.get("date"),
                                     params.get("overrides") or {}, params.get("n_sims"), int(params.get("seed", 2024)))
    if kind == "forecast":
        from .pipeline import forecast_game

        gid = str(params["game_id"])
        return forecast_game(gid.split("-", 1)[0], gid, stage="manual")
    if kind == "job":
        name = str(params.get("name"))
        if name not in ALLOWED_REQUEST_JOBS:
            raise ValueError(f"job {name} not allowed from the dashboard")
        return run_job(name, str(params.get("sport", "NFL")).upper())
    raise ValueError(f"unknown request kind {kind}")
