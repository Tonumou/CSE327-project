# Software Testing - Smart Parking (CSE327, Group 13)

This document describes the testing phase of the project: what was
tested, how to run the tests, the results, and the defects the tests
found.

| | |
|---|---|
| **Test date** | 18 Dec 2026 |
| **Environment** | Windows 11, Python 3.12.9, pytest 9.2.0, MariaDB (XAMPP), Node.js 24 |
| **Backend result** | **146 tests: 144 passed, 2 expected failures (known defects), 0 unexpected failures** |
| **Code coverage** | **91 %** of the backend code (1374 statements) |
| **Frontend result** | Type check (TypeScript) and production build passed |
| **Defects found** | 2 (see [Defects found](#defects-found)) |

---

## 1. How to run the tests

1. Start **MySQL** in the XAMPP Control Panel.
2. In cmd:

```
cd C:\xampp\htdocs\smart-parking\backend
venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest
```

With a coverage report:

```
python -m pytest --cov=. --cov-report=term-missing
```

Frontend check (type check + build):

```
cd ..\frontend
npm install
npm run build
```

**Safe for real data.** The tests use their own database,
`smart_parking_test`. It is created at the start, every table is emptied
before each test (so tests never depend on each other), and the database
is dropped at the end. The real `smart_parking` data is never touched.
If MySQL is not running, the database tests are skipped and the unit
tests still run.

**No camera, no YOLO, no Google needed.** The camera detector and the
background worker are not started during tests. Where a test needs them:

- *YOLO* is replaced by a fake that "sees" the car boxes the test gives
  it, so the real slot-decision logic runs on synthetic pictures.
- *The background worker* jobs (grace period, waitlist, EV turnover,
  abandoned vehicles) are called directly, once, by the test.
- *Google* token checking is replaced by a fake that returns the data a
  real Google ID token carries. One test still runs the real
  `google-auth` check to prove a fake token is rejected.
- *Time* is moved by changing deadlines in the database (for example "this
  booking was made 16 minutes ago").

---

## 2. Test levels

| Level | What it means here | Files |
|---|---|---|
| **Unit** | One function on its own, no database | `test_helpers_unit.py`, `test_detector_unit.py`, `test_auto_slots_unit.py`, `test_ev_unit.py` |
| **Integration / API** | Real HTTP requests to the FastAPI app (TestClient) with a real MySQL database | `test_auth_api.py`, `test_slots_api.py`, `test_reservations_api.py`, `test_penalties_api.py`, `test_waitlist_api.py`, `test_ev_api.py`, `test_abandoned_api.py`, `test_notifications_api.py`, `test_detector_api.py` |
| **Build** | The React website compiles with no type errors | `npm run build` |

Techniques used: equivalence classes and boundary values (for example
durations 0 / 1 / 24 / 25 hours, EV stage edges at exactly 10 minutes),
positive and negative tests (right and wrong PIN, operator and driver),
state-transition testing (booking `pending → active → completed`,
`pending → cancelled`, `pending → expired`), and access-control tests
(not logged in, wrong role, someone else's booking).

---

## 3. What is tested

| File | Tests | Feature | What it checks |
|---|---:|---|---|
| `test_helpers_unit.py` | 18 | Accounts, Booking | Password hashing (salted, never plain text), Google-only accounts have no password, email check, user data hides the hash, corner sorting for tilted slots, reservation code and PIN format, PIN shown only to the owner, booked minutes |
| `test_detector_unit.py` | 10 | 1 Live counting | Slot shapes (rectangle and tilted), how much of a slot a car covers, the 30 % occupied rule, contrast check for empty ground vs. a car |
| `test_detector_api.py` | 12 | 1 Live counting | Car on a slot → occupied, car leaves → free, car outside all slots → anomaly count, booked slot stays reserved until the car arrives, contrast check catches a car YOLO missed, history row every 10 s, `/api/status` and `/api/frame`, missing image error, auto slot creation from parked cars, spaces from painted stall lines |
| `test_auto_slots_unit.py` | 7 | 1 Live counting | Car size and row direction, space shape, one space per parked car with the learned pitch, duplicate spaces removed, P1, P2, … order (row by row, left to right), **gap between cars (DEFECT-2)** |
| `test_slots_api.py` | 10 | Slot set-up | Only the operator may change slots or the camera; rectangle and tilted slots; too-small, 3-corner and duplicate slots rejected; delete; upload file type check; logs newest first and limit; a slot held by a booking shows as reserved |
| `test_auth_api.py` | 16 | Accounts, 5 Google | First account is operator; input checks; duplicate email; login (same error for unknown email and wrong password); session token; logout; profile; password change logs out other devices; **Google**: config on/off, refused when not set up, fake token rejected by the real library, first login creates account, second login reuses it, links to an existing email account, unverified email refused, Google-only account can set a password |
| `test_reservations_api.py` | 18 | 3 Booking | Login needed; booking (price, PIN, 15-minute deadline); slot not free; bad input; **one open booking per driver**; no double booking; only owner or operator can view / cancel / check in; wrong then right PIN; check-in after the grace period refused; cancel; check-out; `/mine` shows PIN only for open bookings; `/active` operator only; grace worker expires late bookings only; session ends by itself when time is over and the car has left; one failing worker job does not stop the others; slot type and tariff |
| `test_penalties_api.py` | 9 | 3 No-show | Clean record; no-show fee = 1 hour of the tariff (standard and EV); fee added to the next booking once; fee returned if that booking is cancelled; cancelling in time is free; 3 no-shows in 30 days pause booking and the waitlist; pause ends after 24 h; old no-shows outside the window do not count |
| `test_waitlist_api.py` | 10 | 3 Waitlist | Place in queue; free space booked straight away; cannot join twice or with a booking; first in line gets the freed space and a notification with the PIN; separate queue per slot type; queue comes before direct bookings (409); direct booking leaves the queue; leave; waiting time runs out; bad input |
| `test_ev_unit.py` | 12 | 4 EV | Turnover stage at every boundary, idle minutes, idle fee per minute and the $30 cap |
| `test_ev_api.py` | 10 | 4 EV | Priced by charging minutes; standard space ignores charging minutes; charging starts at check-in; one message per turnover stage (no repeats), operator told when a charger is blocked; skipped stages send only the newest message; idle fee at check-out; no fee when moved in time; charger board hides other drivers' plates (operator sees them); idle charger has no "free at" time |
| `test_abandoned_api.py` | 8 | 2 Abandoned | Normal stay not flagged; very long stay flagged and operator told **once**; flag reset when the slot is free; EV chargers use their own normal stay; default stats with no history; stats learned from completed bookings (mean / std); flag list operator only; **parking time in the flag list (DEFECT-1)** |
| `test_notifications_api.py` | 6 | Notifications | Login needed; each account sees only its own messages, newest first; mark all read; limit kept between 1 and 100; operator messages reach operators only; long text is cut, no account → skipped |
| **Total** | **146** | | |

---

## 4. Results

### Backend (pytest)

```
tests\test_abandoned_api.py .......x             7 passed, 1 xfailed
tests\test_auth_api.py ................          16 passed
tests\test_auto_slots_unit.py ....x..             6 passed, 1 xfailed
tests\test_detector_api.py ............          12 passed
tests\test_detector_unit.py ..........           10 passed
tests\test_ev_api.py ..........                  10 passed
tests\test_ev_unit.py ............               12 passed
tests\test_helpers_unit.py ..................    18 passed
tests\test_notifications_api.py ......            6 passed
tests\test_penalties_api.py .........             9 passed
tests\test_reservations_api.py ..................18 passed
tests\test_slots_api.py ..........               10 passed
tests\test_waitlist_api.py ..........            10 passed
==================== 144 passed, 2 xfailed in 52.44s ====================
```

`xfailed` = an expected failure. Each one is a test for a defect that is
still in the code (marked `strict`, so the test suite tells us as soon as
the defect is fixed and the test starts passing).

### Code coverage

| File | Statements | Missed | Coverage |
|---|---:|---:|---:|
| `abandoned_vehicle.py` | 60 | 0 | 100 % |
| `auth.py` | 188 | 4 | 98 % |
| `auto_slots.py` | 153 | 17 | 89 % |
| `config.py` | 18 | 0 | 100 % |
| `database.py` | 75 | 2 | 97 % |
| `detector.py` | 180 | 44 | 76 % |
| `ev_charging.py` | 92 | 4 | 96 % |
| `main.py` | 137 | 33 | 76 % |
| `notifications.py` | 35 | 0 | 100 % |
| `penalties.py` | 60 | 0 | 100 % |
| `reservation_backend.py` | 278 | 18 | 94 % |
| `waitlist.py` | 98 | 5 | 95 % |
| **Total** | **1374** | **127** | **91 %** |

The missed lines are mostly the parts that need real hardware or a
running server: opening a webcam / video, loading the YOLO model, the
detector and worker loops, and the server start-up code.

### Frontend

```
npm run build   (tsc --noEmit && vite build)
✓ 2037 modules transformed.   ✓ built in 2.35s
```

No type errors. Note: Vite warns that the JavaScript bundle is 505 kB
(over its 500 kB hint); the site works, but it could be split into
smaller parts later.

---

## 5. Defects found

### DEFECT-1 - Flagged abandoned car shows the wrong parking time

| | |
|---|---|
| **Severity** | Medium (wrong information on the operator's screen) |
| **Where** | `backend/abandoned_vehicle.py`, `check_abandoned()` - `UPDATE slots SET flagged_abandoned = 1 ...` |
| **Test** | `test_abandoned_api.py::test_flag_list_shows_how_long_the_car_has_been_parked` |
| **Steps** | A car stays in a slot for 10 hours → the worker flags it → open `GET /api/abandoned/flags` |
| **Expected** | `minutes_occupied` ≈ 600, `z_score` ≈ 8 |
| **Actual** | `minutes_occupied` ≈ 0 and a negative `z_score` |
| **Cause** | `slots.updated_at` is `ON UPDATE CURRENT_TIMESTAMP` (`database.py`). Writing `flagged_abandoned = 1` changes the row, so MySQL resets `updated_at` to "now" and the arrival time of the car is lost. |
| **Suggested fix** | Keep the old time: `UPDATE slots SET flagged_abandoned = 1, updated_at = updated_at WHERE id = %s` (same for the reset to 0). |

### DEFECT-2 - Empty space between parked cars is not created automatically

| | |
|---|---|
| **Severity** | Low (auto set-up may miss a space; the operator can add it by hand) |
| **Where** | `backend/auto_slots.py`, `find_car_spaces()` |
| **Test** | `test_auto_slots_unit.py::test_a_gap_in_a_row_gets_one_more_space` |
| **Steps** | 4 cars in a row, 60 px apart, one car missing in the middle → `find_car_spaces()` |
| **Expected** | 5 spaces (the comment at the top of the file says *"a gap in a row as wide as 1 or more pitches → that many more spaces"*) |
| **Actual** | 4 spaces - only one per car |
| **Cause** | The gap rule is described but not written in the code. It only works when painted stall lines are visible (method A). |
| **Suggested fix** | Add the gap rule to `find_car_spaces()`, or correct the comment. |

---

## 6. Link to the SRS requirements

| SRS requirement | Tests |
|---|---|
| REQ-1.1 to 1.4 (register, unique email, first user is operator, login) | `test_auth_api.py` |
| REQ-1.8 (session token, logout) | `test_me_needs_a_valid_token`, `test_logout_ends_the_session` |
| REQ-1.9 (operator-only actions) | `test_slot_changes_need_operator`, `test_active_list_is_for_the_operator_only`, `test_flag_list_is_for_the_operator_only` |
| REQ-1.10 (profile and password) | `test_update_profile_name`, `test_change_password_logs_out_other_devices` |
| Feature 1 / REQ-2.x (live slot counting, 30 % overlap, contrast check, anomalies) | `test_detector_unit.py`, `test_detector_api.py`, `test_auto_slots_unit.py` |
| Feature 2 (abandoned vehicle detection) | `test_abandoned_api.py` |
| REQ-3.1 to 3.6 (slot set-up) | `test_slots_api.py`, `test_operator_changes_slot_type_and_price` |
| Feature 3 / REQ-4.1, 4.4, 4.5 (booking, PIN, deadline, price) | `test_booking_a_free_slot` |
| REQ-4.3 (no double booking) | `test_second_driver_cannot_take_a_reserved_slot`, `test_one_open_booking_per_driver` |
| REQ-4.6 (PIN not shown in lists) | `test_mine_shows_pin_only_for_open_bookings`, `test_active_list_is_for_the_operator_only` |
| REQ-4.7, 4.8 (check-in with PIN, cancel) | `test_checkin_with_wrong_then_right_pin`, `test_cancel_frees_the_slot` |
| REQ-4.9 (auto-expire after 15 minutes) | `test_grace_worker_expires_late_bookings_only`, `test_checkin_after_grace_period_is_refused` |
| Feature 3 (waitlist, no-show penalty) | `test_waitlist_api.py`, `test_penalties_api.py` |
| Feature 4 (EV charging and turnover) | `test_ev_unit.py`, `test_ev_api.py` |
| Feature 5 (Google sign-in) | Google tests in `test_auth_api.py` |
| SEC-1 (hashed passwords) | `test_hash_is_not_the_plain_password`, `test_same_password_gives_different_hashes` |

---

## 7. Not covered by automatic tests

- **Real YOLO on real photos** - needs the model file and sample
  pictures; checked by hand on the Slot Setup page.
- **Webcam / video / RTSP camera input** - needs hardware.
- **The real Google sign-in pop-up** - needs a Google account; checked by
  hand at `http://localhost/...` after setting `GOOGLE_CLIENT_ID`.
- **Clicking through the React website** - checked by hand in the
  browser; the build step proves it compiles without type errors.
