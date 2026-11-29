"""Test configuration.

Unit tests run on a throw-away SQLite database. Tests marked `pg` use the
PostgreSQL database in TEST_PG_URL (schema created from the Supabase
migration) and are skipped when it is unreachable. Tests marked
`integration` read the populated development database in DATABASE_URL.
"""

import os
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="si-test-")
INTEGRATION_URL = os.environ.get("INTEGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
os.environ.setdefault("TEST_PG_URL", "postgresql+psycopg://si:si@localhost:5432/sportsintel_test")
INTEGRATION = os.environ.get("SI_TEST_MODE") == "integration"
if not INTEGRATION:
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/unit.db"
os.environ["ENGINE_API_KEY"] = "test-key"
os.environ["REDIS_URL"] = ""
os.environ["HTTP_MAX_RETRIES"] = "2"
os.environ["CACHE_DIR"] = f"{_tmp}/cache"
os.environ["ARTIFACT_DIR"] = f"{_tmp}/models"
for k in ("SPORTSDATAIO_API_KEY", "APISPORTS_API_KEY", "ODDS_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ[k] = ""


def pytest_collection_modifyitems(config, items):
    for item in items:
        is_int = "integration" in item.keywords
        if is_int and not INTEGRATION:
            item.add_marker(pytest.mark.skip(reason="integration test: run with SI_TEST_MODE=integration"))
        if INTEGRATION and not is_int:
            item.add_marker(pytest.mark.skip(reason="unit test: run without SI_TEST_MODE"))


def pytest_configure(config):
    config.addinivalue_line("markers", "pg: requires a PostgreSQL test database")
    config.addinivalue_line("markers", "integration: requires the populated development database")


@pytest.fixture(scope="session", autouse=True)
def _db():
    from sportsintel.db.session import init_db

    if not INTEGRATION:
        init_db()
    yield
    Path(_tmp).exists()


def _env_file_url() -> str:
    env = Path(__file__).resolve().parents[1] / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("DATABASE_URL="):
                return line.split("=", 1)[1].strip()
    return ""


@pytest.fixture(scope="session")
def integration_url():
    url = os.environ.get("INTEGRATION_DATABASE_URL") or _env_file_url()
    if not url or url.startswith("sqlite"):
        pytest.skip("no populated PostgreSQL development database configured")
    from sqlalchemy import create_engine, text

    try:
        with create_engine(url).connect() as c:
            n = c.execute(text("select count(*) from games")).scalar()
    except Exception as e:
        pytest.skip(f"integration DB unreachable: {e}")
    if not n:
        pytest.skip("integration DB is empty")
    return url
