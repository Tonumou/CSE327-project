# ------------------------------------------------------------
# conftest.py - shared set-up for all tests (pytest loads it first)
#
# The API tests use their own database "smart_parking_test", so the
# real data in "smart_parking" is never touched. XAMPP MySQL has to
# be running for them; if it is not, those tests are skipped and the
# unit tests still run.
# ------------------------------------------------------------
import datetime
import os
import sys

import pymysql
import pytest

# make "import config", "import auth" ... work from the tests folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402

config.DB_NAME = "smart_parking_test"  # must happen before the other modules connect

# emptied before every test (children before parents)
TABLES = ["notifications", "waitlist", "sessions", "reservations", "users", "detection_logs", "slots"]

RATES = {"standard": 2.50, "ev_charging": 5.00, "handicapped": 2.50}


def mysql_running():
    try:
        pymysql.connect(host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
                        password=config.DB_PASSWORD, connect_timeout=2).close()
        return True
    except pymysql.err.OperationalError:
        return False


@pytest.fixture(scope="session")
def test_db():
    """Create the test database and every table once per test run,
    in the same order as main.py does when the server starts."""
    if not mysql_running():
        pytest.skip("MySQL is not running - start it in the XAMPP Control Panel")
    import abandoned_vehicle
    import auth
    import database
    import ev_charging
    import notifications
    import penalties
    import reservation_backend
    import waitlist

    database.init_database()
    auth.ensure_auth_tables()
    reservation_backend.ensure_reservation_tables()
    notifications.ensure_notification_table()
    penalties.ensure_penalty_columns()
    waitlist.ensure_waitlist_table()
    ev_charging.ensure_ev_columns()
    abandoned_vehicle.ensure_abandoned_columns()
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


def sql(query, params=()):
    """Run one SQL statement on the test database; returns all rows."""
    import database

    conn = database.get_connection()
    with conn.cursor() as cur:
        cur.execute(query, params)
        rows = cur.fetchall()
    conn.close()
    return rows


def run_job(job):
    """Run one background-worker job (job(cur)) once, like the grace worker does."""
    import database

    conn = database.get_connection()
    with conn.cursor() as cur:
        job(cur)
    conn.close()


def ago(**delta):
    return datetime.datetime.now() - datetime.timedelta(**delta)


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


def headers_of(data):
    return {"Authorization": f"Bearer {data['token']}"}


@pytest.fixture
def operator(client):
    """The first account, which becomes the operator. Returns auth headers."""
    return headers_of(register(client, "Lot Operator", "operator@test.com"))


@pytest.fixture
def driver(client, operator):
    """A normal driver account (registered after the operator)."""
    return headers_of(register(client, "Test Driver", "driver@test.com"))


@pytest.fixture
def driver2(client, driver):
    """A second driver account."""
    return headers_of(register(client, "Second Driver", "driver2@test.com"))


@pytest.fixture
def make_slot(db):
    """Insert a slot straight into the database and return its id."""
    def _make(code="A1", status="free", slot_type="standard"):
        slot_id = db.add_slot(code, 0, 0, 100, 200)
        if status != "free":
            db.update_slot_status(slot_id, status)
        if slot_type != "standard":
            sql("UPDATE slots SET slot_type = %s, hourly_rate = %s WHERE id = %s",
                (slot_type, RATES[slot_type], slot_id))
        return slot_id
    return _make


BOOKING = {"driver_name": "Test Driver", "driver_email": "driver@test.com",
           "license_plate": "dhaka-metro 11-2233", "duration_hours": 2}


def book(client, headers, slot_id, **changes):
    return client.post("/api/reservations", headers=headers, json={**BOOKING, "slot_id": slot_id, **changes})


def slot_status(client, slot_id):
    return next(s["status"] for s in client.get("/api/slots").json() if s["id"] == slot_id)


def notifications_of(client, headers):
    return client.get("/api/notifications", headers=headers).json()
