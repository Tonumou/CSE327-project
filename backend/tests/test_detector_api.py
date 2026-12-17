# Tests for live slot counting (detector.py, Feature 1) on synthetic pictures.
# YOLO is replaced by a fake that "sees" the car boxes the test gives it, so the
# real decision logic (overlap rule, contrast check, reserved slots, counts,
# history log, auto slot creation) runs without a camera or the model file.
import cv2
import numpy as np
import pytest

import detector as det
from auto_slots import find_painted_spaces
from conftest import sql

GREY = 120


def picture(w=400, h=300):
    return np.full((h, w, 3), GREY, dtype=np.uint8)


def fake_yolo(d, monkeypatch, cars):
    """Make detector d 'see' exactly these car polygons."""
    monkeypatch.setattr(d, "detect_vehicles", lambda frame, size: [(c, 0.9) for c in cars])
    d.image_size = 640


@pytest.fixture
def three_slots(db):
    return [db.add_slot(code, x, 0, x + 100, 200) for code, x in (("A1", 0), ("A2", 120), ("A3", 240))]


def statuses():
    return {r["slot_code"]: r["status"] for r in sql("SELECT slot_code, status FROM slots")}


def test_car_on_a_slot_makes_it_occupied(client, monkeypatch, three_slots):
    d = det.SlotDetector()
    fake_yolo(d, monkeypatch, [det.rect_polygon(10, 10, 90, 190)])
    d.process_frame(picture())
    assert statuses() == {"A1": "occupied", "A2": "free", "A3": "free"}
    assert d.stats["free_slots"] == 2 and d.stats["occupied_slots"] == 1
    assert d.stats["cars_detected"] == 1 and d.stats["cars_outside_slots"] == 0
    assert d.annotated_jpeg[:2] == b"\xff\xd8"  # a JPEG picture was made
    assert (d.frame_width, d.frame_height) == (400, 300)


def test_car_outside_every_slot_is_counted_as_anomaly(client, monkeypatch, three_slots):
    d = det.SlotDetector()
    fake_yolo(d, monkeypatch, [det.rect_polygon(350, 220, 399, 299)])
    d.process_frame(picture())
    assert d.stats["cars_outside_slots"] == 1
    assert d.stats["free_slots"] == 3


def test_car_leaving_frees_the_slot(client, monkeypatch, three_slots):
    d = det.SlotDetector()
    fake_yolo(d, monkeypatch, [det.rect_polygon(10, 10, 90, 190)])
    d.process_frame(picture())
    fake_yolo(d, monkeypatch, [])
    d.process_frame(picture())
    assert statuses()["A1"] == "free"


def test_reserved_slot_stays_reserved_while_empty(client, monkeypatch, three_slots):
    sql("UPDATE slots SET status = 'reserved' WHERE slot_code = 'A2'")
    d = det.SlotDetector()
    fake_yolo(d, monkeypatch, [])
    d.process_frame(picture())
    assert statuses()["A2"] == "reserved"
    assert d.stats["reserved_slots"] == 1 and d.stats["free_slots"] == 2
    # the booked driver arrives: the camera sees the car
    fake_yolo(d, monkeypatch, [det.rect_polygon(130, 10, 210, 190)])
    d.process_frame(picture())
    assert statuses()["A2"] == "occupied"


def test_visual_check_catches_a_car_yolo_missed(client, monkeypatch, three_slots):
    frame = picture()
    frame[40:160, 260:320] = 30    # dark car body in A3
    frame[70:130, 270:310] = 230   # bright windscreen
    d = det.SlotDetector()
    fake_yolo(d, monkeypatch, [])   # YOLO sees nothing
    d.process_frame(frame)
    assert statuses() == {"A1": "free", "A2": "free", "A3": "occupied"}


def test_history_row_is_saved_every_log_interval(client, monkeypatch, three_slots):
    d = det.SlotDetector()
    fake_yolo(d, monkeypatch, [])
    d.process_frame(picture())
    d.process_frame(picture())  # within LOG_INTERVAL: no second row
    logs = sql("SELECT * FROM detection_logs")
    assert len(logs) == 1 and logs[0]["free_slots"] == 3


def test_dashboard_endpoints_show_the_detector_result(client, monkeypatch, three_slots):
    fake_yolo(det.detector, monkeypatch, [det.rect_polygon(10, 10, 90, 190)])
    monkeypatch.setattr(det.detector, "stats", dict(det.detector.stats))
    det.detector.process_frame(picture())
    status = client.get("/api/status").json()
    assert status["total_slots"] == 3 and status["free_slots"] == 2
    r = client.get("/api/frame")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get("/api/frame?annotated=false").status_code == 200


def test_missing_image_source_reports_an_error():
    d = det.SlotDetector()
    d.set_source("uploads/does-not-exist.jpg")
    assert d.read_frame() is None
    assert "Cannot open image" in d.error


def test_auto_slots_need_the_model(client):
    d = det.SlotDetector()
    with pytest.raises(RuntimeError, match="still loading"):
        d.auto_create_slots()


def test_auto_slots_make_one_space_per_parked_car(client, db, monkeypatch, tmp_path):
    image = tmp_path / "lot.png"
    cv2.imwrite(str(image), picture())
    d = det.SlotDetector()
    d.model = object()  # "loaded"
    d.set_source(str(image))
    cars = [det.rect_polygon(x, 50, x + 40, 130) for x in (20, 80, 140)]
    fake_yolo(d, monkeypatch, cars)
    result = d.auto_create_slots()
    assert result == {"cars": 3, "slots": 3, "free": 0}
    assert sorted(statuses()) == ["P1", "P2", "P3"]
    assert set(statuses().values()) == {"occupied"}


def test_painted_stall_lines_become_spaces():
    frame = np.full((300, 500, 3), 60, dtype=np.uint8)  # dark asphalt
    for x in (50, 130, 210, 290, 370):                  # white stall lines, 80 px apart
        cv2.line(frame, (x, 40), (x, 220), (255, 255, 255), 4)
    spaces = find_painted_spaces(frame)
    assert len(spaces) == 4
    centres = sorted(round(float(s.mean(axis=0)[0])) for s in spaces)
    assert centres == pytest.approx([90, 170, 250, 330], abs=6)


def test_uniform_picture_has_no_painted_spaces():
    assert find_painted_spaces(np.full((300, 500, 3), 60, dtype=np.uint8)) == []
