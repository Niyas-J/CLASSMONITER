"""FastAPI REST Server for ESP32 telemetry ingestion and Smart Classroom dashboard."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
import logging
import os
from pathlib import Path
from typing import Literal

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db import check_db_health, ensure_tables_and_seed, get_db, get_db_session
from backend.models import (
    Alert,
    AnomalyRecord,
    Classroom,
    Device,
    EnergyConsumption,
    NotificationLog,
    OccupancyRecord,
    Recommendation,
    SensorReading,
    SystemSetting,
)
from backend.schemas import (
    AssistantQueryRequest,
    ClassroomCreateRequest,
    ClassroomUpdateRequest,
    DemoScenarioRequest,
    DeviceRegisterRequest,
    FlatTelemetryPayload,
    HardwareComponentBindRequest,
    HeartbeatPayload,
    ModeUpdateRequest,
    SystemTariffRequest,
    TeacherNotificationConfigRequest,
    TelegramDetectRequest,
    TelemetryPayload,
    TestNotificationRequest,
    CameraDetectRequest,
    CameraSampleRequest,
    normalize_flat_payload,
)
from backend.services.alerts import check_offline_devices
from backend.services.anomaly_detection import retrain_and_score_history
from backend.services.assistant import answer_classroom_question
from backend.services.camera_vision import (
    add_camera_training_sample,
    decode_base64_image,
    evaluate_camera_detection,
    get_camera_model_status,
    reset_camera_training,
    train_camera_model,
)
from backend.services.comfort import COMFORT_DISCLAIMER, compute_comfort_score
from backend.services.efficiency import compute_energy_efficiency_score
from backend.services.energy import CURRENT_SENSOR_SPECS
from backend.services.executive import build_executive_overview
from backend.services.ingestion import get_system_setting, process_telemetry
from backend.services.notifications import dispatch_teacher_notification, mask_phone
from backend.services.occupancy import check_occupancy_timeouts, get_mode_occupancy_state
from backend.services.reports import export_report_csv, export_report_pdf, generate_report_data
from backend.services.simulator import build_demo_payload, seed_demo_baseline
from backend.services.waste import compute_campus_waste_summary, compute_classroom_waste

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


async def _watchdog_loop() -> None:
    """Periodic background task checking ESP32 offline timeouts and PIR occupancy timeouts."""
    settings = get_settings()
    while True:
        try:
            with get_db_session() as db:
                now = datetime.utcnow()
                timeout_sec = int(
                    get_system_setting(db, "device_offline_timeout_sec", str(settings.device_offline_timeout_sec))
                )
                active_mode = get_system_setting(db, "app_mode", settings.app_mode).upper()
                check_offline_devices(db, now=now, timeout_sec=timeout_sec, mode="LIVE")
                check_occupancy_timeouts(db, now=now, mode="LIVE")
                if active_mode == "DEMO":
                    check_occupancy_timeouts(db, now=now, mode="DEMO")
        except Exception as exc:
            logger.warning("Watchdog cycle skipped/error: %s", exc)
        await asyncio.sleep(10)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize schema/seed on startup and launch background watchdog (non-serverless)."""
    try:
        ensure_tables_and_seed()
        if os.getenv("VERCEL") == "1":
            with get_db_session() as db:
                if get_system_setting(db, "app_mode", "DEMO").upper() == "DEMO":
                    c = db.query(Classroom).filter(Classroom.code == "CR-101").first()
                    if c:
                        seed_demo_baseline(db, c, process_telemetry, count=48)
    except Exception as exc:
        logger.error("Startup DB initialization failed: %s", exc)
    if os.getenv("VERCEL") == "1":
        yield
        return
    task = asyncio.create_task(_watchdog_loop())
    yield
    task.cancel()


app = FastAPI(
    title="AI Smart Classroom Comfort & Energy Optimization API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


_last_known_mode: str | None = None


def _verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if settings.esp32_api_key and x_api_key != settings.esp32_api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


def _active_mode(db: Session, mode_override: str | None = None) -> str:
    global _last_known_mode
    if mode_override in ("LIVE", "DEMO"):
        return mode_override
    mode = get_system_setting(db, "app_mode", _last_known_mode or get_settings().app_mode).upper()
    if mode in ("LIVE", "DEMO"):
        _last_known_mode = mode
        return mode
    return _last_known_mode or "DEMO"


def _pick_primary_device(db: Session, classroom_id: int | None, mode: str) -> Device | None:
    q = db.query(Device).filter(Device.mode == mode)
    if classroom_id is not None:
        q = q.filter(Device.classroom_id == classroom_id)
    devices = q.all()
    if not devices and mode == "LIVE":
        q2 = db.query(Device).filter(Device.mode == "LIVE")
        if classroom_id is not None:
            q2 = q2.filter(Device.classroom_id == classroom_id)
        devices = q2.all()
    if not devices:
        return None
    devices.sort(
        key=lambda d: (d.connection_status == "ONLINE", d.last_seen_at or datetime.min, d.id),
        reverse=True,
    )
    return devices[0]


def _resolve_classroom(db: Session, classroom_code: str | None) -> Classroom:
    query = db.query(Classroom)
    if classroom_code:
        classroom = query.filter(Classroom.code == classroom_code).first()
    else:
        classroom = query.order_by(Classroom.id.asc()).first()
    if not classroom:
        raise HTTPException(status_code=404, detail="Classroom not found")
    return classroom


# ------------------------------------------------------------------------------
# Web UI Root & Health / ESP32 Hardware Ingestion Endpoints
# ------------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def serve_web_dashboard():
    """Serve lightweight web dashboard when accessed at root (e.g. Vercel deployment)."""
    index_path = Path(__file__).resolve().parent.parent / "public" / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"service": "Smart Classroom Monitoring API", "docs": "/docs"}


@app.get("/api/v1/health")
def health_check(db: Session = Depends(get_db)):
    global _last_known_mode
    try:
        db.execute(text("SELECT 1"))
        ok, msg = True, "Database connected"
        mode = get_system_setting(db, "app_mode", _last_known_mode or get_settings().app_mode).upper()
        if mode in ("LIVE", "DEMO"):
            _last_known_mode = mode
    except Exception as exc:
        ok, msg = False, str(exc)
        mode = _last_known_mode or "UNKNOWN"
    return {
        "status": "ok" if ok else "degraded",
        "database": msg,
        "active_mode": mode,
        "server_time_utc": datetime.utcnow().isoformat(),
    }


@app.post("/api/v1/telemetry", dependencies=[Depends(_verify_api_key)])
def ingest_live_telemetry(raw_body: dict = Body(...), db: Session = Depends(get_db)):
    """Receive real JSON telemetry (canonical nested or flat ESP32 format). Always stored as LIVE."""
    global _last_known_mode
    if "sensors" in raw_body:
        payload = TelemetryPayload.model_validate(raw_body)
    else:
        flat = FlatTelemetryPayload.model_validate(raw_body)
        lm393_role = get_system_setting(db, "lm393_role", "PIR").upper()
        payload = normalize_flat_payload(flat, lm393_role=lm393_role)

    # Auto-activate LIVE mode in dashboard when physical hardware sends telemetry
    mode_row = db.query(SystemSetting).filter(SystemSetting.setting_key == "app_mode").first()
    if mode_row and mode_row.setting_value != "LIVE":
        mode_row.setting_value = "LIVE"
    elif not mode_row:
        db.add(SystemSetting(setting_key="app_mode", setting_value="LIVE"))
    _last_known_mode = "LIVE"

    return process_telemetry(db, payload, mode="LIVE", commit_each=False)


