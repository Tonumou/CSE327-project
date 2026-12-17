# API tests for reservations and the 15-minute grace period
# (reservation_backend.py, Feature 3): book, check in with PIN, cancel,
# check out, auto-expire and auto-complete.
import datetime

import pytest

import reservation_backend as rb
from conftest import ago, book, notifications_of, run_job, slot_status, sql


def test_booking_needs_login(client, make_slot):
    r = client.post("/api/reservations", json={"slot_id": make_slot("A1"), "driver_name": "X",
                                               "driver_email": "x@test.com", "license_plate": "X1"})
    assert r.status_code == 401


def test_booking_a_free_slot(client, driver, make_slot):
    slot = make_slot("A1")
    before = datetime.datetime.now()
    r = book(client, driver, slot)
    assert r.status_code == 200
    ticket = r.json()
    assert ticket["slot_code"] == "A1"
    assert len(ticket["checkin_pin"]) == 4
    assert ticket["total_price"] == pytest.approx(5.00)  # 2 h x $2.50
    deadline = datetime.datetime.fromisoformat(ticket["grace_deadline"])
    assert datetime.timedelta(minutes=14) < deadline - before <= datetime.timedelta(minutes=15, seconds=5)
    assert slot_status(client, slot) == "reserved"

    saved = client.get(f"/api/reservations/{ticket['id']}", headers=driver).json()
    assert saved["status"] == "pending"
    assert saved["license_plate"] == "DHAKA-METRO 11-2233"
    assert "checkin_pin" not in saved


@pytest.mark.parametrize("status", ["occupied", "reserved"])
def test_cannot_book_a_slot_that_is_not_free(client, driver, make_slot, status):
    r = book(client, driver, make_slot("A1", status))
    assert r.status_code == 400
    assert "not free" in r.json()["detail"]


def test_cannot_book_missing_slot_or_bad_input(client, driver, make_slot):
    assert book(client, driver, 9999).status_code == 404
    slot = make_slot("A1")
    assert book(client, driver, slot, duration_hours=0).status_code == 422
    assert book(client, driver, slot, duration_hours=25).status_code == 422
    assert book(client, driver, slot, license_plate="").status_code == 422
    assert book(client, driver, slot, charging_minutes=5).status_code == 422


def test_one_open_booking_per_driver(client, driver, make_slot):
    assert book(client, driver, make_slot("A1")).status_code == 200
    r = book(client, driver, make_slot("A2"))
    assert r.status_code == 400
    assert "already have a booking" in r.json()["detail"]


def test_second_driver_cannot_take_a_reserved_slot(client, driver, driver2, make_slot):
    slot = make_slot("A1")
    assert book(client, driver, slot).status_code == 200
    assert book(client, driver2, slot).status_code == 400


def test_only_owner_or_operator_can_see_and_change_a_booking(client, operator, driver, driver2, make_slot):
    ticket = book(client, driver, make_slot("A1")).json()
    url = f"/api/reservations/{ticket['id']}"
    assert client.get(url, headers=driver2).status_code == 403
    assert client.post(url + "/cancel", headers=driver2).status_code == 403
    assert client.post(url + "/checkin", headers=driver2, json={"checkin_pin": ticket["checkin_pin"]}).status_code == 403
    assert client.get(url, headers=operator).status_code == 200
    assert client.get("/api/reservations/9999", headers=driver).status_code == 404


def test_checkin_with_wrong_then_right_pin(client, driver, make_slot):
    slot = make_slot("A1")
    ticket = book(client, driver, slot).json()
    url = f"/api/reservations/{ticket['id']}"
    wrong = "0000" if ticket["checkin_pin"] != "0000" else "1111"

    r = client.post(url + "/checkin", headers=driver, json={"checkin_pin": wrong})
    assert r.status_code == 400
    assert client.get(url, headers=driver).json()["status"] == "pending"

    r = client.post(url + "/checkin", headers=driver, json={"checkin_pin": ticket["checkin_pin"]})
    assert r.status_code == 200
    saved = client.get(url, headers=driver).json()
    assert saved["status"] == "active"
    assert saved["checked_in_at"] is not None
    # booked time starts at check-in: 2 hours from now
    end = datetime.datetime.fromisoformat(saved["end_time"])
    assert abs((end - datetime.datetime.now()) - datetime.timedelta(hours=2)) < datetime.timedelta(seconds=10)
    assert slot_status(client, slot) == "occupied"

    again = client.post(url + "/checkin", headers=driver, json={"checkin_pin": ticket["checkin_pin"]})
    assert again.status_code == 400


def test_checkin_after_grace_period_is_refused(client, driver, make_slot):
    ticket = book(client, driver, make_slot("A1")).json()
    sql("UPDATE reservations SET grace_deadline = %s WHERE id = %s", (ago(minutes=1), ticket["id"]))
    r = client.post(f"/api/reservations/{ticket['id']}/checkin", headers=driver,
                    json={"checkin_pin": ticket["checkin_pin"]})
    assert r.status_code == 400
    assert "grace period is over" in r.json()["detail"]


