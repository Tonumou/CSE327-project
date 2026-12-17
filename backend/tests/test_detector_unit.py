# Unit tests for the geometry helpers the AI detector uses to decide
# if a slot is free or occupied (detector.py). No camera or YOLO needed.
import numpy as np
import pytest

import config
from detector import overlap_ratio, rect_polygon, slot_contrast, slot_polygon


def test_rect_polygon_gives_four_corners_clockwise():
    poly = rect_polygon(10, 20, 110, 220)
    assert poly.tolist() == [[10, 20], [110, 20], [110, 220], [10, 220]]


def test_slot_polygon_uses_rectangle_when_no_points():
    slot = {"x1": 0, "y1": 0, "x2": 50, "y2": 80, "points": None}
    assert slot_polygon(slot).tolist() == [[0, 0], [50, 0], [50, 80], [0, 80]]


def test_slot_polygon_uses_points_for_tilted_slot():
    corners = [[10, 0], [60, 10], [50, 90], [0, 80]]
    slot = {"x1": 0, "y1": 0, "x2": 60, "y2": 90, "points": corners}
    assert slot_polygon(slot).tolist() == corners


def test_overlap_full_when_car_covers_slot():
    slot = rect_polygon(0, 0, 100, 100)
    car = rect_polygon(-10, -10, 110, 110)
    assert overlap_ratio(slot, car) == pytest.approx(1.0)


def test_overlap_zero_when_car_is_elsewhere():
    slot = rect_polygon(0, 0, 100, 100)
    car = rect_polygon(200, 200, 300, 300)
    assert overlap_ratio(slot, car) == pytest.approx(0.0)


def test_overlap_half_when_car_covers_half():
    slot = rect_polygon(0, 0, 100, 100)
    car = rect_polygon(50, 0, 150, 100)
    assert overlap_ratio(slot, car) == pytest.approx(0.5)


def test_overlap_zero_for_slot_without_area():
    slot = rect_polygon(0, 0, 0, 0)
    car = rect_polygon(0, 0, 10, 10)
    assert overlap_ratio(slot, car) == 0.0


def test_threshold_decides_occupied():
    """A car covering 25 % is not enough, 35 % is (OCCUPIED_OVERLAP = 0.30)."""
    slot = rect_polygon(0, 0, 100, 100)
    small = overlap_ratio(slot, rect_polygon(75, 0, 200, 100))
    big = overlap_ratio(slot, rect_polygon(65, 0, 200, 100))
    assert small < config.OCCUPIED_OVERLAP <= big


def test_empty_ground_has_lower_contrast_than_a_car():
    gray = np.full((200, 200), 120, dtype=np.uint8)  # even grey asphalt
    gray[20:80, 120:180] = 30                         # dark car body
    gray[35:65, 135:165] = 220                        # bright windscreen
    empty = slot_contrast(gray, rect_polygon(0, 0, 100, 100))
    car = slot_contrast(gray, rect_polygon(100, 0, 200, 100))
    assert empty < 1
    assert car > empty * config.VISUAL_FACTOR


def test_contrast_outside_picture_is_zero():
    gray = np.zeros((50, 50), dtype=np.uint8)
    assert slot_contrast(gray, rect_polygon(500, 500, 600, 600)) == 0.0
