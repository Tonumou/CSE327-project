# Individual Contribution - MD Nafees Ahommed (2111934642)

CSE 327, Section 7, Group 13 - Smart Parking

## Summary

I built Feature 1 (live free-slot counting with YOLOv8 and OpenCV), the
user accounts (login and registration), joined Mou's reservation backend
into the server, redesigned the website, wrote the install guide, added
the automated tests and wrote the SRS document.

## Work in detail

| Area | What I did | Main files |
|---|---|---|
| Feature 1: live free-slot counting (AI) | Camera / video / photo input, YOLOv8 vehicle detection, overlap and contrast check to mark each slot free or occupied, automatic slot finding from painted lines and parked cars, detection logs every 10 s | `backend/detector.py`, `backend/auto_slots.py`, `backend/database.py`, `backend/config.py`, `database/smart_parking.sql` |
| REST API | FastAPI server with the status, slots, frame, source, upload and logs endpoints | `backend/main.py` |
| Dashboard and Slot Setup pages | Live picture, stat cards, slot map, drawing rectangles and tilted slots, camera source panel | `frontend/src/components/Dashboard.tsx`, `SlotSetup.tsx`, `LiveFeed.tsx`, `SlotMap.tsx`, `SourcePanel.tsx` |
| User accounts | Registration and login API with hashed passwords (PBKDF2), session tokens, operator/driver roles, operator-only endpoints, profile and password change | `backend/auth.py`, `frontend/src/auth.tsx`, `frontend/src/components/AuthPage.tsx` |
| Integration | Connected the reservation backend (Feature 3) and its grace-period worker to the main server | `backend/main.py`, `backend/reservation_backend.py` |
| UI redesign | Live parking scene, animations, light/dark theme, command palette, History page with occupancy chart, Settings page, notification bell, restyled Reserve a Spot page (printed ticket, countdown ring, PIN entry) | `frontend/src/App.tsx`, `ParkingScene.tsx`, `History.tsx`, `AreaChart.tsx`, `Settings.tsx`, `NotificationBell.tsx`, `BookingPortal.tsx`, `motion.tsx`, `theme.tsx` |
| Documentation | Step-by-step install guide, SRS document (IEEE template) | `README.txt`, SRS (submitted separately) |
| Software testing | 50 automated tests (unit + API) with a separate test database, test documentation linked to the SRS requirements | `backend/tests/`, `backend/pytest.ini`, `docs/TESTING.md` |

## Commits and branches

My commits can be seen in the repository history under **Nafees** /
**itsmenafiee**, for example:

- `Add Smart Parking: live free-slot counting from camera feed (Feature 1)` (13 Oct)
- `Add login and registration API`, `Add the login and registration page` (8 Nov)
- `Integrate the reservation backend into the server` (8 Nov)
- `Restyle Reserve a Spot: printed ticket, countdown ring and PIN entry` (8 Nov)
- `Redesign the website: live parking scene and animations` (8 Nov)
- `Update install guide: accounts, operator role and new pages` (8 Nov)
- Test commits on `feature/accounts-ui-redesign` (17 Dec)

Branches I worked on: `feature-live-slot-counting`, `feature-sign-in`,
`feature-ui-redesign`, `feature/accounts-ui-redesign`.
