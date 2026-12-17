# ------------------------------------------------------------
# conftest.py - shared set-up for all tests (pytest loads it first)
#
# The API tests use their own database "smart_parking_test", so the
# real data in "smart_parking" is never touched. XAMPP MySQL has to
# be running for them; if it is not, those tests are skipped and the
# unit tests still run.
# ------------------------------------------------------------
import os
import sys

import pymysql
import pytest

# make "import config", "import auth" ... work from the tests folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402

config.DB_NAME = "smart_parking_test"  # must happen before the other modules connect

TABLES = ["sessions", "reservations", "users", "detection_logs", "slots"]


def mysql_running():
    try:
        pymysql.connect(host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
                        password=config.DB_PASSWORD, connect_timeout=2).close()
        return True
    except pymysql.err.OperationalError:
        return False


@pytest.fixture(scope="session")
def test_db():
    """Create the test database and all tables once per test run."""
    if not mysql_running():
        pytest.skip("MySQL is not running - start it in the XAMPP Control Panel")
    import auth
    import database
    import reservation_backend

    database.init_database()
    reservation_backend.ensure_reservation_tables()
    auth.ensure_auth_tables()
    yield
    conn = pymysql.connect(host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
                           password=config.DB_PASSWORD)
    with conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {config.DB_NAME}")
    conn.close()


@pytest.fixture
def db(test_db):
    """Empty every table before a test, so each test starts from zero."""
    import database

    conn = database.get_connection()
    with conn.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        for table in TABLES:
            cur.execute(f"TRUNCATE TABLE {table}")
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    conn.close()
    return database


@pytest.fixture
def client(db):
    """Test client for the FastAPI app. It is not used as a context manager,
    so the camera detector and the grace worker threads are NOT started."""
    from fastapi.testclient import TestClient

    from main import app

    return TestClient(app)


def register(client, name, email, password="secret123"):
    r = client.post("/api/auth/register", json={"full_name": name, "email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def operator(client):
    """The first account, which becomes the operator. Returns auth headers."""
    data = register(client, "Lot Operator", "operator@test.com")
    return {"Authorization": f"Bearer {data['token']}"}


@pytest.fixture
def driver(client, operator):
    """A normal driver account (registered after the operator)."""
    data = register(client, "Test Driver", "driver@test.com")
    return {"Authorization": f"Bearer {data['token']}"}


@pytest.fixture
def make_slot(db):
    """Insert a slot straight into the database and return its id."""
    def _make(code="A1", status="free"):
        slot_id = db.add_slot(code, 0, 0, 100, 200)
        if status != "free":
            db.update_slot_status(slot_id, status)
        return slot_id
    return _make
