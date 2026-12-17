# Unit tests for small helper functions: password hashing (auth.py),
# corner sorting (main.py) and reservation codes / PINs (reservation_backend.py).
import datetime
import decimal
import re

import pytest

import auth
import reservation_backend as rb
from main import sort_corners


# ---------- passwords ----------

def test_hash_is_not_the_plain_password():
    stored = auth.hash_password("secret123")
    assert "secret123" not in stored
    assert stored.startswith(f"pbkdf2${auth.HASH_ROUNDS}$")


def test_same_password_gives_different_hashes():
    assert auth.hash_password("secret123") != auth.hash_password("secret123")


def test_check_password_right_and_wrong():
    stored = auth.hash_password("secret123")
    assert auth.check_password("secret123", stored)
    assert not auth.check_password("Secret123", stored)
    assert not auth.check_password("", stored)


def test_google_only_account_has_no_password():
    assert not auth.check_password("anything", None)
    assert not auth.check_password("anything", "")


@pytest.mark.parametrize("email, ok", [
    ("nafees@gmail.com", True),
    ("a.b@north.edu.bd", True),
    ("no-at-sign.com", False),
    ("two@@signs.com", False),
    ("space in@mail.com", False),
    ("missing@dot", False),
])
def test_email_pattern(email, ok):
    assert bool(auth.EMAIL_PATTERN.match(email)) == ok


def test_public_user_hides_password_hash_and_shows_login_kind():
    user = {"id": 1, "full_name": "A B", "email": "a@b.com", "role": "driver",
            "password_hash": "x", "google_id": None}
    out = auth.public_user(user)
    assert "password_hash" not in out
    assert out["has_password"] is True and out["google"] is False
    google_user = {**user, "password_hash": None, "google_id": "123"}
    out = auth.public_user(google_user)
    assert out["has_password"] is False and out["google"] is True


# ---------- slot corners ----------

def test_sort_corners_makes_a_shape_that_does_not_cross():
    clicked = [[0, 0], [100, 100], [100, 0], [0, 100]]  # clicked in a "Z" order
    ordered = sort_corners(clicked)
    assert sorted(map(tuple, ordered)) == sorted(map(tuple, clicked))
    # neighbours in a proper rectangle share an x or a y value
    for a, b in zip(ordered, ordered[1:] + ordered[:1]):
        assert a[0] == b[0] or a[1] == b[1]


# ---------- reservation codes ----------

def test_reservation_code_format():
    for _ in range(50):
        assert re.fullmatch(r"RES-[A-Z]{3}\d{4}", rb.generate_reservation_code())


def test_pin_is_four_digits():
    for _ in range(50):
        assert re.fullmatch(r"\d{4}", rb.generate_pin())


def test_public_reservation_hides_pin_and_formats_values():
    row = {"id": 1, "checkin_pin": "1234", "start_time": datetime.datetime(2026, 12, 17, 9, 30),
           "checked_in_at": None, "total_price": decimal.Decimal("2.50")}
    out = rb._public(row)
    assert "checkin_pin" not in out
    assert out["start_time"] == "2026-12-17T09:30:00"
    assert out["checked_in_at"] is None
    assert out["total_price"] == 2.5 and isinstance(out["total_price"], float)


def test_public_reservation_shows_pin_only_to_owner():
    assert rb._public({"id": 1, "checkin_pin": "1234"}, show_pin=True)["checkin_pin"] == "1234"


@pytest.mark.parametrize("res, minutes", [
    ({"charging_minutes": None, "duration_hours": 2}, 120),
    ({"charging_minutes": 45, "duration_hours": 1}, 45),
])
def test_booked_minutes(res, minutes):
    assert rb.booked_minutes(res) == minutes
