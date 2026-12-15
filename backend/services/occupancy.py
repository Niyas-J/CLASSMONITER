"""Classroom occupancy state machine using PIR motion sensor + inactivity timeout.

Note: A PIR sensor detects movement/presence, NOT an exact student headcount.
State is tracked independently per mode ('LIVE' vs 'DEMO') so simulation never leaks into LIVE state.
"""

from datetime import datetime
from sqlalchemy.orm import Session

from backend.models import Classroom, OccupancyRecord, SensorReading
from backend.services.notifications import dispatch_teacher_notification


def get_mode_occupancy_state(db: Session, classroom_id: int, mode: str) -> tuple[str, datetime | None]:
    """Return (status, last_motion_at) for a classroom within the specified mode."""
    open_rec = (
        db.query(OccupancyRecord)
        .filter(
            OccupancyRecord.classroom_id == classroom_id,
            OccupancyRecord.mode == mode,
            OccupancyRecord.ended_at.is_(None),
        )
        .order_by(OccupancyRecord.started_at.desc(), OccupancyRecord.id.desc())
        .first()
    )
    if open_rec is None:
        return "UNKNOWN", None
    return open_rec.status, open_rec.last_motion_at


def update_occupancy_state(
    db: Session,
    classroom: Classroom,
    motion_detected: bool,
    event_time: datetime,
    mode: str,
) -> str:
    """Update classroom occupancy status (`ACTIVE` / `INACTIVE`) for `mode` and log transitions."""
    timeout_sec = int(classroom.occupancy_timeout_sec or 300)

    open_record = (
        db.query(OccupancyRecord)
        .filter(
            OccupancyRecord.classroom_id == classroom.id,
            OccupancyRecord.mode == mode,
            OccupancyRecord.ended_at.is_(None),
        )
        .order_by(OccupancyRecord.started_at.desc(), OccupancyRecord.id.desc())
        .first()
    )

    prev_status = open_record.status if open_record else "UNKNOWN"
    prev_last_motion = open_record.last_motion_at if open_record else None

    if motion_detected:
        new_status = "ACTIVE"
        new_last_motion = event_time
    else:
        new_last_motion = prev_last_motion
        if prev_last_motion is not None and prev_status == "ACTIVE":
            elapsed = (event_time - prev_last_motion).total_seconds()
            new_status = "ACTIVE" if elapsed < timeout_sec else "INACTIVE"
        else:
            new_status = "INACTIVE"

    if mode == "LIVE":
        classroom.current_occupancy_status = new_status
        classroom.last_motion_at = new_last_motion

    if open_record is None:
        db.add(
            OccupancyRecord(
                classroom_id=classroom.id,
                status=new_status,
                started_at=event_time,
                last_motion_at=new_last_motion,
                trigger_source="PIR_SENSOR",
                mode=mode,
            )
        )
    elif open_record.status != new_status:
        open_record.ended_at = event_time
        open_record.duration_sec = max(0, int((event_time - open_record.started_at).total_seconds()))
        db.add(
            OccupancyRecord(
                classroom_id=classroom.id,
                status=new_status,
                started_at=event_time,
                last_motion_at=new_last_motion,
                trigger_source="PIR_SENSOR" if motion_detected else "INACTIVITY_TIMEOUT",
                mode=mode,
            )
        )
    elif motion_detected:
        open_record.last_motion_at = event_time

    return new_status


def check_occupancy_timeouts(db: Session, now: datetime, mode: str) -> list[int]:
    """Transition any ACTIVE classrooms in `mode` whose PIR inactivity timeout has expired."""
    transitioned_ids: list[int] = []
    classrooms = db.query(Classroom).filter(Classroom.is_monitored.is_(True)).all()
    for classroom in classrooms:
        status, last_motion = get_mode_occupancy_state(db, classroom.id, mode)
        if status != "ACTIVE" or last_motion is None:
            continue
        elapsed = (now - last_motion).total_seconds()
        if elapsed >= int(classroom.occupancy_timeout_sec or 300):
            update_occupancy_state(db, classroom, motion_detected=False, event_time=now, mode=mode)
            transitioned_ids.append(classroom.id)
            latest = (
                db.query(SensorReading)
                .filter(SensorReading.classroom_id == classroom.id, SensorReading.mode == mode)
                .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
                .first()
            )
            dispatch_teacher_notification(
                db,
                classroom=classroom,
                event_type="CLASSROOM_FREE",
                now=now,
                mode=mode,
                power_w=latest.power_w if latest else None,
            )
    return transitioned_ids
