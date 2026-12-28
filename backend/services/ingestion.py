"""Unified telemetry ingestion pipeline for both LIVE ESP32 hardware and DEMO mode."""

from datetime import datetime
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import (
    AnomalyRecord,
    Classroom,
    Device,
    EnergyConsumption,
    SensorReading,
    SystemSetting,
)
from backend.schemas import TelemetryPayload
from backend.services.alerts import evaluate_alerts
from backend.services.anomaly_detection import evaluate_energy_anomaly
from backend.services.comfort import compute_comfort_score
from backend.services.energy import compute_electrical_metrics
from backend.services.notifications import dispatch_teacher_notification
from backend.services.occupancy import get_mode_occupancy_state, update_occupancy_state
from backend.services.recommendations import evaluate_recommendations
from backend.services.validation import validate_telemetry


def get_system_setting(db: Session, key: str, default: str) -> str:
    """Fetch a setting value from `system_settings` or return `default`."""
    row = db.query(SystemSetting).filter(SystemSetting.setting_key == key).first()
    return row.setting_value if row else default


def _get_or_create_classroom(db: Session, code: str) -> Classroom:
    classroom = db.query(Classroom).filter(Classroom.code == code).first()
    if classroom:
        return classroom
    settings = get_settings()
    classroom = Classroom(
        code=code,
        name=f"Smart Classroom {code}",
        occupancy_timeout_sec=settings.default_occupancy_timeout_sec,
    )
    db.add(classroom)
    db.flush()
    return classroom


def _get_or_create_device(
    db: Session, payload: TelemetryPayload, classroom: Classroom, mode: str
) -> Device:
    device = db.query(Device).filter(Device.device_id == payload.device_id).first()
    if not device:
        device = Device(
            device_id=payload.device_id,
            classroom_id=classroom.id,
            board_type=payload.board_type,
            firmware_version=payload.firmware_version,
            mode=mode,
        )
        db.add(device)
        db.flush()
    return device