@app.post("/api/v1/heartbeat", dependencies=[Depends(_verify_api_key)])
def ingest_heartbeat(payload: HeartbeatPayload, db: Session = Depends(get_db)):
    """Receive ESP32 connectivity heartbeat without fabricating sensor readings."""
    now = datetime.utcnow()
    classroom = db.query(Classroom).filter(Classroom.code == payload.classroom_code).first()
    if not classroom:
        classroom = Classroom(code=payload.classroom_code, name=f"Smart Classroom {payload.classroom_code}")
        db.add(classroom)
        db.flush()

    device = db.query(Device).filter(Device.device_id == payload.device_id).first()
    if not device:
        device = Device(device_id=payload.device_id, classroom_id=classroom.id, mode="LIVE")
        db.add(device)

    device.classroom_id = classroom.id
    device.wifi_ssid = payload.wifi_ssid
    device.wifi_rssi = payload.wifi_rssi
    device.ip_address = payload.ip_address
    device.uptime_sec = payload.uptime_sec
    if payload.firmware_version:
        device.firmware_version = payload.firmware_version
    if payload.diagnostics is not None:
        device.diagnostics_json = payload.diagnostics
    device.last_seen_at = now
    device.connection_status = "ONLINE"
    device.mode = "LIVE"
    return {"status": "ok", "device_id": device.device_id, "last_seen_at": now.isoformat()}


# ------------------------------------------------------------------------------
# Dashboard Overview & Analytics Endpoints
# ------------------------------------------------------------------------------

@app.get("/api/v1/summary")
def get_overview_summary(
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    classrooms = db.query(Classroom).filter(Classroom.is_monitored.is_(True)).all()
    active_count = 0
    inactive_count = 0
    temps: list[float] = []
    hums: list[float] = []
    total_current_power_w = 0.0
    total_energy_kwh = 0.0
    latest_readings_by_classroom: list[dict] = []

    for c in classrooms:
        occ_status, last_motion = get_mode_occupancy_state(db, c.id, m)
        if occ_status == "ACTIVE":
            active_count += 1
        elif occ_status == "INACTIVE":
            inactive_count += 1

        latest = (
            db.query(SensorReading)
            .filter(SensorReading.classroom_id == c.id, SensorReading.mode == m)
            .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
            .first()
        )
        latest_energy = (
            db.query(EnergyConsumption)
            .filter(EnergyConsumption.classroom_id == c.id, EnergyConsumption.mode == m)
            .order_by(EnergyConsumption.recorded_at.desc(), EnergyConsumption.id.desc())
            .first()
        )
        if latest:
            if latest.dht_valid and latest.temperature_c is not None:
                temps.append(float(latest.temperature_c))
            if latest.dht_valid and latest.humidity_pct is not None:
                hums.append(float(latest.humidity_pct))
            if latest.current_valid and latest.power_w is not None:
                total_current_power_w += float(latest.power_w)

        if latest_energy:
            total_energy_kwh += float(latest_energy.cumulative_kwh)

        latest_readings_by_classroom.append(
            {
                "classroom_code": c.code,
                "classroom_name": c.name,
                "occupancy_status": occ_status,
                "last_motion_at": last_motion.isoformat() if last_motion else None,
                "temperature_c": latest.temperature_c if latest else None,
                "humidity_pct": latest.humidity_pct if latest else None,
                "ldr_raw": latest.ldr_raw if latest else None,
                "estimated_lux": latest.estimated_lux if latest else None,
                "sound_raw": latest.sound_raw if latest else None,
                "estimated_db": latest.estimated_db if latest else None,
                "current_a": latest.current_a if latest else None,
                "power_w": latest.power_w if latest else None,
                "comfort_score": latest.comfort_score if latest else None,
                "last_updated_at": latest.recorded_at.isoformat() if latest else None,
            }
        )

    unresolved_alerts = (
        db.query(Alert).filter(Alert.mode == m, Alert.is_resolved.is_(False)).count()
    )
    unread_alerts = (
        db.query(Alert)
        .filter(Alert.mode == m, Alert.is_resolved.is_(False), Alert.is_read.is_(False))
        .count()
    )
    devices = db.query(Device).filter(Device.mode == m).all()
    if not devices and m == "LIVE":
        devices = db.query(Device).filter(Device.mode == "LIVE").all()
    devices.sort(
        key=lambda d: (d.connection_status == "ONLINE", d.last_seen_at or datetime.min, d.id),
        reverse=True,
    )

    primary_device = devices[0] if devices else None
    return {
        "mode": m,
        "total_classrooms": len(classrooms),
        "active_classrooms": active_count,
        "inactive_classrooms": inactive_count,
        "avg_temperature_c": round(sum(temps) / len(temps), 2) if temps else None,
        "avg_humidity_pct": round(sum(hums) / len(hums), 2) if hums else None,
        "current_power_w": round(total_current_power_w, 2) if latest_readings_by_classroom else None,
        "total_energy_kwh": round(total_energy_kwh, 6),
        "active_alerts_count": unresolved_alerts,
        "unread_alerts_count": unread_alerts,
        "esp32_connection_status": primary_device.connection_status if primary_device else "NEVER_CONNECTED",
        "esp32_last_seen_at": (
            primary_device.last_seen_at.isoformat()
            if primary_device and primary_device.last_seen_at
            else None
        ),
        "classrooms": latest_readings_by_classroom,
    }


@app.get("/api/v1/readings")
def get_readings(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=200, ge=1, le=5000),
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    q = db.query(SensorReading).filter(
        SensorReading.classroom_id == classroom.id,
        SensorReading.mode == m,
    )
    if start:
        q = q.filter(SensorReading.recorded_at >= start)
    if end:
        q = q.filter(SensorReading.recorded_at <= end)

    rows = q.order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc()).limit(limit).all()
    rows = list(reversed(rows))
    return {
        "mode": m,
        "classroom_code": classroom.code,
        "count": len(rows),
        "readings": [
            {
                "id": r.id,
                "device_id": r.device_id,
                "recorded_at": r.recorded_at.isoformat(),
                "temperature_c": r.temperature_c,
                "humidity_pct": r.humidity_pct,
                "ldr_raw": r.ldr_raw,
                "ldr_mode": r.ldr_mode,
                "ldr_digital_state": r.ldr_digital_state,
                "estimated_lux": r.estimated_lux,
                "sound_raw": r.sound_raw,
                "sound_mode": r.sound_mode,
                "sound_digital_state": r.sound_digital_state,
                "estimated_db": r.estimated_db,
                "motion_detected": r.motion_detected,
                "occupancy_status": r.occupancy_status,
                "current_raw": r.current_raw,
                "current_a": r.current_a,
                "voltage_v": r.voltage_v,
                "power_w": r.power_w,
                "energy_wh_delta": r.energy_wh_delta,
                "comfort_score": r.comfort_score,
                "dht_valid": r.dht_valid,
                "ldr_valid": r.ldr_valid,
                "sound_valid": r.sound_valid,
                "current_valid": r.current_valid,
                "data_quality_status": r.data_quality_status,
                "validation_notes": r.validation_notes,
            }
            for r in rows
        ],
    }


