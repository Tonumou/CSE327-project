# API tests for the no-show penalty policy (penalties.py, Feature 3):
# fee on a missed booking, fee collected on the next booking, booking
# paused after repeated no-shows.
import pytest

import penalties
import reservation_backend as rb
from conftest import ago, book, notifications_of, run_job, sql

JOIN = {"slot_type": "standard", "driver_name": "Test Driver", "driver_email": "driver@test.com",
        "license_plate": "DHA-1234"}


def no_show(client, headers, slot):
    """Book a space and let the grace period run out."""
    ticket = book(client, headers, slot).json()
    sql("UPDATE reservations SET grace_deadline = %s WHERE id = %s", (ago(minutes=1), ticket["id"]))
    run_job(rb.expire_no_shows)
    return ticket


def my_penalties(client, headers):
    return client.get("/api/penalties/me", headers=headers).json()


def test_clean_record(client, driver):
    status = my_penalties(client, driver)
    assert status["no_shows"] == 0 and status["unpaid_fees"] == 0 and status["blocked_until"] is None
    assert status["rules"]["limit"] == penalties.NO_SHOW_LIMIT


def test_no_show_costs_one_hour_of_the_tariff(client, driver, make_slot):
    ticket = no_show(client, driver, make_slot("A1"))
    fee = sql("SELECT penalty_fee FROM reservations WHERE id = %s", (ticket["id"],))[0]["penalty_fee"]
    assert float(fee) == pytest.approx(2.50)
    status = my_penalties(client, driver)
    assert status["no_shows"] == 1 and status["unpaid_fees"] == pytest.approx(2.50)
    message = notifications_of(client, driver)[0]["message"]
    assert "$2.50" in message and "next booking" in message


def test_ev_no_show_fee_uses_the_ev_tariff(client, driver, make_slot):
    ticket = no_show(client, driver, make_slot("E1", slot_type="ev_charging"))
    fee = sql("SELECT penalty_fee FROM reservations WHERE id = %s", (ticket["id"],))[0]["penalty_fee"]
    assert float(fee) == pytest.approx(5.00)


def test_fee_is_added_to_the_next_booking_once(client, driver, make_slot):
    slot = make_slot("A1")
    no_show(client, driver, slot)
    ticket = book(client, driver, slot, duration_hours=1).json()
    assert ticket["fees_included"] == pytest.approx(2.50)
    assert ticket["total_price"] == pytest.approx(5.00)  # 1 h x $2.50 + $2.50 fee
    assert my_penalties(client, driver)["unpaid_fees"] == 0

    client.post(f"/api/reservations/{ticket['id']}/checkin", headers=driver, json={"checkin_pin": ticket["checkin_pin"]})
    client.post(f"/api/reservations/{ticket['id']}/checkout", headers=driver)
    later = book(client, driver, slot, duration_hours=1).json()
    assert later["fees_included"] == 0 and later["total_price"] == pytest.approx(2.50)


def test_cancelling_the_booking_that_carried_the_fee_gives_the_fee_back(client, driver, make_slot):
    slot = make_slot("A1")
    no_show(client, driver, slot)
    ticket = book(client, driver, slot).json()
    assert my_penalties(client, driver)["unpaid_fees"] == 0
    client.post(f"/api/reservations/{ticket['id']}/cancel", headers=driver)
    assert my_penalties(client, driver)["unpaid_fees"] == pytest.approx(2.50)  # still owed


def test_cancelling_in_time_is_free(client, driver, make_slot):
    ticket = book(client, driver, make_slot("A1")).json()
    client.post(f"/api/reservations/{ticket['id']}/cancel", headers=driver)
    status = my_penalties(client, driver)
    assert status["no_shows"] == 0 and status["unpaid_fees"] == 0


def test_repeated_no_shows_pause_booking_and_waitlist(client, driver, make_slot):
    slot = make_slot("A1")
    for _ in range(penalties.NO_SHOW_LIMIT):
        no_show(client, driver, slot)
    status = my_penalties(client, driver)
    assert status["no_shows"] == penalties.NO_SHOW_LIMIT
    assert status["blocked_until"] is not None
    assert "booking is paused" in notifications_of(client, driver)[0]["message"]

    r = book(client, driver, slot)
    assert r.status_code == 403
    assert "paused" in r.json()["detail"]
    assert client.post("/api/waitlist", headers=driver, json=JOIN).status_code == 403


def test_pause_ends_after_the_block_time(client, driver, make_slot):
    slot = make_slot("A1")
    for _ in range(penalties.NO_SHOW_LIMIT):
        no_show(client, driver, slot)
    # the latest no-show was longer ago than the block time
    sql("UPDATE reservations SET grace_deadline = %s WHERE status = 'expired'",
        (ago(hours=penalties.BOOKING_BLOCK_HOURS + 1),))
    assert my_penalties(client, driver)["blocked_until"] is None
    assert book(client, driver, slot).status_code == 200


def test_old_no_shows_outside_the_window_do_not_count(client, driver, make_slot):
    slot = make_slot("A1")
    for _ in range(penalties.NO_SHOW_LIMIT):
        no_show(client, driver, slot)
    sql("UPDATE reservations SET grace_deadline = %s WHERE status = 'expired'",
        (ago(days=penalties.NO_SHOW_WINDOW_DAYS + 1),))
    assert my_penalties(client, driver)["no_shows"] == 0
