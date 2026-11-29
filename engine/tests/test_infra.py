"""Infrastructure tests: HTTP resilience, provider configuration, validation, API security, DB integrity."""

import datetime as dt
import os

import httpx
import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from sportsintel import http
from sportsintel.db.repo import upsert
from sportsintel.db.schema import ApiLog, Game, League, Sport, Team
from sportsintel.db.session import session_scope


class _FakeClient:
    """Stands in for httpx.Client, replaying a scripted sequence of responses."""

    script: list = []
    calls = 0

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url, params=None, headers=None):
        _FakeClient.calls += 1
        item = _FakeClient.script.pop(0)
        if isinstance(item, Exception):
            raise item
        status, body = item
        return httpx.Response(status, content=body, request=httpx.Request("GET", url, params=params))


@pytest.fixture
def fake_http(monkeypatch):
    monkeypatch.setattr(http.httpx, "Client", _FakeClient)
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    _FakeClient.calls = 0
    return _FakeClient


def test_retry_then_success_and_logging(fake_http):
    fake_http.script = [(503, b"busy"), httpx.ConnectError("boom"), (200, b'{"ok": true}')]
    r = http.get("unit", "https://example.test/x", params={"apiKey": "SECRET123"})
    assert r.json() == {"ok": True} and fake_http.calls == 3
    with session_scope() as s:
        logs = s.query(ApiLog).filter(ApiLog.source == "unit").all()
        assert [lg.ok for lg in logs][-3:] == [False, False, True]
        assert all("SECRET123" not in lg.endpoint for lg in logs)  # credentials masked


def test_non_retryable_raises_immediately(fake_http):
    fake_http.script = [(404, b"nope")]
    with pytest.raises(http.ProviderError):
        http.get("unit", "https://example.test/missing")
    assert fake_http.calls == 1


def test_stale_cache_only_when_explicitly_allowed(fake_http):
    fake_http.script = [(200, b"v1")]
    http.get("unit", "https://example.test/c", cache_ttl_s=1)
    fake_http.script = [(500, b"x")] * 3
    with pytest.raises(http.ProviderError):
        http.get("unit", "https://example.test/c", cache_ttl_s=0)
    fake_http.script = [(500, b"x")] * 3
    r = http.get("unit", "https://example.test/c", allow_stale=True)
    assert r.stale is True and r.content == b"v1"


def test_keyed_providers_report_not_configured():
    from sportsintel.providers import PROVIDERS

    for pid in ("sportsdataio", "apisports", "oddsapi", "anthropic"):
        res = PROVIDERS[pid].test_connection()
        assert res.status == "not_configured" and not res.ok
    with pytest.raises(http.NotConfiguredError):
        PROVIDERS["sportsdataio"].nba_games_by_date(dt.date(2025, 1, 1))


def _seed_minimal():
    with session_scope() as s:
        upsert(s, Sport, [{"id": "NFL", "name": "NFL"}], ["id"])
        upsert(s, League, [{"id": "NFL", "sport_id": "NFL", "name": "NFL"}], ["id"])
        upsert(s, Team, [{"id": f"NFL-{t}", "league_id": "NFL", "abbreviation": t, "name": t} for t in "ABC"], ["id"])


def test_validation_flags_bad_games():
    from sportsintel.validation import validate_data

    _seed_minimal()
    d = dt.date(2020, 9, 13)
    rows = [
        dict(id="NFL-ok", home_team_id="NFL-A", away_team_id="NFL-B", home_score=24, away_score=17, game_date=d),
        dict(id="NFL-dup", home_team_id="NFL-A", away_team_id="NFL-B", home_score=21, away_score=20, game_date=d),
        dict(id="NFL-range", home_team_id="NFL-C", away_team_id="NFL-B", home_score=140, away_score=0, game_date=dt.date(2020, 9, 20)),
    ]
    for r in rows:
        r.update(league_id="NFL", season=2020, season_type="REG", week=1, status="final", source="unit",
                 retrieved_at=dt.datetime.now(dt.timezone.utc))
    with session_scope() as s:
        upsert(s, Game, rows, ["id"])
    rep = validate_data("NFL")
    checks = {i["check"] for i in rep["issues"]}
    assert {"duplicate_game", "score_out_of_range", "team_double_booked"} <= checks
    assert rep["critical_games"] >= 3


