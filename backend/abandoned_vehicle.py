# ------------------------------------------------------------
# abandoned_vehicle.py - Feature 2: Abandoned Vehicle Detection
#
# A slot is not "abandoned" just because it is occupied - it is
# abandoned when a car has stayed far longer than is normal for
# that kind of slot. "Normal" is learned from this lot's own
# history (completed bookings), separately for each slot_type
# (standard / ev_charging / handicapped), since a standard space
# and an EV charger naturally have very different typical stays.
#
# Method: z-score.
#   z = (current_minutes_parked - mean_minutes) / std_minutes
# mean_minutes/std_minutes come from TIMESTAMPDIFF(checked_in_at,
# checked_out_at) of this slot_type's completed reservations.
# Too little history yet (< MIN_SAMPLES) -> fall back to a
# sensible default so the feature still works on a fresh install.
#
# The grace worker (see reservation_backend.GracePeriodWorker)
# calls check_abandoned(cur) every round. A slot is flagged at
# most once per occupancy session (slots.flagged_abandoned),
# reset automatically once the slot is free again.
# ------------------------------------------------------------
import datetime

from fastapi import APIRouter, Depends

import database
from auth import require_operator
from notifications import notify_operators

router = APIRouter(prefix="/api/abandoned", tags=["Abandoned vehicles"])

Z_THRESHOLD = 2.5     # how many standard deviations above normal counts as "abandoned"
MIN_SAMPLES = 10      # need at least this many completed bookings of a type to trust its stats

# used until a slot_type has enough history of its own (minutes)
DEFAULT_STATS = {
    "standard": (120.0, 60.0),
    "ev_charging": (90.0, 45.0),
    "handicapped": (120.0, 60.0),
}


def ensure_abandoned_columns():
    """flagged_abandoned - this occupancy session has already been reported,
    so the operator is not notified again every round until the slot frees up."""
    conn = database.get_connection()
    with conn.cursor() as cur:
        database.add_column(cur, "slots", "flagged_abandoned", "TINYINT(1) NOT NULL DEFAULT 0 AFTER status")
    conn.close()


def slot_type_stats(cur):
    """{slot_type: (mean_minutes, std_minutes)} learned from completed bookings,
    falling back to DEFAULT_STATS for a type with too little history yet."""
    cur.execute("""
        SELECT s.slot_type,
               AVG(TIMESTAMPDIFF(MINUTE, r.checked_in_at, r.checked_out_at)) AS mean_dur,
               STDDEV(TIMESTAMPDIFF(MINUTE, r.checked_in_at, r.checked_out_at)) AS std_dur,
               COUNT(*) AS n
        FROM reservations r JOIN slots s ON s.id = r.slot_id
        WHERE r.status = 'completed' AND r.checked_in_at IS NOT NULL AND r.checked_out_at IS NOT NULL
        GROUP BY s.slot_type""")
    learned = {row["slot_type"]: row for row in cur.fetchall()}

    stats = {}
    for slot_type, (default_mean, default_std) in DEFAULT_STATS.items():
        row = learned.get(slot_type)
        if row and row["n"] >= MIN_SAMPLES and row["std_dur"] and row["std_dur"] > 0:
            stats[slot_type] = (float(row["mean_dur"]), float(row["std_dur"]))
        else:
            stats[slot_type] = (default_mean, default_std)
    return stats


def minutes_occupied(updated_at, now):
    return (now - updated_at).total_seconds() / 60


def check_abandoned(cur):
    """Worker job: flag any occupied slot whose current car has stayed
    much longer than normal for its slot_type, and tell the operators once."""
    now = datetime.datetime.now()
    stats = slot_type_stats(cur)

    cur.execute("""
        SELECT id, slot_code, slot_type, status, updated_at, flagged_abandoned
        FROM slots""")
    for slot in cur.fetchall():
        if slot["status"] != "occupied":
            if slot["flagged_abandoned"]:  # back to normal -> ready to be flagged again next time
                cur.execute("UPDATE slots SET flagged_abandoned = 0 WHERE id = %s", (slot["id"],))
            continue
        if slot["flagged_abandoned"]:
            continue  # already reported this occupancy session

        mean_dur, std_dur = stats[slot["slot_type"]]
        duration = minutes_occupied(slot["updated_at"], now)
        z = (duration - mean_dur) / std_dur

        # If the z-score is high enough, it's likely an abandoned vehicle
        if z > Z_THRESHOLD:
            hours = duration / 60
            notify_operators(
                cur, "abandoned_vehicle", f"Possible abandoned vehicle at {slot['slot_code']}",
                f"{slot['slot_code']} has been occupied for {hours:.1f} h, well above the usual "
                f"stay for a {slot['slot_type']} slot (z={z:.1f}). It may be abandoned.")
            cur.execute("UPDATE slots SET flagged_abandoned = 1 WHERE id = %s", (slot["id"],))
            print(f"[Abandoned] {slot['slot_code']}: {duration:.0f} min, z={z:.2f} -> flagged")


@router.get("/flags", dependencies=[Depends(require_operator)])
def list_flags():
    """Slots currently flagged as possibly abandoned (operator dashboard)."""
    conn = database.get_connection()
    with conn.cursor() as cur:
        stats = slot_type_stats(cur)
        cur.execute("""
            SELECT id, slot_code, slot_type, updated_at FROM slots
            WHERE status = 'occupied' AND flagged_abandoned = 1""")
        rows = cur.fetchall()
    conn.close()

    now = datetime.datetime.now()
    out = []
    for row in rows:
        mean_dur, std_dur = stats[row["slot_type"]]
        duration = minutes_occupied(row["updated_at"], now)
        out.append({
            "slot_id": row["id"],
            "slot_code": row["slot_code"],
            "slot_type": row["slot_type"],
            "minutes_occupied": round(duration),
            "z_score": round((duration - mean_dur) / std_dur, 2),
            "since": row["updated_at"].isoformat(timespec="seconds"),
        })
    return {"flags": out, "threshold": Z_THRESHOLD}
