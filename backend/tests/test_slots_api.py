# API tests for slot set-up and the dashboard endpoints (main.py).
# Only the operator may change slots; drivers and visitors may only read.
from conftest import book, slot_status, sql


def test_home_and_status(client):
    assert client.get("/").status_code == 200
    status = client.get("/api/status").json()
    for key in ("total_slots", "free_slots", "occupied_slots", "source", "ai_running"):
        assert key in status


def test_slot_changes_need_operator(client, driver):
    body = {"slot_code": "A1", "x1": 0, "y1": 0, "x2": 50, "y2": 50}
    assert client.post("/api/slots", json=body).status_code == 401
    assert client.post("/api/slots", json=body, headers=driver).status_code == 403
    assert client.delete("/api/slots", headers=driver).status_code == 403
    assert client.post("/api/source", json={"source": "0"}, headers=driver).status_code == 403


def test_operator_creates_rectangle_slot(client, operator):
    # corners given "backwards" are put in order by the server
    r = client.post("/api/slots", headers=operator,
                    json={"slot_code": " A1 ", "x1": 120, "y1": 90, "x2": 20, "y2": 10})
    assert r.status_code == 200
    slots = client.get("/api/slots").json()
    assert len(slots) == 1
    s = slots[0]
    assert (s["slot_code"], s["x1"], s["y1"], s["x2"], s["y2"]) == ("A1", 20, 10, 120, 90)
    assert s["status"] == "free"


def test_operator_creates_tilted_slot(client, operator):
    corners = [[0, 0], [100, 100], [100, 0], [0, 100]]
    r = client.post("/api/slots", headers=operator,
                    json={"slot_code": "T1", "x1": 0, "y1": 0, "x2": 0, "y2": 0, "points": corners})
    assert r.status_code == 200
    s = client.get("/api/slots").json()[0]
    assert len(s["points"]) == 4
    assert (s["x1"], s["y1"], s["x2"], s["y2"]) == (0, 0, 100, 100)


def test_bad_slots_are_rejected(client, operator):
    small = {"slot_code": "S", "x1": 0, "y1": 0, "x2": 5, "y2": 5}
    three = {"slot_code": "S", "x1": 0, "y1": 0, "x2": 0, "y2": 0, "points": [[0, 0], [50, 0], [50, 50]]}
    assert client.post("/api/slots", json=small, headers=operator).status_code == 400
    assert client.post("/api/slots", json=three, headers=operator).status_code == 400

    good = {"slot_code": "B1", "x1": 0, "y1": 0, "x2": 50, "y2": 50}
    assert client.post("/api/slots", json=good, headers=operator).status_code == 200
    dup = client.post("/api/slots", json=good, headers=operator)
    assert dup.status_code == 400
    assert "already exists" in dup.json()["detail"]


def test_delete_one_and_all_slots(client, operator, make_slot):
    a = make_slot("A1")
    make_slot("A2")
    make_slot("A3")
    assert client.delete(f"/api/slots/{a}", headers=operator).status_code == 200
    assert [s["slot_code"] for s in client.get("/api/slots").json()] == ["A2", "A3"]
    assert client.delete("/api/slots", headers=operator).status_code == 200
    assert client.get("/api/slots").json() == []


def test_upload_rejects_non_media_files(client, operator):
    r = client.post("/api/source/upload", headers=operator,
                    files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 400


def test_logs_are_newest_first(client, db):
    db.add_log(10, 7, 3, 3, 0)
    db.add_log(10, 5, 5, 6, 1)
    logs = client.get("/api/logs?limit=5").json()
    assert [log["free_slots"] for log in logs] == [5, 7]


def test_slot_held_by_a_booking_is_shown_as_reserved(client, driver, make_slot):
    """The camera may still say 'free', but an open booking holds the space."""
    slot = make_slot("A1")
    assert book(client, driver, slot).status_code == 200
    sql("UPDATE slots SET status = 'free' WHERE id = %s", (slot,))  # camera: looks empty
    assert slot_status(client, slot) == "reserved"


def test_logs_limit(client, db):
    for i in range(5):
        db.add_log(10, i, 10 - i, 10 - i, 0)
    assert len(client.get("/api/logs?limit=3").json()) == 3