def test_upsert_is_idempotent():
    _seed_minimal()
    with session_scope() as s:
        upsert(s, Team, [{"id": "NFL-A", "league_id": "NFL", "abbreviation": "A", "name": "Renamed"}], ["id"])
    with session_scope() as s:
        assert s.get(Team, "NFL-A").name == "Renamed"
        assert s.query(Team).filter(Team.league_id == "NFL").count() == 3


def test_api_requires_key():
    from fastapi.testclient import TestClient

    from sportsintel.api.main import app

    c = TestClient(app)
    assert c.get("/health").status_code == 200
    assert c.get("/sports").status_code == 401
    assert c.get("/sports", headers={"X-API-Key": "wrong"}).status_code == 401
    r = c.get("/sports", headers={"X-API-Key": "test-key"})
    assert r.status_code == 200


def test_simulate_endpoint_without_models_is_explicit():
    from fastapi.testclient import TestClient

    from sportsintel.api.main import app

    r = TestClient(app).post("/simulate", headers={"X-API-Key": "test-key"}, json={"sport": "NFL", "home": "NFL-A", "away": "NFL-B"})
    assert r.status_code == 200 and r.json()["status"] == "unavailable"


@pytest.mark.pg
def test_postgres_predictions_are_append_only():
    url = os.environ["TEST_PG_URL"]
    try:
        eng = create_engine(url)
        eng.connect().close()
    except Exception as e:
        pytest.skip(f"no test postgres: {e}")
    from pathlib import Path

    sql = (Path(__file__).resolve().parents[2] / "supabase/migrations/20261129000000_init.sql").read_text()
    raw = eng.raw_connection()
    cur = raw.cursor()
    cur.execute("drop schema public cascade; create schema public;")
    cur.execute(sql)
    raw.commit()
    raw.close()
    with eng.begin() as c:
        c.execute(text("insert into sports(id,name,active) values ('NFL','NFL',false)"))
        c.execute(text("insert into leagues(id,sport_id,name,level) values ('NFL','NFL','NFL','pro')"))
        for t in ("NFL-A", "NFL-B"):
            c.execute(text("insert into teams(id,league_id,abbreviation,name,active) values (:t,'NFL',:t,:t,true)"), {"t": t})
        c.execute(text("insert into games(id,league_id,season,season_type,home_team_id,away_team_id,neutral_site,status,source,retrieved_at) "
                       "values ('NFL-g','NFL',2026,'REG','NFL-A','NFL-B',false,'scheduled','unit',now())"))
        c.execute(text("insert into predictions(id,game_id,sport_id,kind,stage,status,input_data_version,created_at,prob_home_win,payload) "
                       "values ('p1','NFL-g','NFL','live','manual','published','x',now(),0.6,'{}')"))
    with pytest.raises(Exception, match="append-only"):
        with eng.begin() as c:
            c.execute(text("delete from predictions where id='p1'"))
    with pytest.raises(Exception, match="immutable"):
        with eng.begin() as c:
            c.execute(text("update predictions set prob_home_win=0.9 where id='p1'"))
    with eng.begin() as c:
        assert c.execute(text("select prob_home_win from predictions where id='p1'")).scalar() == 0.6
        rls = c.execute(text("select count(*) from pg_tables where schemaname='public' and rowsecurity")).scalar()
        total = c.execute(text("select count(*) from pg_tables where schemaname='public'")).scalar()
        assert rls == total


def test_point_in_time_rolling_features():
    from sportsintel.features.common import rolling_features

    long = pd.DataFrame({"team_id": ["A"] * 6, "season": [2020] * 6, "excluded": [False] * 6,
                         "game_date": pd.date_range("2020-01-01", periods=6, freq="7D"),
                         "x": [10.0, 20, 30, 40, 50, 60], "margin": [1.0, 2, 3, 4, 5, 6]})
    r = rolling_features(long, ["x"], halflife=2, shrink_k=0.0)
    # feature at game i uses only games < i
    assert r["std_x"].iloc[1] == pytest.approx(10.0)
    assert r["std_x"].iloc[3] == pytest.approx(20.0)
    long2 = long.copy()
    long2.loc[3, "x"] = 999
    r2 = rolling_features(long2, ["x"], halflife=2, shrink_k=0.0)
    pd.testing.assert_series_equal(r["ewm_x"].iloc[:4], r2["ewm_x"].iloc[:4])