@app.get("/api/v1/occupancy")
def get_occupancy(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    status, last_motion = get_mode_occupancy_state(db, classroom.id, m)
    records = (
        db.query(OccupancyRecord)
        .filter(OccupancyRecord.classroom_id == classroom.id, OccupancyRecord.mode == m)
        .order_by(OccupancyRecord.started_at.desc(), OccupancyRecord.id.desc())
        .limit(limit)
        .all()
    )
    now = datetime.utcnow()
    today_start = datetime(now.year, now.month, now.day)
    active_sec_today = 0
    free_sec_today = 0
    for rec in records:
        if rec.started_at >= today_start or (rec.ended_at and rec.ended_at >= today_start):
            dur = rec.duration_sec if rec.duration_sec is not None else max(0, int((now - rec.started_at).total_seconds()))
            if rec.status == "ACTIVE":
                active_sec_today += dur
            else:
                free_sec_today += dur

    current_session_sec = 0
    if records and records[0].ended_at is None:
        current_session_sec = max(0, int((now - records[0].started_at).total_seconds()))

    presence_label = (
        "STUDENTS PRESENT"
        if status == "ACTIVE"
        else ("CLASSROOM FREE (NO STUDENTS)" if status == "INACTIVE" else "UNKNOWN")
    )

    return {
        "mode": m,
        "classroom_code": classroom.code,
        "current_status": status,
        "presence_label": presence_label,
        "current_session_sec": current_session_sec,
        "today_active_minutes": round(active_sec_today / 60.0, 1),
        "today_free_minutes": round(free_sec_today / 60.0, 1),
        "last_motion_at": last_motion.isoformat() if last_motion else None,
        "timeout_sec": classroom.occupancy_timeout_sec,
        "note": "PIR/motion sensors detect student presence/movement (ACTIVE vs FREE), not exact student headcount.",
        "history": [
            {
                "id": rec.id,
                "status": rec.status,
                "started_at": rec.started_at.isoformat(),
                "ended_at": rec.ended_at.isoformat() if rec.ended_at else None,
                "last_motion_at": rec.last_motion_at.isoformat() if rec.last_motion_at else None,
                "duration_sec": rec.duration_sec,
                "trigger_source": rec.trigger_source,
            }
            for rec in records
        ],
    }


@app.get("/api/v1/energy")
def get_energy_analytics(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    q = db.query(EnergyConsumption).filter(
        EnergyConsumption.classroom_id == classroom.id,
        EnergyConsumption.mode == m,
    )
    if start:
        q = q.filter(EnergyConsumption.recorded_at >= start)
    if end:
        q = q.filter(EnergyConsumption.recorded_at <= end)

    rows = q.order_by(EnergyConsumption.recorded_at.desc(), EnergyConsumption.id.desc()).limit(limit).all()
    rows = list(reversed(rows))

    now = datetime.utcnow()
    today_start = datetime(now.year, now.month, now.day)
    week_start = today_start - timedelta(days=7)

    daily_kwh = (
        db.query(func.coalesce(func.sum(EnergyConsumption.energy_kwh_interval), 0.0))
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == m,
            EnergyConsumption.recorded_at >= today_start,
        )
        .scalar()
    )
    weekly_kwh = (
        db.query(func.coalesce(func.sum(EnergyConsumption.energy_kwh_interval), 0.0))
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == m,
            EnergyConsumption.recorded_at >= week_start,
        )
        .scalar()
    )

    latest = rows[-1] if rows else None
    return {
        "mode": m,
        "classroom_code": classroom.code,
        "nominal_voltage_v": classroom.nominal_voltage_v,
        "supply_type": classroom.supply_type,
        "latest": {
            "current_a": latest.current_a if latest else None,
            "voltage_v": latest.voltage_v if latest else None,
            "power_w": latest.power_w if latest else None,
            "cumulative_kwh": latest.cumulative_kwh if latest else 0.0,
            "recorded_at": latest.recorded_at.isoformat() if latest else None,
        },
        "today_kwh": round(float(daily_kwh or 0.0), 6),
        "last_7d_kwh": round(float(weekly_kwh or 0.0), 6),
        "series": [
            {
                "id": r.id,
                "recorded_at": r.recorded_at.isoformat(),
                "current_a": r.current_a,
                "voltage_v": r.voltage_v,
                "power_w": r.power_w,
                "energy_kwh_interval": r.energy_kwh_interval,
                "cumulative_kwh": r.cumulative_kwh,
                "is_occupied": r.is_occupied,
                "anomaly_score": r.anomaly_score,
                "is_anomaly": r.is_anomaly,
                "ai_status": r.ai_status,
                "anomaly_reason": r.anomaly_reason,
            }
            for r in rows
        ],
    }


@app.get("/api/v1/anomalies")
def get_anomalies(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    min_samples = int(get_system_setting(db, "ai_min_samples", str(get_settings().min_samples_for_ai)))

    valid_count = (
        db.query(EnergyConsumption)
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == m,
            EnergyConsumption.power_w.isnot(None),
        )
        .count()
    )
    anomalies = (
        db.query(EnergyConsumption)
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == m,
            EnergyConsumption.is_anomaly.is_(True),
        )
        .order_by(EnergyConsumption.recorded_at.desc())
        .limit(200)
        .all()
    )
    return {
        "mode": m,
        "classroom_code": classroom.code,
        "model": "Scikit-learn IsolationForest",
        "valid_samples": valid_count,
        "min_samples_required": min_samples,
        "model_ready": valid_count >= min_samples,
        "anomalies": [
            {
                "id": a.id,
                "recorded_at": a.recorded_at.isoformat(),
                "power_w": a.power_w,
                "current_a": a.current_a,
                "is_occupied": a.is_occupied,
                "anomaly_score": a.anomaly_score,
                "reason": a.anomaly_reason,
            }
            for a in anomalies
        ],
    }


