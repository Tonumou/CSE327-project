# API tests for the waitlist for a full car park (waitlist.py, Feature 3).
from conftest import ago, book, headers_of, notifications_of, register, run_job, sql
from waitlist import assign_waitlist

JOIN = {"slot_type": "standard", "driver_name": "Test Driver", "driver_email": "driver@test.com",
        "license_plate": "dha-1234", "duration_hours": 1}


def join(client, headers, **changes):
    return client.post("/api/waitlist", headers=headers, json={**JOIN, **changes})


def free_up(slot_id):
    """The camera sees the space empty again."""
    sql("UPDATE slots SET status = 'free' WHERE id = %s", (slot_id,))


def test_join_when_full_gives_a_place_in_the_queue(client, driver, driver2, make_slot):
    make_slot("A1", "occupied")
    r = join(client, driver)
    assert r.status_code == 200
    assert r.json()["position"] == 1 and r.json()["entry"]["license_plate"] == "DHA-1234"
    assert join(client, driver2).json()["position"] == 2
    me = client.get("/api/waitlist/me", headers=driver2).json()
    assert me["position"] == 2 and me["queue"]["standard"] == 2


def test_join_when_a_space_is_free_books_it_straight_away(client, driver, make_slot):
    make_slot("A1")
    r = join(client, driver).json()
    assert r["entry"] is None
    assert "booked for you" in r["message"]
    mine = client.get("/api/reservations/mine", headers=driver).json()
    assert mine[0]["status"] == "pending" and mine[0]["slot_code"] == "A1"


def test_cannot_join_twice_or_with_an_open_booking(client, driver, driver2, make_slot):
    make_slot("A1", "occupied")
    join(client, driver)
    assert join(client, driver).status_code == 400
    # (an accessible space: a free standard one would go to the driver in the queue)
    assert book(client, driver2, make_slot("H1", slot_type="handicapped")).status_code == 200
    r = join(client, driver2)
    assert r.status_code == 400 and "already have a booking" in r.json()["detail"]


def test_first_in_line_gets_the_freed_space_and_a_notification(client, driver, driver2, make_slot):
    slot = make_slot("A1", "occupied")
    join(client, driver)
    join(client, driver2)
    free_up(slot)
    run_job(assign_waitlist)

    mine = client.get("/api/reservations/mine", headers=driver).json()
    assert len(mine) == 1 and mine[0]["slot_code"] == "A1"
    note = notifications_of(client, driver)[0]
    assert note["kind"] == "waitlist_assigned"
    assert mine[0]["checkin_pin"] in note["message"]  # the PIN comes with the message
    assert client.get("/api/waitlist/me", headers=driver).json()["entry"] is None
    # the second driver is now first in line
    assert client.get("/api/waitlist/me", headers=driver2).json()["position"] == 1


def test_queue_is_per_slot_type(client, driver, driver2, make_slot):
    make_slot("A1", "occupied")
    ev = make_slot("E1", "occupied", slot_type="ev_charging")
    join(client, driver)                                                  # standard
    join(client, driver2, slot_type="ev_charging", charging_minutes=60)  # EV
    free_up(ev)
    run_job(assign_waitlist)
    assert client.get("/api/reservations/mine", headers=driver).json() == []
    ticket = client.get("/api/reservations/mine", headers=driver2).json()[0]
    assert ticket["slot_code"] == "E1"
    assert ticket["charging_minutes"] == 60 and ticket["total_price"] == 5.00


def test_drivers_in_the_queue_come_before_direct_bookings(client, driver, make_slot):
    slot = make_slot("A1", "occupied")
    join(client, driver)
    free_up(slot)  # the worker has not run yet
    outsider = headers_of(register(client, "Outsider", "outsider@test.com"))
    r = book(client, outsider, slot)
    assert r.status_code == 409
    assert "waitlist" in r.json()["detail"]


def test_booking_directly_takes_the_driver_off_the_waitlist(client, driver, make_slot):
    make_slot("A1", "occupied")
    join(client, driver, slot_type="handicapped")
    assert book(client, driver, make_slot("A2")).status_code == 200
    assert client.get("/api/waitlist/me", headers=driver).json()["entry"] is None


def test_leave_the_waitlist(client, driver, make_slot):
    make_slot("A1", "occupied")
    join(client, driver)
    assert client.post("/api/waitlist/leave", headers=driver).status_code == 200
    assert client.get("/api/waitlist/me", headers=driver).json()["entry"] is None
    assert client.post("/api/waitlist/leave", headers=driver).status_code == 404


def test_waiting_time_runs_out(client, driver, make_slot):
    make_slot("A1", "occupied")
    join(client, driver, wait_minutes=15)
    sql("UPDATE waitlist SET expires_at = %s", (ago(minutes=1),))
    run_job(assign_waitlist)
    assert sql("SELECT status FROM waitlist")[0]["status"] == "timed_out"
    assert notifications_of(client, driver)[0]["kind"] == "waitlist_timeout"


def test_bad_waitlist_input(client, driver):
    assert join(client, driver, slot_type="rocket").status_code == 422
    assert join(client, driver, wait_minutes=5).status_code == 422
    assert join(client, driver, wait_minutes=500).status_code == 422
    assert client.post("/api/waitlist", json=JOIN).status_code == 401
