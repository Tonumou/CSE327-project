# Unit tests for the automatic parking-space finder (auto_slots.py).
# Car boxes are given by hand, so no camera or YOLO model is needed.
import numpy as np
import pytest

from auto_slots import car_geometry, find_car_spaces, remove_inner_spaces, sort_spaces, space_polygon


def car(x, y, w=40, h=80):
    """An upright car box (narrow side along the row) with its top-left corner at x, y."""
    return np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], dtype=np.float32)


def box(x1, y1, x2, y2):
    return np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)


def test_car_geometry_finds_width_length_and_row_direction():
    centre, row_dir, width, length = car_geometry(car(0, 0))
    assert centre.tolist() == [20, 40]
    assert (width, length) == (40, 80)
    assert abs(row_dir[0]) == pytest.approx(1)  # row runs left-right


def test_space_polygon_is_centred_with_the_right_size():
    poly = space_polygon(np.array([50.0, 50.0]), np.array([1.0, 0.0]), 20, 40)
    assert poly.mean(axis=0).tolist() == [50, 50]
    assert np.ptp(poly[:, 0]) == pytest.approx(20)
    assert np.ptp(poly[:, 1]) == pytest.approx(40)


def test_no_cars_means_no_spaces():
    assert find_car_spaces([]) == ([], None)


def test_every_car_gets_a_space_and_the_pitch_is_learned():
    # 3 cars in a row, 60 px from centre to centre
    cars = [car(0, 0), car(60, 0), car(120, 0)]
    spaces, hints = find_car_spaces(cars)
    centres = sorted(round(float(s.mean(axis=0)[0])) for s in spaces)
    assert centres == [20, 80, 140]
    assert hints["pitch"] == pytest.approx(60)
    assert hints["length"] == pytest.approx(80)
    # each space is 90 % of the pitch wide, so neighbours do not touch
    assert np.ptp(spaces[0][:, 0]) == pytest.approx(54)


@pytest.mark.xfail(strict=True, reason="DEFECT-2: the gap rule described at the top of auto_slots.py "
                                       "is not implemented in find_car_spaces()")
def test_a_gap_in_a_row_gets_one_more_space():
    # 4 cars in a row, 60 px apart, with one car missing in the middle
    cars = [car(0, 0), car(60, 0), car(180, 0), car(240, 0)]
    spaces, _ = find_car_spaces(cars)
    centres = sorted(round(float(s.mean(axis=0)[0])) for s in spaces)
    assert centres == pytest.approx([20, 80, 140, 200, 260], abs=3)  # 140 = the gap


def test_remove_inner_spaces_drops_duplicates_inside_bigger_ones():
    big, small, other = box(0, 0, 100, 100), box(40, 40, 60, 60), box(200, 0, 300, 100)
    kept = remove_inner_spaces([big, small, other])
    assert len(kept) == 2
    assert any(k is big for k in kept) and any(k is other for k in kept)


def test_sort_spaces_goes_row_by_row_left_to_right():
    top_right, top_left = box(200, 0, 240, 80), box(0, 0, 40, 80)
    bottom_left = box(0, 200, 40, 280)
    ordered = sort_spaces([bottom_left, top_right, top_left])
    assert [s is t for s, t in zip(ordered, [top_left, top_right, bottom_left])] == [True] * 3
    assert sort_spaces([]) == []