def test_cancel_frees_the_slot(client, driver, make_slot):
    slot = make_slot("A1")
    ticket = book(client, driver, slot).json()
    url = f"/api/reservations/{ticket['id']}"
    assert client.post(url + "/cancel", headers=driver).status_code == 200
    assert client.get(url, headers=driver).json()["status"] == "cancelled"
    assert slot_status(client, slot) == "free"
    assert client.post(url + "/cancel", headers=driver).status_code == 400
    assert client.post("/api/reservations/9999/cancel", headers=driver).status_code == 404
    # after cancelling, the driver may book again
    assert book(client, driver, slot).status_code == 200


def test_checked_in_booking_cannot_be_cancelled_only_checked_out(client, driver, make_slot):
    slot = make_slot("A1")
    ticket = book(client, driver, slot).json()
    url = f"/api/reservations/{ticket['id']}"
    assert client.post(url + "/checkout", headers=driver).status_code == 400  # not checked in yet
    client.post(url + "/checkin", headers=driver, json={"checkin_pin": ticket["checkin_pin"]})

    r = client.post(url + "/cancel", headers=driver)
    assert r.status_code == 400
    assert "check-out" in r.json()["detail"]

    r = client.post(url + "/checkout", headers=driver)
    assert r.status_code == 200
    assert r.json()["status"] == "completed" and r.json()["idle_fee"] == 0
    saved = client.get(url, headers=driver).json()
    assert saved["status"] == "completed" and saved["checked_out_at"] is not None
    assert slot_status(client, slot) == "free"


def test_mine_shows_pin_only_for_open_bookings(client, driver, make_slot):
    old = book(client, driver, make_slot("A1")).json()
    client.post(f"/api/reservations/{old['id']}/cancel", headers=driver)
    new = book(client, driver, make_slot("A2")).json()
    mine = client.get("/api/reservations/mine", headers=driver).json()
    assert [r["id"] for r in mine] == [new["id"], old["id"]]  # newest first
    assert mine[0]["checkin_pin"] == new["checkin_pin"]
    assert "checkin_pin" not in mine[1]


def test_active_list_is_for_the_operator_only(client, operator, driver, driver2, make_slot):
    a = book(client, driver, make_slot("A1")).json()
    b = book(client, driver2, make_slot("A2")).json()
    client.post(f"/api/reservations/{b['id']}/cancel", headers=driver2)
    assert client.get("/api/reservations/active", headers=driver).status_code == 403
    active = client.get("/api/reservations/active", headers=operator).json()
    assert [r["id"] for r in active] == [a["id"]]
    assert "checkin_pin" not in active[0]


def test_grace_worker_expires_late_bookings_only(client, driver, driver2, make_slot):
    late_slot, fresh_slot = make_slot("A1"), make_slot("A2")
    late = book(client, driver, late_slot).json()
    fresh = book(client, driver2, fresh_slot).json()
    sql("UPDATE reservations SET grace_deadline = %s WHERE id = %s", (ago(minutes=1), late["id"]))

    rb.GracePeriodWorker().run_once()

    assert client.get(f"/api/reservations/{late['id']}", headers=driver).json()["status"] == "expired"
    assert client.get(f"/api/reservations/{fresh['id']}", headers=driver2).json()["status"] == "pending"
    assert slot_status(client, late_slot) == "free"
    assert slot_status(client, fresh_slot) == "reserved"
    kinds = [n["kind"] for n in notifications_of(client, driver)]
    assert kinds == ["booking_expired"]
    assert notifications_of(client, driver2) == []


def test_session_ends_by_itself_when_time_is_over_and_car_has_left(client, driver, driver2, make_slot):
    gone, still_there = make_slot("A1"), make_slot("A2")
    tickets = []
    for headers, slot in ((driver, gone), (driver2, still_there)):
        t = book(client, headers, slot).json()
        client.post(f"/api/reservations/{t['id']}/checkin", headers=headers, json={"checkin_pin": t["checkin_pin"]})
        sql("UPDATE reservations SET end_time = %s WHERE id = %s", (ago(minutes=5), t["id"]))
        tickets.append(t)
    sql("UPDATE slots SET status = 'free' WHERE id = %s", (gone,))  # camera: car has left

    run_job(rb.complete_finished_sessions)

    assert client.get(f"/api/reservations/{tickets[0]['id']}", headers=driver).json()["status"] == "completed"
    assert client.get(f"/api/reservations/{tickets[1]['id']}", headers=driver2).json()["status"] == "active"
    assert [n["kind"] for n in notifications_of(client, driver)] == ["session_completed"]


def test_one_failing_worker_job_does_not_stop_the_others(client, driver, make_slot):
    worker = rb.GracePeriodWorker()
    ran = []

    def broken(cur):
        raise RuntimeError("boom")

    worker.jobs = [broken, lambda cur: ran.append(True)]
    worker.run_once()
    assert ran == [True]


def test_operator_changes_slot_type_and_price(client, operator, driver, make_slot):
    slot = make_slot("H1")
    url = f"/api/reservations/slots/{slot}/type"
    assert client.put(url, json={"slot_type": "handicapped"}, headers=driver).status_code == 403
    assert client.put(url, json={"slot_type": "rocket"}, headers=operator).status_code == 400
    assert client.put("/api/reservations/slots/9999/type", json={"slot_type": "standard"},
                      headers=operator).status_code == 404

    r = client.put(url, json={"slot_type": "ev_charging"}, headers=operator)
    assert r.status_code == 200
    assert r.json()["hourly_rate"] == 5.00
    s = next(s for s in client.get("/api/slots").json() if s["id"] == slot)
    assert s["slot_type"] == "ev_charging"
