# API tests for abandoned vehicle detection (abandoned_vehicle.py, Feature 2).
import pytest

import abandoned_vehicle as av
from conftest import ago, notifications_of, run_job, sql


def parked_for(slot_id, **delta):
    """Pretend the car in this slot arrived some time ago."""
    sql("UPDATE slots SET updated_at = %s WHERE id = %s", (ago(**delta), slot_id))


def flagged(slot_id):
    return sql("SELECT flagged_abandoned FROM slots WHERE id = %s", (slot_id,))[0]["flagged_abandoned"]


def test_normal_stay_is_not_flagged(client, operator, make_slot):
    slot = make_slot("A1", "occupied")
    parked_for(slot, hours=3)  # z = (180 - 120) / 60 = 1.0
    run_job(av.check_abandoned)
    assert flagged(slot) == 0
    assert notifications_of(client, operator) == []


def test_very_long_stay_is_flagged_once(client, operator, driver, make_slot):
    slot = make_slot("A1", "occupied")
    parked_for(slot, hours=10)  # z = (600 - 120) / 60 = 8.0
    run_job(av.check_abandoned)
    run_job(av.check_abandoned)
    assert flagged(slot) == 1
    notes = notifications_of(client, operator)
    assert [n["kind"] for n in notes] == ["abandoned_vehicle"]  # told once, not every round
    assert "A1" in notes[0]["title"]
    assert notifications_of(client, driver) == []  # only operators are told


def test_free_slot_is_reset_and_never_flagged(client, operator, make_slot):
    slot = make_slot("A1", "occupied")
    parked_for(slot, hours=10)
    run_job(av.check_abandoned)
    sql("UPDATE slots SET status = 'free' WHERE id = %s", (slot,))
    parked_for(slot, hours=10)
    run_job(av.check_abandoned)
    assert flagged(slot) == 0


def test_ev_chargers_use_their_own_normal_stay(client, operator, make_slot):
    standard = make_slot("A1", "occupied")
    ev = make_slot("E1", "occupied", slot_type="ev_charging")
    for slot in (standard, ev):
        parked_for(slot, hours=4)  # standard z = 2.0, EV z = (240 - 90) / 45 = 3.3
    run_job(av.check_abandoned)
    assert flagged(standard) == 0
    assert flagged(ev) == 1


def test_stats_fall_back_to_defaults_without_history(client, db):
    conn = db.get_connection()
    with conn.cursor() as cur:
        assert av.slot_type_stats(cur) == av.DEFAULT_STATS
    conn.close()


def test_stats_are_learned_from_completed_bookings(client, db, make_slot):
    slot = make_slot("A1")
    for i in range(av.MIN_SAMPLES):  # stays of 10, 20, ..., 100 minutes
        sql("""INSERT INTO reservations (reservation_code, slot_id, driver_name, driver_email, license_plate,
                   start_time, end_time, status, grace_deadline, checkin_pin, checked_in_at, checked_out_at)
               VALUES (%s, %s, 'D', 'd@test.com', 'P', NOW(), NOW(), 'completed', NOW(), '1234',
                   NOW() - INTERVAL %s MINUTE, NOW())""", (f"RES-T{i:02d}", slot, (i + 1) * 10))
    conn = db.get_connection()
    with conn.cursor() as cur:
        stats = av.slot_type_stats(cur)
    conn.close()
    mean, std = stats["standard"]
    assert mean == pytest.approx(55, abs=0.5)
    assert std == pytest.approx(28.7, abs=0.5)
    assert stats["ev_charging"] == av.DEFAULT_STATS["ev_charging"]  # no EV history yet


def test_flag_list_is_for_the_operator_only(client, operator, driver, make_slot):
    assert client.get("/api/abandoned/flags", headers=driver).status_code == 403
    assert client.get("/api/abandoned/flags").status_code == 401
    r = client.get("/api/abandoned/flags", headers=operator).json()
    assert r == {"flags": [], "threshold": av.Z_THRESHOLD}


@pytest.mark.xfail(strict=True, reason="DEFECT-1: setting flagged_abandoned = 1 also resets slots.updated_at "
                                       "(ON UPDATE CURRENT_TIMESTAMP), so the parking time is lost")
def test_flag_list_shows_how_long_the_car_has_been_parked(client, operator, make_slot):
    slot = make_slot("A1", "occupied")
    parked_for(slot, hours=10)
    run_job(av.check_abandoned)
    flags = client.get("/api/abandoned/flags", headers=operator).json()["flags"]
    assert len(flags) == 1
    assert flags[0]["minutes_occupied"] == pytest.approx(600, abs=2)
    assert flags[0]["z_score"] > av.Z_THRESHOLD