@app.post("/api/v1/anomalies/retrain")
def trigger_retrain(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    min_samples = int(get_system_setting(db, "ai_min_samples", str(get_settings().min_samples_for_ai)))
    contamination = float(get_system_setting(db, "ai_contamination", str(get_settings().ai_contamination)))
    return retrain_and_score_history(db, classroom, mode=m, min_samples=min_samples, contamination=contamination)


@app.get("/api/v1/comfort")
def get_comfort_analysis(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    latest = (
        db.query(SensorReading)
        .filter(SensorReading.classroom_id == classroom.id, SensorReading.mode == m)
        .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
        .first()
    )
    if not latest:
        return {
            "mode": m,
            "classroom_code": classroom.code,
            "overall_score": None,
            "status": "UNAVAILABLE",
            "temp_score": None,
            "humidity_score": None,
            "light_score": None,
            "weights": {"temperature": 0.45, "humidity": 0.30, "light": 0.25},
            "suggestions": ["No sensor readings received yet in this mode."],
            "disclaimer": COMFORT_DISCLAIMER,
        }

    breakdown = compute_comfort_score(
        classroom=classroom,
        temperature_c=latest.temperature_c if latest.dht_valid else None,
        humidity_pct=latest.humidity_pct if latest.dht_valid else None,
        ldr_raw=latest.ldr_raw if latest.ldr_valid else None,
        estimated_lux=latest.estimated_lux if latest.ldr_valid else None,
    )
    return {
        "mode": m,
        "classroom_code": classroom.code,
        "recorded_at": latest.recorded_at.isoformat(),
        "overall_score": breakdown.overall_score,
        "status": breakdown.status,
        "temp_score": breakdown.temp_score,
        "humidity_score": breakdown.humidity_score,
        "light_score": breakdown.light_score,
        "weights": breakdown.weights,
        "suggestions": breakdown.suggestions,
        "disclaimer": breakdown.disclaimer,
        "inputs": {
            "temperature_c": latest.temperature_c,
            "humidity_pct": latest.humidity_pct,
            "ldr_raw": latest.ldr_raw,
            "estimated_lux": latest.estimated_lux,
        },
    }


@app.get("/api/v1/recommendations")
def get_recommendations(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    include_dismissed: bool = False,
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    q = db.query(Recommendation).filter(
        Recommendation.classroom_id == classroom.id,
        Recommendation.mode == m,
    )
    if not include_dismissed:
        q = q.filter(Recommendation.is_dismissed.is_(False))
    rows = q.order_by(Recommendation.updated_at.desc()).limit(100).all()
    return {
        "mode": m,
        "recommendations": [
            {
                "id": r.id,
                "rule_code": r.rule_code,
                "category": r.category,
                "priority": r.priority,
                "title": r.title,
                "description": r.description,
                "evidence_summary": r.evidence_summary,
                "estimated_impact": r.estimated_impact,
                "is_dismissed": r.is_dismissed,
                "updated_at": r.updated_at.isoformat(),
            }
            for r in rows
        ],
    }


@app.post("/api/v1/recommendations/{rec_id}/dismiss")
def dismiss_recommendation(rec_id: int, db: Session = Depends(get_db)):
    rec = db.query(Recommendation).filter(Recommendation.id == rec_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    rec.is_dismissed = True
    return {"status": "dismissed", "id": rec_id}


@app.get("/api/v1/alerts")
def get_alerts(
    mode: Literal["LIVE", "DEMO"] | None = None,
    category: str | None = None,
    include_resolved: bool = True,
    db: Session = Depends(get_db),
):
    m = _active_mode(db, mode)
    q = db.query(Alert).filter(Alert.mode == m)
    if category and category != "ALL":
        q = q.filter(Alert.category == category)
    if not include_resolved:
        q = q.filter(Alert.is_resolved.is_(False))
    rows = q.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(200).all()
    return {
        "mode": m,
        "unread_count": sum(1 for a in rows if not a.is_read and not a.is_resolved),
        "alerts": [
            {
                "id": a.id,
                "classroom_id": a.classroom_id,
                "device_id": a.device_id,
                "category": a.category,
                "severity": a.severity,
                "rule_code": a.rule_code,
                "title": a.title,
                "description": a.description,
                "suggested_action": a.suggested_action,
                "is_read": a.is_read,
                "is_resolved": a.is_resolved,
                "created_at": a.created_at.isoformat(),
                "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
            }
            for a in rows
        ],
    }


@app.post("/api/v1/alerts/{alert_id}/read")
def mark_alert_read(alert_id: int, is_read: bool = True, db: Session = Depends(get_db)):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.is_read = is_read
    return {"status": "updated", "id": alert_id, "is_read": is_read}


@app.post("/api/v1/alerts/mark-all-read")
def mark_all_alerts_read(mode: Literal["LIVE", "DEMO"] | None = None, db: Session = Depends(get_db)):
    m = _active_mode(db, mode)
    db.query(Alert).filter(Alert.mode == m, Alert.is_read.is_(False)).update({"is_read": True})
    return {"status": "ok", "mode": m}


@app.post("/api/v1/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.is_resolved = True
    alert.is_read = True
    alert.resolved_at = datetime.utcnow()
    return {"status": "resolved", "id": alert_id}


@app.get("/api/v1/devices")
def get_devices(mode: Literal["LIVE", "DEMO"] | None = None, db: Session = Depends(get_db)):
    m = _active_mode(db, mode)
    rows = db.query(Device).filter(Device.mode == m).all()
    if not rows and m == "LIVE":
        rows = db.query(Device).filter(Device.mode == "LIVE").all()
    rows.sort(
        key=lambda d: (d.connection_status == "ONLINE", d.last_seen_at or datetime.min, d.id),
        reverse=True,
    )
    return {
        "mode": m,
        "sensor_specs": {k: vars(v) for k, v in CURRENT_SENSOR_SPECS.items()},
        "devices": [
            {
                "device_id": d.device_id,
                "classroom_id": d.classroom_id,
                "board_type": d.board_type,
                "firmware_version": d.firmware_version,
                "current_sensor_model": d.current_sensor_model,
                "current_zero_offset_mv": d.current_zero_offset_mv,
                "ldr_mode": d.ldr_mode,
                "sound_mode": d.sound_mode,
                "wifi_ssid": d.wifi_ssid,
                "wifi_rssi": d.wifi_rssi,
                "ip_address": d.ip_address,
                "uptime_sec": d.uptime_sec,
                "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
                "last_telemetry_at": d.last_telemetry_at.isoformat() if d.last_telemetry_at else None,
                "connection_status": d.connection_status,
                "dht_status": d.dht_status,
                "ldr_status": d.ldr_status,
                "pir_status": d.pir_status,
                "sound_status": d.sound_status,
                "current_sensor_status": d.current_sensor_status,
                "pin_config": d.pin_config_json,
                "diagnostics": d.diagnostics_json,
                "mode": d.mode,
            }
            for d in rows
        ],
    }


# ------------------------------------------------------------------------------
# Settings, Mode Switching, & DEMO Mode Endpoints
# ------------------------------------------------------------------------------

@app.get("/api/v1/settings")
def get_all_settings(classroom_code: str | None = None, db: Session = Depends(get_db)):
    classroom = _resolve_classroom(db, classroom_code)
    sys_rows = db.query(SystemSetting).all()
    return {
        "system_settings": {r.setting_key: r.setting_value for r in sys_rows},
        "classroom": {
            "code": classroom.code,
            "name": classroom.name,
            "building": classroom.building,
            "floor": classroom.floor,
            "capacity": classroom.capacity,
            "nominal_voltage_v": classroom.nominal_voltage_v,
            "supply_type": classroom.supply_type,
            "power_factor": classroom.power_factor,
            "standby_power_threshold_w": classroom.standby_power_threshold_w,
            "comfort_temp_min": classroom.comfort_temp_min,
            "comfort_temp_max": classroom.comfort_temp_max,
            "comfort_humidity_min": classroom.comfort_humidity_min,
            "comfort_humidity_max": classroom.comfort_humidity_max,
            "comfort_lux_min": classroom.comfort_lux_min,
            "ldr_raw_min": classroom.ldr_raw_min,
            "noise_raw_threshold": classroom.noise_raw_threshold,
            "noise_db_threshold": classroom.noise_db_threshold,
            "occupancy_timeout_sec": classroom.occupancy_timeout_sec,
        },
        "current_sensor_models": {k: vars(v) for k, v in CURRENT_SENSOR_SPECS.items()},
    }


@app.post("/api/v1/settings/mode")
def set_app_mode(req: ModeUpdateRequest, db: Session = Depends(get_db)):
    global _last_known_mode
    row = db.query(SystemSetting).filter(SystemSetting.setting_key == "app_mode").first()
    if not row:
        row = SystemSetting(setting_key="app_mode", setting_value=req.mode)
        db.add(row)
    else:
        row.setting_value = req.mode
    _last_known_mode = req.mode
    return {"status": "ok", "app_mode": req.mode}


@app.put("/api/v1/settings/classroom/{classroom_code}")
def update_classroom_settings(
    classroom_code: str,
    req: ClassroomUpdateRequest,
    db: Session = Depends(get_db),
):
    classroom = _resolve_classroom(db, classroom_code)
    updates = req.model_dump(exclude_none=True)
    for field_name, val in updates.items():
        setattr(classroom, field_name, val)
    return {"status": "updated", "classroom_code": classroom.code}


@app.post("/api/v1/demo/seed")
def seed_demo_data(classroom_code: str = "CR-101", count: int = 48, db: Session = Depends(get_db)):
    """Populate realistic DEMO baseline readings strictly under mode='DEMO'."""
    classroom = _resolve_classroom(db, classroom_code)
    created = seed_demo_baseline(db, classroom, process_telemetry, count=count)
    return {"status": "ok", "mode": "DEMO", "created_records": created}


@app.post("/api/v1/demo/trigger")
def trigger_demo_scenario(req: DemoScenarioRequest, db: Session = Depends(get_db)):
    """Generate one or more live simulated ticks in DEMO mode without touching LIVE data."""
    classroom = _resolve_classroom(db, req.classroom_code)
    results = []
    base_time = datetime.utcnow()
    for i in range(req.ticks):
        ts = base_time - timedelta(seconds=(req.ticks - 1 - i) * 5)
        payload = build_demo_payload(classroom, req.scenario, ts)
        res = process_telemetry(db, payload, mode="DEMO", commit_each=False)
        results.append(res)
    return {"status": "ok", "mode": "DEMO", "scenario": req.scenario, "count": len(results), "latest": results[-1]}


@app.delete("/api/v1/demo/reset")
def reset_demo_data(db: Session = Depends(get_db)):
    """Clear all DEMO records without affecting any LIVE hardware telemetry."""
    db.query(NotificationLog).filter(NotificationLog.mode == "DEMO").delete()
    db.query(AnomalyRecord).filter(AnomalyRecord.mode == "DEMO").delete()
    db.query(EnergyConsumption).filter(EnergyConsumption.mode == "DEMO").delete()
    db.query(SensorReading).filter(SensorReading.mode == "DEMO").delete()
    db.query(OccupancyRecord).filter(OccupancyRecord.mode == "DEMO").delete()
    db.query(Alert).filter(Alert.mode == "DEMO").delete()
    db.query(Recommendation).filter(Recommendation.mode == "DEMO").delete()
    db.query(Device).filter(Device.mode == "DEMO").delete()
    return {"status": "reset", "mode": "DEMO"}


# ------------------------------------------------------------------------------
# Executive Command Center, Waste, Efficiency, Fleet, Assistant & Reports
# ------------------------------------------------------------------------------

@app.get("/api/v1/executive")
def get_executive_overview(
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    """Campus-wide management KPIs, Intelligence Summary, and Multi-Classroom Fleet."""
    m = _active_mode(db, mode)
    return build_executive_overview(db, mode=m)


@app.get("/api/v1/energy/waste")
def get_energy_waste(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    """Detailed Energy Waste Detection rules and cost analysis."""
    m = _active_mode(db, mode)
    if classroom_code:
        classroom = _resolve_classroom(db, classroom_code)
        return {
            "classroom": compute_classroom_waste(db, classroom, mode=m),
            "campus": compute_campus_waste_summary(db, mode=m),
        }
    return {"campus": compute_campus_waste_summary(db, mode=m)}


@app.get("/api/v1/energy/efficiency")
def get_energy_efficiency(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    """Return documented Energy Efficiency Index (separate from Comfort Score)."""
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    return compute_energy_efficiency_score(db, classroom, mode=m)


@app.get("/api/v1/classrooms")
def list_classrooms(
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    """List all monitored classrooms with live/demo status, device binding, and metrics."""
    m = _active_mode(db, mode)
    return build_executive_overview(db, mode=m)["fleet"]


@app.post("/api/v1/classrooms")
def create_classroom(req: ClassroomCreateRequest, db: Session = Depends(get_db)):
    """Create a new classroom and bind a dedicated ESP32 device identifier (1-to-1)."""
    code = req.code.strip().upper()
    if db.query(Classroom).filter(Classroom.code == code).first():
        raise HTTPException(status_code=409, detail=f"Classroom {code} already exists")

    classroom = Classroom(
        code=code,
        name=req.name.strip(),
        building=req.building.strip(),
        floor=req.floor.strip(),
        capacity=req.capacity,
        nominal_voltage_v=req.nominal_voltage_v,
        supply_type=req.supply_type,
        standby_power_threshold_w=req.standby_power_threshold_w,
    )
    db.add(classroom)
    db.flush()

    dev_id = (req.device_id or f"ESP32-{code}-01").strip()
    if db.query(Device).filter(Device.device_id == dev_id).first():
        raise HTTPException(status_code=409, detail=f"Device ID {dev_id} is already assigned to another classroom")

    db.add(
        Device(
            device_id=dev_id,
            classroom_id=classroom.id,
            current_sensor_model=req.current_sensor_model,
            connection_status="NEVER_CONNECTED",
            mode="LIVE",
        )
    )
    return {"status": "created", "classroom_code": code, "device_id": dev_id}


@app.delete("/api/v1/classrooms/{classroom_code}")
def delete_classroom(classroom_code: str, db: Session = Depends(get_db)):
    """Remove a classroom (prevents removing the last remaining classroom)."""
    total = db.query(Classroom).count()
    if total <= 1:
        raise HTTPException(status_code=400, detail="Cannot delete the last remaining classroom")
    classroom = _resolve_classroom(db, classroom_code)
    db.delete(classroom)
    return {"status": "deleted", "classroom_code": classroom_code}


@app.post("/api/v1/devices/register")
def register_or_reassign_device(req: DeviceRegisterRequest, db: Session = Depends(get_db)):
    """Register an ESP32 node and assign it exclusively to one classroom."""
    classroom = _resolve_classroom(db, req.classroom_code)
    dev = db.query(Device).filter(Device.device_id == req.device_id).first()
    if not dev:
        dev = Device(device_id=req.device_id, classroom_id=classroom.id, mode="LIVE")
        db.add(dev)
    dev.classroom_id = classroom.id
    dev.board_type = req.board_type
    dev.firmware_version = req.firmware_version
    dev.current_sensor_model = req.current_sensor_model
    dev.ldr_mode = req.ldr_mode
    dev.sound_mode = req.sound_mode
    return {"status": "registered", "device_id": dev.device_id, "classroom_code": classroom.code}


@app.post("/api/v1/settings/system")
def update_system_preferences(req: SystemTariffRequest, db: Session = Depends(get_db)):
    """Update validated global settings (tariff, currency, ML sensitivity, interval, theme)."""
    mapping = {
        "electricity_tariff_per_kwh": req.electricity_tariff_per_kwh,
        "currency_symbol": req.currency_symbol,
        "ai_contamination": req.ai_contamination,
        "telemetry_interval_sec": req.telemetry_interval_sec,
        "ui_theme": req.ui_theme,
    }
    for key, val in mapping.items():
        if val is None:
            continue
        row = db.query(SystemSetting).filter(SystemSetting.setting_key == key).first()
        if not row:
            db.add(SystemSetting(setting_key=key, setting_value=str(val)))
        else:
            row.setting_value = str(val)
    return {"status": "updated"}


@app.post("/api/v1/demo/seed-fleet")
def seed_multi_classroom_demo_fleet(db: Session = Depends(get_db)):
    """Create sample campus classrooms (CR-101, CR-102, LAB-201) and seed DEMO scenarios."""
    samples = [
        ("CR-102", "Lecture Hall 102", "Engineering Block A", "1st Floor", 80, "empty_waste"),
        ("LAB-201", "AI & IoT Lab 201", "Innovation Wing", "2nd Floor", 45, "hot_humid_noisy"),
    ]
    for code, name, bldg, floor, cap, _ in samples:
        c = db.query(Classroom).filter(Classroom.code == code).first()
        if not c:
            c = Classroom(code=code, name=name, building=bldg, floor=floor, capacity=cap)
            db.add(c)
            db.flush()
            db.add(
                Device(
                    device_id=f"ESP32-{code}-01",
                    classroom_id=c.id,
                    connection_status="NEVER_CONNECTED",
                    mode="LIVE",
                )
            )

    total_created = 0
    for code, _, _, _, _, tail_scenario in [("CR-101", "", "", "", 60, "normal_occupied"), *samples]:
        c = db.query(Classroom).filter(Classroom.code == code).first()
        total_created += seed_demo_baseline(db, c, process_telemetry, count=40)
        ts_now = datetime.utcnow()
        process_telemetry(db, build_demo_payload(c, tail_scenario, ts_now), mode="DEMO", commit_each=False)
        if code == "CR-102":
            process_telemetry(
                db,
                build_demo_payload(c, "energy_spike_anomaly", ts_now + timedelta(seconds=2)),
                mode="DEMO",
                commit_each=False,
            )

    return {"status": "ok", "mode": "DEMO", "seeded_points": total_created}


@app.post("/api/v1/assistant/ask")
def ask_ai_assistant(req: AssistantQueryRequest, db: Session = Depends(get_db)):
    """Answer user questions using deterministic queries over live DB & ML state."""
    m = _active_mode(db, req.mode)
    return answer_classroom_question(
        db,
        question=req.question,
        classroom_code=req.classroom_code,
        mode=m,
    )


@app.get("/api/v1/reports/download")
def download_professional_report(
    report_type: Literal[
        "daily_classroom",
        "weekly_energy",
        "monthly_environmental",
        "ai_anomaly",
        "hardware_health",
    ] = "daily_classroom",
    fmt: Literal["pdf", "csv"] = "pdf",
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    """Generate branded PDF or CSV report for the requested reporting scope."""
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    data = generate_report_data(db, classroom, report_type=report_type, mode=m)
    filename = f"{classroom.code}_{report_type}_{m.lower()}.{fmt}"

    if fmt == "csv":
        content = export_report_csv(data)
        return Response(
            content=content,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    content = export_report_pdf(data)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ------------------------------------------------------------------------------
# Teacher SMS & WhatsApp Presence Notification Endpoints
# ------------------------------------------------------------------------------

@app.get("/api/v1/notifications")
def get_teacher_notifications(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    limit: int = Query(default=30, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Return teacher SMS/WhatsApp settings (phone masked) and recent delivery logs."""
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    settings = get_settings()

    phone_raw = (get_system_setting(db, "teacher_phone", settings.teacher_phone) or settings.teacher_phone).replace(" ", "").replace("-", "")
    channel = get_system_setting(db, "notify_channel", settings.notify_channel)
    ntfy_topic = get_system_setting(db, "ntfy_topic", "") or (settings.ntfy_topic or "")
    callmebot_key = get_system_setting(db, "callmebot_api_key", "") or (settings.callmebot_api_key or "")
    tg_token = get_system_setting(db, "telegram_bot_token", "") or (settings.telegram_bot_token or "")
    tg_chat = get_system_setting(db, "telegram_chat_id", "") or (settings.telegram_chat_id or "")
    webhook_url = get_system_setting(db, "notification_webhook_url", "") or (settings.notification_webhook_url or "")

    provider_ready = False
    if channel == "NTFY_PUSH":
        provider_ready = bool(ntfy_topic.strip())
    elif channel == "TELEGRAM_BOT":
        provider_ready = bool(tg_token.strip() and tg_chat.strip())
    elif channel in ("WHATSAPP_TWILIO", "SMS_TWILIO"):
        provider_ready = bool(settings.twilio_account_sid and settings.twilio_auth_token and phone_raw)
    elif channel == "WHATSAPP_CALLMEBOT":
        provider_ready = bool(callmebot_key.strip() and phone_raw)
    elif channel == "WEBHOOK":
        provider_ready = bool(webhook_url.strip())

    logs = (
        db.query(NotificationLog)
        .filter(NotificationLog.classroom_id == classroom.id, NotificationLog.mode == m)
        .order_by(NotificationLog.created_at.desc(), NotificationLog.id.desc())
        .limit(limit)
        .all()
    )
    return {
        "mode": m,
        "classroom_code": classroom.code,
        "config": {
            "teacher_name": get_system_setting(db, "teacher_name", settings.teacher_name),
            "teacher_phone_masked": mask_phone(phone_raw),
            "teacher_phone_digits": "".join(ch for ch in phone_raw if ch.isdigit()),
            "teacher_phone_set": bool(phone_raw.strip()),
            "notify_channel": channel,
            "notify_on_free": get_system_setting(db, "notify_on_free", "true").lower() == "true",
            "notify_on_presence": get_system_setting(db, "notify_on_presence", "true").lower() == "true",
            "notify_on_idle_waste": get_system_setting(db, "notify_on_idle_waste", "true").lower() == "true",
            "notify_cooldown_sec": int(get_system_setting(db, "notify_cooldown_sec", "300") or "300"),
            "ntfy_topic": ntfy_topic,
            "callmebot_key_set": bool(callmebot_key.strip()),
            "telegram_chat_id": tg_chat,
            "telegram_token_set": bool(tg_token.strip()),
            "webhook_url_set": bool(webhook_url.strip()),
            "provider_ready": provider_ready,
        },
        "logs": [
            {
                "id": log.id,
                "event_type": log.event_type,
                "channel": log.channel,
                "recipient_masked": log.recipient_masked,
                "message_body": log.message_body,
                "delivery_status": log.delivery_status,
                "provider_response": log.provider_response,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs
        ],
    }


@app.post("/api/v1/notifications/settings")
def update_teacher_notification_settings(
    req: TeacherNotificationConfigRequest,
    db: Session = Depends(get_db),
):
    """Save teacher contact & SMS/WhatsApp trigger settings."""
    updates = {
        "teacher_name": req.teacher_name,
        "teacher_phone": req.teacher_phone.replace(" ", "").replace("-", "") if req.teacher_phone is not None else None,
        "notify_channel": req.notify_channel,
        "notify_on_free": str(req.notify_on_free).lower() if req.notify_on_free is not None else None,
        "notify_on_presence": str(req.notify_on_presence).lower() if req.notify_on_presence is not None else None,
        "notify_on_idle_waste": str(req.notify_on_idle_waste).lower() if req.notify_on_idle_waste is not None else None,
        "notify_cooldown_sec": str(req.notify_cooldown_sec) if req.notify_cooldown_sec is not None else None,
        "ntfy_topic": req.ntfy_topic.strip() if req.ntfy_topic is not None else None,
        "callmebot_api_key": req.callmebot_api_key.strip() if req.callmebot_api_key else None,
        "telegram_bot_token": req.telegram_bot_token.strip() if req.telegram_bot_token else None,
        "telegram_chat_id": req.telegram_chat_id.strip() if req.telegram_chat_id is not None else None,
        "notification_webhook_url": req.notification_webhook_url.strip() if req.notification_webhook_url else None,
    }
    for k, v in updates.items():
        if v is None:
            continue
        row = db.query(SystemSetting).filter(SystemSetting.setting_key == k).first()
        if not row:
            db.add(SystemSetting(setting_key=k, setting_value=v))
        else:
            row.setting_value = v
    return {"status": "updated"}


@app.post("/api/v1/notifications/test")
def send_test_teacher_notification(
    req: TestNotificationRequest,
    db: Session = Depends(get_db),
):
    """Send an immediate test SMS / WhatsApp message to the configured teacher."""
    m = _active_mode(db, None)
    classroom = _resolve_classroom(db, req.classroom_code)
    latest = (
        db.query(SensorReading)
        .filter(SensorReading.classroom_id == classroom.id, SensorReading.mode == m)
        .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
        .first()
    )
    entry = dispatch_teacher_notification(
        db,
        classroom=classroom,
        event_type=req.event_type,
        now=datetime.utcnow(),
        mode=m,
        power_w=latest.power_w if latest else None,
        force_send=True,
    )
    db.flush()
    return {
        "status": entry.delivery_status if entry else "SKIPPED",
        "channel": entry.channel if entry else "",
        "recipient_masked": entry.recipient_masked if entry else "",
        "message_body": entry.message_body if entry else "",
        "provider_response": entry.provider_response if entry else "",
    }


@app.post("/api/v1/notifications/telegram/detect-chat")
def detect_telegram_chat_id(
    req: TelegramDetectRequest,
    db: Session = Depends(get_db),
):
    """Auto-detect the user's Telegram Chat ID via getUpdates and connect TELEGRAM_BOT."""
    import requests as _req

    settings = get_settings()
    token = (req.telegram_bot_token or "").strip()
    if not token:
        token = get_system_setting(db, "telegram_bot_token", "").strip() or (settings.telegram_bot_token or "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="Paste your Telegram Bot Token from @BotFather first.")

    try:
        resp = _req.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=8)
    except _req.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Telegram API error: {exc}") from exc

    if resp.status_code != 200:
        raise HTTPException(status_code=400, detail=f"Invalid Bot Token or Telegram error (HTTP {resp.status_code}).")

    updates = resp.json().get("result", [])
    chat_id = None
    chat_label = ""
    for item in reversed(updates):
        msg = item.get("message") or item.get("edited_message") or item.get("channel_post") or item.get("my_chat_member") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None:
            chat_id = str(chat["id"])
            chat_label = chat.get("username") or chat.get("first_name") or chat.get("title") or chat_id
            break

    if not chat_id:
        return {
            "detected": False,
            "message": "No message found yet. Open your bot in Telegram, tap Start (or send 'hi'), then click Auto-Detect again.",
        }

    for k, v in [
        ("telegram_bot_token", token),
        ("telegram_chat_id", chat_id),
        ("notify_channel", "TELEGRAM_BOT"),
    ]:
        row = db.query(SystemSetting).filter(SystemSetting.setting_key == k).first()
        if not row:
            db.add(SystemSetting(setting_key=k, setting_value=v))
        else:
            row.setting_value = v

    test_sent = False
    try:
        send_r = _req.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": "Smart Classroom Monitor connected! Live classroom & presence alerts will arrive here.",
            },
            timeout=8,
        )
        test_sent = 200 <= send_r.status_code < 300
    except _req.RequestException:
        test_sent = False

    return {
        "detected": True,
        "chat_id": chat_id,
        "chat_label": chat_label,
        "notify_channel": "TELEGRAM_BOT",
        "test_sent": test_sent,
        "message": f"Connected to Telegram ({chat_label}, chat {chat_id})!" + (" Confirmation sent." if test_sent else ""),
    }


# ------------------------------------------------------------------------------
# Live Camera Student Presence Training & Detection Endpoints
# ------------------------------------------------------------------------------

@app.get("/api/v1/camera/status")
def camera_model_status(
    classroom_code: str | None = None,
    db: Session = Depends(get_db),
):
    """Return camera training sample counts and trained model readiness."""
    classroom = _resolve_classroom(db, classroom_code)
    return get_camera_model_status(db, classroom)


@app.post("/api/v1/camera/sample")
def upload_camera_training_sample(
    req: CameraSampleRequest,
    db: Session = Depends(get_db),
):
    """Save a labeled EMPTY or STUDENTS_PRESENT frame for training."""
    classroom = _resolve_classroom(db, req.classroom_code)
    try:
        img_bytes = decode_base64_image(req.image_base64)
        return add_camera_training_sample(db, classroom, label=req.label, image_bytes=img_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid camera image: {exc}") from exc


@app.post("/api/v1/camera/train")
def train_camera_presence_model(
    classroom_code: str = "CR-101",
    db: Session = Depends(get_db),
):
    """Train RandomForest student presence classifier on stored camera samples."""
    classroom = _resolve_classroom(db, classroom_code)
    return train_camera_model(db, classroom)


@app.post("/api/v1/camera/detect")
def detect_camera_presence(
    req: CameraDetectRequest,
    db: Session = Depends(get_db),
):
    """Run live student detection, update occupancy, and text teacher when students are present/free."""
    m = _active_mode(db, req.mode)
    classroom = _resolve_classroom(db, req.classroom_code)
    img_bytes = decode_base64_image(req.image_base64) if req.image_base64 else None
    if img_bytes is None and req.persons_detected is None:
        raise HTTPException(status_code=400, detail="Provide image_base64 or persons_detected")
    return evaluate_camera_detection(
        db,
        classroom=classroom,
        mode=m,
        image_bytes=img_bytes,
        persons_detected=req.persons_detected,
        send_alert=req.send_alert,
    )


@app.delete("/api/v1/camera/reset")
def reset_camera_samples(
    classroom_code: str = "CR-101",
    db: Session = Depends(get_db),
):
    """Clear stored camera training samples and model."""
    classroom = _resolve_classroom(db, classroom_code)
    return reset_camera_training(db, classroom)


# ------------------------------------------------------------------------------
# Live Hardware Auto-Detection & Component Binding Endpoints
# ------------------------------------------------------------------------------

@app.get("/api/v1/hardware/scan")
def scan_live_hardware(
    classroom_code: str | None = None,
    db: Session = Depends(get_db),
):
    """Scan local USB serial ports, active ESP32 telemetry, and per-component detection status."""
    classroom = _resolve_classroom(db, classroom_code)

    usb_ports: list[dict] = []
    usb_scan_supported = True
    try:
        import serial.tools.list_ports

        for p in serial.tools.list_ports.comports():
            desc = f"{p.description or ''} {p.manufacturer or ''} {p.hwid or ''}".lower()
            esp_likely = any(k in desc for k in ("cp210", "ch340", "ch910", "silicon labs", "uart", "esp32", "jtag", "usb serial"))
            usb_ports.append(
                {
                    "port": p.device,
                    "description": p.description or "USB Serial Device",
                    "manufacturer": p.manufacturer or "Unknown",
                    "esp32_likely": esp_likely,
                }
            )
    except ImportError:
        usb_scan_supported = False

    dev = _pick_primary_device(db, classroom.id, "LIVE")
    latest_live = (
        db.query(SensorReading)
        .filter(SensorReading.classroom_id == classroom.id, SensorReading.mode == "LIVE")
        .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
        .first()
    )
    cam_status = get_camera_model_status(db, classroom)
    dht_model = get_system_setting(db, "dht_model", "DHT11")
    lm393_role = get_system_setting(db, "lm393_role", "PIR")

    esp_online = bool(dev and dev.connection_status == "ONLINE")
    if esp_online and dev and dev.ip_address:
        conn_label = dev.ip_address if str(dev.ip_address).startswith("USB") else f"Wi-Fi ({dev.ip_address})"
    elif usb_ports:
        conn_label = usb_ports[0]["port"]
    else:
        conn_label = "Unplugged"

    components = [
        {
            "component": "ESP32 Microcontroller",
            "detected": esp_online or any(u["esp32_likely"] for u in usb_ports),
            "status": dev.connection_status if dev else ("USB_DETECTED" if usb_ports else "NOT DETECTED"),
            "connection": conn_label,
            "configured_model": dev.board_type if dev else "ESP32-DevKit-V1",
        },
        {
            "component": f"Temperature & Humidity ({dht_model})",
            "detected": bool(latest_live and latest_live.dht_valid),
            "status": dev.dht_status if dev and dev.dht_status != "UNKNOWN" else "NOT DETECTED",
            "connection": "GPIO 4 (Digital)",
            "configured_model": dht_model,
        },
        {
            "component": f"Digital / Presence Sensor ({lm393_role})",
            "detected": bool(latest_live and (esp_online or latest_live.ldr_valid or latest_live.sound_valid or latest_live.motion_detected)),
            "status": (dev.pir_status if dev and dev.pir_status != "UNKNOWN" else "NOT DETECTED"),
            "connection": "GPIO 27 (Digital)",
            "configured_model": f"LM393 -> {lm393_role}",
        },
        {
            "component": f"Current Sensor ({dev.current_sensor_model if dev else 'ACS712_5A'})",
            "detected": bool(latest_live and latest_live.current_valid and latest_live.current_a is not None),
            "status": dev.current_sensor_status if dev and dev.current_sensor_status != "UNKNOWN" else "NOT CONFIGURED",
            "connection": "GPIO 34 / GPIO 32 (ADC1)",
            "configured_model": dev.current_sensor_model if dev else "ACS712_5A",
        },
        {
            "component": "Live Classroom Camera",
            "detected": cam_status["trained"] or (cam_status["empty_samples"] + cam_status["present_samples"] > 0),
            "status": "TRAINED" if cam_status["trained"] else "BROWSER_READY",
            "connection": "Browser Webcam / USB Cam",
            "configured_model": "COCO-SSD + RandomForest",
        },
    ]

    return {
        "classroom_code": classroom.code,
        "usb_scan_supported": usb_scan_supported,
        "usb_ports": usb_ports,
        "dht_model": dht_model,
        "lm393_role": lm393_role,
        "device_id": dev.device_id if dev else "ESP32_CLASSROOM_01",
        "current_sensor_model": dev.current_sensor_model if dev else "ACS712_5A",
        "ldr_mode": dev.ldr_mode if dev else "ANALOG",
        "sound_mode": dev.sound_mode if dev else "DIGITAL",
        "pin_config": dev.pin_config_json if dev and dev.pin_config_json else {"dht_gpio": 4, "lm393_gpio": 27, "current_gpio": 34},
        "components": components,
    }


@app.post("/api/v1/hardware/component/bind")
def bind_hardware_component(
    req: HardwareComponentBindRequest,
    db: Session = Depends(get_db),
):
    """Connect and configure any detected component role, model, and GPIO pins."""
    classroom = _resolve_classroom(db, req.classroom_code)
    dev = db.query(Device).filter(Device.device_id == req.device_id).first()
    if not dev:
        dev = Device(device_id=req.device_id, classroom_id=classroom.id, mode="LIVE")
        db.add(dev)

    dev.classroom_id = classroom.id
    dev.current_sensor_model = req.current_sensor_model
    dev.ldr_mode = req.ldr_mode
    dev.sound_mode = req.sound_mode
    if req.pin_config is not None:
        dev.pin_config_json = req.pin_config

    for k, v in [("dht_model", req.dht_model), ("lm393_role", req.lm393_role)]:
        row = db.query(SystemSetting).filter(SystemSetting.setting_key == k).first()
        if not row:
            db.add(SystemSetting(setting_key=k, setting_value=v))
        else:
            row.setting_value = v

    return {
        "status": "bound",
        "classroom_code": classroom.code,
        "device_id": dev.device_id,
        "dht_model": req.dht_model,
        "lm393_role": req.lm393_role,
        "current_sensor_model": req.current_sensor_model,
    }


@app.get("/api/v1/live-snapshot")
def get_live_snapshot(
    classroom_code: str | None = None,
    mode: Literal["LIVE", "DEMO"] | None = None,
    db: Session = Depends(get_db),
):
    """Single-request snapshot for smooth, zero-blink live dashboard updates."""
    m = _active_mode(db, mode)
    classroom = _resolve_classroom(db, classroom_code)
    code = classroom.code

    summary = get_overview_summary(mode=m, db=db)
    readings_data = get_readings(classroom_code=code, mode=m, limit=15, db=db)
    occupancy = get_occupancy(classroom_code=code, mode=m, limit=10, db=db)
    energy = get_energy_analytics(classroom_code=code, mode=m, limit=15, db=db)
    comfort = get_comfort_analysis(classroom_code=code, mode=m, db=db)
    anomalies = get_anomalies(classroom_code=code, mode=m, db=db)
    recommendations = get_recommendations(classroom_code=code, mode=m, db=db)
    alerts = get_alerts(mode=m, include_resolved=False, db=db)
    notifications = get_teacher_notifications(classroom_code=code, mode=m, limit=10, db=db)
    hardware_scan = scan_live_hardware(classroom_code=code, db=db)
    settings_data = get_all_settings(classroom_code=code, db=db)
    live_devices = get_devices(mode="LIVE", db=db)
    camera_status = get_camera_model_status(db, classroom)

    return {
        "active_mode": m,
        "classroom_code": code,
        "server_time_utc": datetime.utcnow().isoformat(),
        "summary": summary,
        "readings": readings_data.get("readings", []),
        "occupancy": occupancy,
        "energy": energy,
        "comfort": comfort,
        "anomalies": anomalies,
        "recommendations": recommendations.get("recommendations", []),
        "alerts": alerts,
        "notifications": notifications,
        "hardware_scan": hardware_scan,
        "settings": settings_data,
        "live_device": (live_devices.get("devices") or [None])[0],
        "camera_status": camera_status,
    }
