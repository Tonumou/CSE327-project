# API tests for EV charging coordination and turnover (ev_charging.py, Feature 4).
import datetime

import pytest

import ev_charging as ev
from conftest import ago, book, notifications_of, run_job, sql


def in_minutes(m):
    return datetime.datetime.now() + datetime.timedelta(minutes=m)


@pytest.fixture
def charging(client, driver, make_slot):
    """A driver who booked EV charger E1 for 30 minutes and has checked in."""
    slot = make_slot("E1", slot_type="ev_charging")
    ticket = book(client, driver, slot, charging_minutes=30).json()
    client.post(f"/api/reservations/{ticket['id']}/checkin", headers=driver,
                json={"checkin_pin": ticket["checkin_pin"]})
    return ticket


def stage_of(ticket):
    return sql("SELECT turnover_stage FROM reservations WHERE id = %s", (ticket["id"],))[0]["turnover_stage"]


def set_end(ticket, when):
    sql("UPDATE reservations SET end_time = %s WHERE id = %s", (when, ticket["id"]))


def test_ev_charger_is_priced_by_charging_minutes(client, driver, make_slot):
    slot = make_slot("E1", slot_type="ev_charging")
    ticket = book(client, driver, slot, charging_minutes=90).json()
    assert ticket["total_price"] == pytest.approx(7.50)  # 1.5 h x $5.00
    saved = client.get(f"/api/reservations/{ticket['id']}", headers=driver).json()
    assert saved["charging_minutes"] == 90 and saved["duration_hours"] == 2  # rounded up


def test_standard_space_ignores_charging_minutes(client, driver, make_slot):
    ticket = book(client, driver, make_slot("A1"), duration_hours=2, charging_minutes=30).json()
    assert ticket["total_price"] == pytest.approx(5.00)
    saved = client.get(f"/api/reservations/{ticket['id']}", headers=driver).json()
    assert saved["charging_minutes"] is None


def test_charging_time_starts_at_checkin(client, driver, charging):
    end = datetime.datetime.fromisoformat(
        client.get(f"/api/reservations/{charging['id']}", headers=driver).json()["end_time"])
    assert abs(end - in_minutes(30)) < datetime.timedelta(seconds=10)


def test_turnover_messages_one_per_stage(client, operator, driver, charging):
    run_job(ev.ev_turnover_check)
    assert notifications_of(client, driver) == []  # still charging, nothing to say

    set_end(charging, in_minutes(5))
    run_job(ev.ev_turnover_check)
    run_job(ev.ev_turnover_check)  # second round must not repeat the message
    assert [n["kind"] for n in notifications_of(client, driver)] == ["ev_ending_soon"]
    assert stage_of(charging) == ev.ENDING_SOON

    set_end(charging, ago(minutes=2))
    run_job(ev.ev_turnover_check)
    assert notifications_of(client, driver)[0]["kind"] == "ev_charged"

    set_end(charging, ago(minutes=ev.IDLE_GRACE_MINUTES + 5))
    run_job(ev.ev_turnover_check)
    assert notifications_of(client, driver)[0]["kind"] == "ev_idle_fee"
    assert [n["kind"] for n in notifications_of(client, operator)] == ["ev_idle"]
    assert stage_of(charging) == ev.IDLE


def test_skipped_stages_send_only_the_newest_message(client, driver, charging):
    set_end(charging, ago(minutes=ev.IDLE_GRACE_MINUTES + 1))
    run_job(ev.ev_turnover_check)
    assert [n["kind"] for n in notifications_of(client, driver)] == ["ev_idle_fee"]


def test_idle_fee_is_charged_at_checkout(client, driver, charging):
    set_end(charging, ago(minutes=ev.IDLE_GRACE_MINUTES + 10))
    r = client.post(f"/api/reservations/{charging['id']}/checkout", headers=driver).json()
    assert 10 * ev.IDLE_FEE_PER_MINUTE <= r["idle_fee"] <= 11 * ev.IDLE_FEE_PER_MINUTE
    assert r["total_price"] == pytest.approx(2.50 + r["idle_fee"])
    assert "idle fee" in r["message"]
    saved = client.get(f"/api/reservations/{charging['id']}", headers=driver).json()
    assert saved["idle_fee"] == r["idle_fee"]


def test_no_idle_fee_when_moved_in_time(client, driver, charging):
    set_end(charging, ago(minutes=ev.IDLE_GRACE_MINUTES - 2))
    r = client.post(f"/api/reservations/{charging['id']}/checkout", headers=driver).json()
    assert r["idle_fee"] == 0


def test_charger_board_shows_states_and_hides_plates_from_drivers(client, operator, driver, driver2, charging, make_slot):
    make_slot("E2", slot_type="ev_charging")
    board = client.get("/api/ev/chargers", headers=driver2).json()
    by_code = {c["slot_code"]: c for c in board["chargers"]}
    assert by_code["E1"]["state"] == "charging"
    assert by_code["E2"]["state"] == "free" and by_code["E2"]["free_at"] is not None
    assert "license_plate" not in by_code["E1"]
    assert board["next_free_at"] == by_code["E2"]["free_at"]
    assert board["rules"]["rate_per_hour"] == 5.00

    op_board = client.get("/api/ev/chargers", headers=operator).json()
    e1 = next(c for c in op_board["chargers"] if c["slot_code"] == "E1")
    assert e1["license_plate"] == "DHAKA-METRO 11-2233"


def test_charger_board_idle_charger_has_no_free_time(client, driver, charging):
    set_end(charging, ago(minutes=ev.IDLE_GRACE_MINUTES + 3))
    e1 = client.get("/api/ev/chargers", headers=driver).json()["chargers"][0]
    assert e1["state"] == "idle" and e1["free_at"] is None and e1["idle_fee"] > 0


def test_charger_board_needs_login(client):
    assert client.get("/api/ev/chargers").status_code == 401
