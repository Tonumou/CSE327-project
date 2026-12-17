# Software Testing - Smart Parking

Automated tests for the backend, written with **pytest** and FastAPI's
**TestClient**. They are in `backend/tests/`.

## How to run

1. Start **MySQL** in the XAMPP Control Panel.
2. In cmd:

```
cd C:\xampp\htdocs\smart-parking\backend
venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest
```

The API tests use a separate database, `smart_parking_test`. It is
created at the start and dropped at the end, and every table is emptied
before each test, so the tests do not depend on each other and never
touch the real `smart_parking` data. If MySQL is not running, the API
tests are skipped and the unit tests still run.

The TestClient is not started as a context manager, so the camera
detector and the grace-period thread do **not** start during tests. The
grace-period check is called directly in its own test instead.

## What is tested

| File | Type | What it checks |
|---|---|---|
| `test_detector_unit.py` | Unit | Slot shapes (rectangle and tilted), how much of a slot a car covers, the 30 % occupied rule, the contrast check for empty ground vs. a car |
| `test_helpers_unit.py` | Unit | Password hashing (salted, never plain text), email check, corner sorting for tilted slots, reservation code and PIN format, PIN hidden in API output |
| `test_auth_api.py` | API | First account becomes operator, input checks, duplicate email, login with right/wrong password, session token, logout, profile name, password change logs out other devices |
| `test_slots_api.py` | API | Only the operator can change slots or the camera source, rectangle and tilted slots, too-small / duplicate slots, delete, upload file type check, detection logs order |
| `test_reservations_api.py` | API | Booking a free slot (price, PIN, 15-minute deadline), slot not free, bad input, double booking, wrong and right PIN at check-in, cancel, active list, grace-period expiry, slot type and EV price |

## Link to the SRS requirements

| SRS requirement | Tests |
|---|---|
| REQ-1.1 to 1.4 (register, unique email, first user is operator, login) | `test_auth_api.py` |
| REQ-1.8 (session token, logout) | `test_me_needs_a_valid_token`, `test_logout_ends_the_session` |
| REQ-1.9 (operator-only actions) | `test_slot_changes_need_operator`, `test_operator_changes_slot_type_and_price` |
| REQ-1.10 (profile and password) | `test_update_profile_name`, `test_change_password_logs_out_other_devices` |
| REQ-2.5, 2.6 (30 % overlap, contrast check) | `test_detector_unit.py` |
| REQ-3.1 to 3.3, 3.5, 3.6 (slot set-up) | `test_slots_api.py`, `test_operator_changes_slot_type_and_price` |
| REQ-4.1, 4.4, 4.5 (booking, PIN, deadline, price) | `test_booking_a_free_slot` |
| REQ-4.3 (no double booking) | `test_second_driver_cannot_take_a_reserved_slot`, `test_cannot_book_a_slot_that_is_not_free` |
| REQ-4.6 (PIN not shown in lists) | `test_active_list_shows_only_open_bookings`, `test_public_reservation_hides_pin_and_formats_dates` |
| REQ-4.7 (check-in with PIN) | `test_checkin_with_wrong_then_right_pin` |
| REQ-4.8 (cancel) | `test_cancel_frees_the_slot` |
| REQ-4.9 (auto-expire after 15 minutes) | `test_grace_worker_expires_late_bookings_only` |
| SEC-1 (hashed passwords) | `test_hash_is_not_the_plain_password`, `test_same_password_gives_different_hashes` |

## Result

Last run: 17 Dec 2026, Windows 11, Python 3.12.9, MariaDB from XAMPP.

```
tests\test_auth_api.py ........              8 passed
tests\test_detector_unit.py ..........       10 passed
tests\test_helpers_unit.py ..............    14 passed
tests\test_reservations_api.py ..........    10 passed
tests\test_slots_api.py ........             8 passed
50 passed in 12.79s
```

## Not covered yet

- Running YOLO on real pictures (needs the model file and sample photos; checked by hand on the Slot Setup page).
- The React website (checked by hand in the browser).