def process_telemetry(
    db: Session,
    payload: TelemetryPayload,
    mode: str = "LIVE",
    commit_each: bool = True,
    notify: bool = True,
) -> dict:
    """Validate, store, analyze, and alert on a single telemetry packet."""
    settings = get_settings()
    now = payload.recorded_at or datetime.utcnow()

    classroom = _get_or_create_classroom(db, payload.classroom_code)
    device = _get_or_create_device(db, payload, classroom, mode)

    # Duplicate packet protection (protects against ESP32 HTTP retry duplicates)
    if payload.recorded_at is not None:
        dup = (
            db.query(SensorReading)
            .filter(
                SensorReading.device_id == device.device_id,
                SensorReading.mode == mode,
                SensorReading.recorded_at == now,
            )
            .first()
        )
        if dup:
            return {
                "status": "duplicate_skipped",
                "mode": mode,
                "reading_id": dup.id,
                "classroom_code": classroom.code,
                "device_id": device.device_id,
                "occupancy_status": dup.occupancy_status,
                "power_w": dup.power_w,
                "comfort_score": dup.comfort_score,
                "ai_status": "SKIPPED_DUPLICATE",
                "is_anomaly": False,
                "data_quality_status": dup.data_quality_status,
                "recorded_at": now.isoformat(),
            }

    val = validate_telemetry(payload)

    # Update hardware device metadata & diagnostics
    device.classroom_id = classroom.id
    device.board_type = payload.board_type
    device.firmware_version = payload.firmware_version
    device.current_sensor_model = payload.sensors.current.model
    if payload.sensors.current.zero_offset_mv is not None:
        device.current_zero_offset_mv = float(payload.sensors.current.zero_offset_mv)
    device.ldr_mode = payload.sensors.ldr.mode
    device.sound_mode = payload.sensors.sound.mode
    device.wifi_ssid = payload.wifi_ssid
    device.wifi_rssi = payload.wifi_rssi
    device.ip_address = payload.ip_address
    device.uptime_sec = payload.uptime_sec
    device.last_seen_at = now
    device.last_telemetry_at = now
    device.connection_status = "ONLINE"
    device.dht_status = val.dht_status
    device.ldr_status = val.ldr_status
    device.pir_status = val.pir_status
    device.sound_status = val.sound_status
    device.current_sensor_status = val.current_sensor_status
    if payload.pin_config is not None:
        device.pin_config_json = payload.pin_config
    if payload.diagnostics is not None:
        device.diagnostics_json = payload.diagnostics
    device.mode = mode

    # Occupancy state machine
    prev_occ, _ = get_mode_occupancy_state(db, classroom.id, mode)
    occ_status = update_occupancy_state(
        db,
        classroom=classroom,
        motion_detected=payload.sensors.pir.motion_detected,
        event_time=now,
        mode=mode,
    )

    # Electrical calculations (never fabricated if current invalid or voltage == 0)
    voltage_v, power_w, energy_wh_delta, cumulative_kwh = compute_electrical_metrics(
        db,
        classroom=classroom,
        current_a=val.current_a,
        current_valid=val.current_valid,
        recorded_at=now,
        mode=mode,
    )

    # Indicative Comfort Score
    comfort = compute_comfort_score(
        classroom=classroom,
        temperature_c=val.temperature_c,
        humidity_pct=val.humidity_pct,
        ldr_raw=val.ldr_raw,
        estimated_lux=val.estimated_lux,
    )

    reading = SensorReading(
        classroom_id=classroom.id,
        device_id=device.device_id,
        recorded_at=now,
        mode=mode,
        temperature_c=val.temperature_c,
        humidity_pct=val.humidity_pct,
        ldr_raw=val.ldr_raw,
        ldr_mode=payload.sensors.ldr.mode,
        ldr_digital_state=payload.sensors.ldr.digital_state,
        estimated_lux=val.estimated_lux,
        sound_raw=val.sound_raw,
        sound_mode=payload.sensors.sound.mode,
        sound_digital_state=payload.sensors.sound.digital_state,
        estimated_db=val.estimated_db,
        motion_detected=payload.sensors.pir.motion_detected,
        occupancy_status=occ_status,
        current_raw=val.current_raw,
        current_a=val.current_a,
        voltage_v=voltage_v,
        power_w=power_w,
        energy_wh_delta=energy_wh_delta,
        comfort_score=comfort.overall_score,
        dht_valid=val.dht_valid,
        ldr_valid=val.ldr_valid,
        sound_valid=val.sound_valid,
        current_valid=val.current_valid,
        data_quality_status=val.data_quality_status,
        validation_notes="; ".join(val.notes) if val.notes else None,
        raw_payload_json=payload.model_dump(mode="json"),
    )
    db.add(reading)
    db.flush()

    energy_row = EnergyConsumption(
        classroom_id=classroom.id,
        reading_id=reading.id,
        recorded_at=now,
        mode=mode,
        current_a=val.current_a,
        voltage_v=voltage_v,
        power_w=power_w,
        energy_kwh_interval=round(energy_wh_delta / 1000.0, 8),
        cumulative_kwh=cumulative_kwh,
        is_occupied=(occ_status == "ACTIVE"),
    )
    db.add(energy_row)
    db.flush()

    min_samples = int(get_system_setting(db, "ai_min_samples", str(settings.min_samples_for_ai)))
    contamination = float(get_system_setting(db, "ai_contamination", str(settings.ai_contamination)))

    anomaly_eval = evaluate_energy_anomaly(
        db=db,
        classroom=classroom,
        current_row=energy_row,
        mode=mode,
        min_samples=min_samples,
        contamination=contamination,
    )
    if anomaly_eval.is_anomaly:
        db.add(
            AnomalyRecord(
                classroom_id=classroom.id,
                energy_id=energy_row.id,
                detected_at=now,
                power_w=energy_row.power_w,
                current_a=energy_row.current_a,
                is_occupied=energy_row.is_occupied,
                anomaly_score=anomaly_eval.anomaly_score,
                reason=anomaly_eval.reason or "Isolation Forest anomaly",
                mode=mode,
            )
        )

    evaluate_recommendations(
        db=db,
        classroom=classroom,
        reading=reading,
        anomaly_eval=anomaly_eval,
        now=now,
        mode=mode,
    )

    evaluate_alerts(
        db=db,
        classroom=classroom,
        device=device,
        reading=reading,
        val=val,
        anomaly_eval=anomaly_eval,
        now=now,
        mode=mode,
    )

    # Automatic Teacher notification on occupancy transitions or periodic 5s alerts
    if notify:
        cooldown_val = int(get_system_setting(db, "notify_cooldown_sec", "5") or "5")
        if prev_occ == "ACTIVE" and occ_status == "INACTIVE":
            dispatch_teacher_notification(
                db, classroom=classroom, event_type="CLASSROOM_FREE", now=now, mode=mode, power_w=power_w, student_count=0
            )
        elif prev_occ in ("INACTIVE", "UNKNOWN") and occ_status == "ACTIVE":
            dispatch_teacher_notification(
                db, classroom=classroom, event_type="STUDENTS_PRESENT", now=now, mode=mode, power_w=power_w
            )
        elif cooldown_val <= 30:
            if occ_status == "ACTIVE":
                dispatch_teacher_notification(
                    db, classroom=classroom, event_type="STUDENTS_PRESENT", now=now, mode=mode, power_w=power_w
                )
            elif occ_status == "INACTIVE":
                dispatch_teacher_notification(
                    db, classroom=classroom, event_type="CLASSROOM_FREE", now=now, mode=mode, power_w=power_w, student_count=0
                )
        if (
            occ_status == "INACTIVE"
            and val.current_valid
            and power_w is not None
            and power_w > float(classroom.standby_power_threshold_w or 1.5)
        ):
            dispatch_teacher_notification(
                db, classroom=classroom, event_type="IDLE_ENERGY_WASTE", now=now, mode=mode, power_w=power_w
            )

    if commit_each:
        db.commit()

    return {
        "status": "accepted",
        "mode": mode,
        "reading_id": reading.id,
        "classroom_code": classroom.code,
        "device_id": device.device_id,
        "occupancy_status": occ_status,
        "power_w": power_w,
        "comfort_score": comfort.overall_score,
        "ai_status": anomaly_eval.ai_status,
        "is_anomaly": anomaly_eval.is_anomaly,
        "data_quality_status": val.data_quality_status,
        "recorded_at": now.isoformat(),
    }
