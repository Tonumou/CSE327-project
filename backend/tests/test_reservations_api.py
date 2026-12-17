# API tests for reservations and the 15-minute grace period
# (reservation_backend.py): book, check in with PIN, cancel, auto-expire.
import datetime

import pytest

import reservation_backend as rb

BOOKING = {"driver_name": "Test Driver", "driver_email": "driver@test.com",
           "license_plate": "dhaka-metro 11-2233", "duration_hours": 2}


def book(client, slot_id, **changes):
    return client.post("/api/reservations", json={**BOOKING, "slot_id": slot_id, **changes})


def slot_status(client, slot_id):
    return next(s["status"] for s in client.get("/api/slots").json() if s["id"] == slot_id)


def test_booking_a_free_slot(client, make_slot):
    slot = make_slot("A1")
    before = datetime.datetime.now()
    r = book(client, slot)
    assert r.status_code == 200
    ticket = r.json()
    assert ticket["slot_code"] == "A1"
    assert len(ticket["checkin_pin"]) == 4
    assert ticket["total_price"] == pytest.approx(5.00)  # 2 h x $2.50
    deadline = datetime.datetime.fromisoformat(ticket["grace_deadline"])
    assert datetime.timedelta(minutes=14) < deadline - before <= datetime.timedelta(minutes=15, seconds=5)
    assert slot_status(client, slot) == "reserved"

    saved = client.get(f"/api/reservations/{ticket['id']}").json()
    assert saved["status"] == "pending"
    assert saved["license_plate"] == "DHAKA-METRO 11-2233"
    assert "checkin_pin" not in saved


@pytest.mark.parametrize("status", ["occupied", "reserved"])
def test_cannot_book_a_slot_that_is_not_free(client, make_slot, status):
    slot = make_slot("A1", status)
    r = book(client, slot)
    assert r.status_code == 400
    assert status in r.json()["detail"]


def test_cannot_book_missing_slot_or_bad_input(client, make_slot):
    assert book(client, 9999).status_code == 404
    slot = make_slot("A1")
    assert book(client, slot, duration_hours=0).status_code == 422
    assert book(client, slot, duration_hours=25).status_code == 422
    assert book(client, slot, license_plate="").status_code == 422


def test_second_driver_cannot_take_a_reserved_slot(client, make_slot):
    slot = make_slot("A1")
    assert book(client, slot).status_code == 200
    assert book(client, slot, driver_email="other@test.com").status_code == 400


def test_checkin_with_wrong_then_right_pin(client, make_slot):
    slot = make_slot("A1")
    ticket = book(client, slot).json()
    wrong = "0000" if ticket["checkin_pin"] != "0000" else "1111"

    r = client.post(f"/api/reservations/{ticket['id']}/checkin", json={"checkin_pin": wrong})
    assert r.status_code == 400
    assert client.get(f"/api/reservations/{ticket['id']}").json()["status"] == "pending"

    r = client.post(f"/api/reservations/{ticket['id']}/checkin", json={"checkin_pin": ticket["checkin_pin"]})
    assert r.status_code == 200
    saved = client.get(f"/api/reservations/{ticket['id']}").json()
    assert saved["status"] == "active"
    assert saved["checked_in_at"] is not None
    assert slot_status(client, slot) == "occupied"

    again = client.post(f"/api/reservations/{ticket['id']}/checkin", json={"checkin_pin": ticket["checkin_pin"]})
    assert again.status_code == 400


def test_cancel_frees_the_slot(client, make_slot):
    slot = make_slot("A1")
    ticket = book(client, slot).json()
    r = client.post(f"/api/reservations/{ticket['id']}/cancel")
    assert r.status_code == 200
    assert client.get(f"/api/reservations/{ticket['id']}").json()["status"] == "cancelled"
    assert slot_status(client, slot) == "free"
    assert client.post(f"/api/reservations/{ticket['id']}/cancel").status_code == 400
    assert client.post("/api/reservations/9999/cancel").status_code == 404


def test_active_list_shows_only_open_bookings(client, make_slot):
    a = book(client, make_slot("A1")).json()
    b = book(client, make_slot("A2")).json()
    client.post(f"/api/reservations/{b['id']}/cancel")
    active = client.get("/api/reservations/active").json()
    assert [r["id"] for r in active] == [a["id"]]
    assert "checkin_pin" not in active[0]


def test_grace_worker_expires_late_bookings_only(client, db, make_slot):
    late_slot, fresh_slot = make_slot("A1"), make_slot("A2")
    late = book(client, late_slot).json()
    fresh = book(client, fresh_slot).json()

    # pretend the first booking was made 16 minutes ago
    conn = db.get_connection()
    with conn.cursor() as cur:
        cur.execute("UPDATE reservations SET grace_deadline = %s WHERE id = %s",
                    (datetime.datetime.now() - datetime.timedelta(minutes=1), late["id"]))
    conn.close()

    rb.GracePeriodWorker().check_expired_reservations()

    assert client.get(f"/api/reservations/{late['id']}").json()["status"] == "expired"
    assert client.get(f"/api/reservations/{fresh['id']}").json()["status"] == "pending"
    assert slot_status(client, late_slot) == "free"
    assert slot_status(client, fresh_slot) == "reserved"


def test_operator_changes_slot_type_and_price(client, operator, driver, make_slot):
    slot = make_slot("E1")
    url = f"/api/reservations/slots/{slot}/type"
    assert client.put(url, json={"slot_type": "ev_charging"}, headers=driver).status_code == 403
    assert client.put(url, json={"slot_type": "rocket"}, headers=operator).status_code == 400
    assert client.put("/api/reservations/slots/9999/type", json={"slot_type": "standard"},
                      headers=operator).status_code == 404

    r = client.put(url, json={"slot_type": "ev_charging"}, headers=operator)
    assert r.status_code == 200
    assert r.json()["hourly_rate"] == 5.00
    assert book(client, slot, duration_hours=3).json()["total_price"] == pytest.approx(15.00)