@pytest.mark.pg
def test_dashboard_access_policies():
    """Signed-in users can read research data and queue only their own requests; nothing else."""
    from pathlib import Path

    url = os.environ["TEST_PG_URL"]
    try:
        eng = create_engine(url)
        eng.connect().close()
    except Exception as e:
        pytest.skip(f"no test postgres: {e}")
    root = Path(__file__).resolve().parents[2] / "supabase/migrations"
    raw = eng.raw_connection()
    cur = raw.cursor()
    cur.execute("drop schema public cascade; create schema public;")
    cur.execute("do $$ begin if not exists (select 1 from pg_roles where rolname='authenticated') then "
                "create role authenticated; end if; end $$; create schema if not exists auth; "
                "create or replace function auth.uid() returns uuid language sql stable as "
                "'select nullif(current_setting(''request.jwt.claim.sub'', true), '''')::uuid'; "
                "grant usage on schema public, auth to authenticated;")
    cur.execute((root / "20261129000000_init.sql").read_text())
    cur.execute((root / "20261129120000_dashboard_access.sql").read_text())
    raw.commit()
    raw.close()
    me, other = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
    with eng.begin() as c:
        c.execute(text("insert into sports(id,name,active) values ('NFL','NFL',true)"))
        c.execute(text("insert into model_artifacts(artifact_path,sha256,size_bytes,content,created_at) values ('a','x',1,'\\x00',now())"))

    def as_user(sql, params=None):
        with eng.begin() as c:
            c.execute(text("set local role authenticated"))
            c.execute(text(f"set local request.jwt.claim.sub = '{me}'"))
            res = c.execute(text(sql), params or {})
            return res.fetchall() if res.returns_rows else None

    assert as_user("select id from sports") == [("NFL",)]
    try:  # private: denied outright here, or zero rows where Supabase's default grants exist
        assert as_user("select * from model_artifacts") == []
    except Exception as e:
        assert "permission denied" in str(e)
    as_user("insert into engine_requests(id,kind,params,status,requested_by,created_at) "
            "values ('r1','simulate','{}','queued',:u,now())", {"u": me})
    assert as_user("select id from engine_requests") == [("r1",)]
    with pytest.raises(Exception):
        as_user("insert into engine_requests(id,kind,params,status,requested_by,created_at) "
                "values ('r2','simulate','{}','queued',:u,now())", {"u": other})
    with pytest.raises(Exception):
        as_user("insert into engine_requests(id,kind,params,status,requested_by,created_at) "
                "values ('r3','drop_tables','{}','queued',:u,now())", {"u": me})
    with pytest.raises(Exception):
        as_user("insert into sports(id,name,active) values ('X','x',true)")
    assert as_user("select count(*) from v_upcoming_forecasts") == [(0,)]


def test_request_queue_processes_and_records_failures():
    from sportsintel.db.schema import EngineRequest
    from sportsintel.jobs import process_requests

    with session_scope() as s:
        s.add(EngineRequest(id="q-bad", kind="job", params={"name": "drop_everything"}, status="queued"))
        s.add(EngineRequest(id="q-sim", kind="simulate", params={"sport": "NFL", "home": "NFL-A", "away": "NFL-B"}, status="queued"))
    out = process_requests()
    st = {r["id"]: r["status"] for r in out["processed"]}
    assert st["q-bad"] == "failed"
    assert st["q-sim"] == "done"  # completes with an explicit "unavailable" result (no models in unit DB)
    with session_scope() as s:
        assert "not allowed" in s.get(EngineRequest, "q-bad").error
        assert s.get(EngineRequest, "q-sim").result["status"] == "unavailable"
