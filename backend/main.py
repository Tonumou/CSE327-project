# ------------------------------------------------------------
# main.py - FastAPI web server (REST API)
# Start with:   uvicorn main:app --reload --port 8000
# API docs:     http://localhost:8000/docs
# ------------------------------------------------------------
import math
import os
import shutil
from contextlib import asynccontextmanager

import pymysql
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

import config
import database
from abandoned_vehicle import check_abandoned, ensure_abandoned_columns
from abandoned_vehicle import router as abandoned_router
from auth import ensure_auth_tables, require_operator
from auth import router as auth_router
from detector import detector
from ev_charging import ensure_ev_columns, ev_turnover_check
from ev_charging import router as ev_router
from notifications import ensure_notification_table
from notifications import router as notification_router
from penalties import ensure_penalty_columns
from penalties import router as penalty_router
from reservation_backend import ensure_reservation_tables, grace_worker
from reservation_backend import router as reservation_router
from waitlist import assign_waitlist, ensure_waitlist_table
from waitlist import router as waitlist_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # runs once when the server starts
    database.init_database()
    ensure_auth_tables()         # user accounts: login / registration (bookings belong to one)
    ensure_reservation_tables()  # Feature 3 (Mou): reservations table + slot type/tariff
    ensure_notification_table()  # personal messages shown under the bell
    ensure_penalty_columns()     # Feature 3: no-show fees
    ensure_waitlist_table()      # Feature 3: queue for a full car park
    ensure_ev_columns()          # Feature 4: EV idle fee + turnover stage
    ensure_abandoned_columns()  # Feature 2: flagged_abandoned marker(the abanbondoned vehicles) on slots
    os.makedirs(config.UPLOAD_DIR, exist_ok=True)
    detector.start()
    grace_worker.add_job(assign_waitlist)     # freed spaces go to the first driver in the queue
    grace_worker.add_job(ev_turnover_check)   # Feature 4: "charging done, please move" messages
    grace_worker.add_job(check_abandoned)     # Feature 2: flag cars parked far longer than normal(abandoned vehicles)
    grace_worker.start()         # auto-releases bookings after the 15-minute grace period
    yield
    # runs once when the server stops
    detector.stop()
    grace_worker.stop()


app = FastAPI(title="Smart Parking API", lifespan=lifespan)

# allow the React website (served by XAMPP Apache) to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(reservation_router)
app.include_router(auth_router)
app.include_router(notification_router)
app.include_router(penalty_router)
app.include_router(waitlist_router)
app.include_router(ev_router)
app.include_router(abandoned_router)

# endpoints that change the set-up need a logged-in operator (see auth.py)
OPERATOR_ONLY = [Depends(require_operator)]


# ---------- request bodies ----------

class SlotIn(BaseModel):
    slot_code: str
    x1: int
    y1: int
    x2: int
    y2: int
    points: list[list[int]] | None = None  # 4 corners for a tilted slot


class SourceIn(BaseModel):
    source: str


# ---------- endpoints ----------

@app.get("/")
def home():
    return {"message": "Smart Parking API is running. Open /docs for details."}


@app.get("/api/status")
def get_status():
    """Live numbers shown on the dashboard."""
    return {
        **detector.stats,
        "source": detector.source,
        "ai_running": detector.running,
        "error": detector.error,
        "frame_width": detector.frame_width,
        "frame_height": detector.frame_height,
    }


@app.get("/api/slots")
def list_slots():
    return database.get_slots()


def sort_corners(points):
    """Put 4 clicked corners in order around their centre, so the shape
    never crosses itself, whatever order the user clicked them in."""
    cx = sum(p[0] for p in points) / 4
    cy = sum(p[1] for p in points) / 4
    return sorted(points, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))


@app.post("/api/slots", dependencies=OPERATOR_ONLY)
def create_slot(slot: SlotIn):
    points = None
    if slot.points:
        if len(slot.points) != 4:
            raise HTTPException(400, "A tilted slot needs exactly 4 corners")
        points = sort_corners(slot.points)
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)  # box around the corners
    else:
        # make sure (x1,y1) is top-left and (x2,y2) is bottom-right
        x1, x2 = sorted([slot.x1, slot.x2])
        y1, y2 = sorted([slot.y1, slot.y2])
    if x2 - x1 < 10 or y2 - y1 < 10:
        raise HTTPException(400, "Slot is too small")
    try:
        new_id = database.add_slot(slot.slot_code.strip(), x1, y1, x2, y2, points)
    except pymysql.err.IntegrityError:
        raise HTTPException(400, f"Slot code '{slot.slot_code}' already exists")
    return {"id": new_id}


@app.post("/api/slots/auto", dependencies=OPERATOR_ONLY)
def auto_slots():
    """Let the AI find all parking spaces in the current picture (replaces all slots)."""
    try:
        return detector.auto_create_slots()
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/slots/{slot_id}", dependencies=OPERATOR_ONLY)
def remove_slot(slot_id: int):
    database.delete_slot(slot_id)
    return {"deleted": slot_id}


@app.delete("/api/slots", dependencies=OPERATOR_ONLY)
def remove_all_slots():
    database.delete_all_slots()
    return {"deleted": "all"}


@app.get("/api/frame")
def get_frame(annotated: bool = True):
    """Latest camera picture as JPEG (annotated = with boxes drawn)."""
    data = detector.annotated_jpeg if annotated else detector.raw_jpeg
    if data is None:
        raise HTTPException(404, "No frame yet")
    return Response(content=data, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@app.post("/api/source", dependencies=OPERATOR_ONLY)
def change_source(body: SourceIn):
    """Use a webcam index ("0"), a file path or an RTSP/HTTP camera URL."""
    detector.set_source(body.source.strip())
    return {"source": detector.source}


@app.post("/api/source/upload", dependencies=OPERATOR_ONLY)
def upload_source(file: UploadFile = File(...)):
    """Upload a parking-lot photo or video and start analysing it."""
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".mp4", ".avi", ".mov", ".mkv"):
        raise HTTPException(400, "Please upload an image or a video file")
    path = os.path.join(config.UPLOAD_DIR, "source" + ext)
    with open(path, "wb") as out:
        shutil.copyfileobj(file.file, out)
    detector.set_source(path)
    # a new picture means new parking spaces -> find them automatically
    try:
        found = detector.auto_create_slots()
    except RuntimeError as e:
        found = {"error": str(e)}
    return {"source": path, **found}


@app.get("/api/logs")
def list_logs(limit: int = 20):
    return database.get_logs(limit)
