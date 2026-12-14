"""Real-time Alert generation, deduplication, resolution, and hardware offline watchdog."""

from datetime import datetime
from sqlalchemy.orm import Session

from backend.models import Alert, Classroom, Device, SensorReading
from backend.services.anomaly_detection import AnomalyEvaluation
from backend.services.validation import ValidationResult


def raise_or_update_alert(
    db: Session,
    classroom_id: int,
    device_id: str | None,
    category: str,
    severity: str,
    rule_code: str,
    title: str,
    description: str,
    suggested_action: str,
    mode: str,
    now: datetime,
) -> Alert | None:
    """Create an alert if an unresolved alert with the same rule_code does not already exist."""
    existing = (
        db.query(Alert)
        .filter(
            Alert.classroom_id == classroom_id,
            Alert.rule_code == rule_code,
            Alert.mode == mode,
            Alert.is_resolved.is_(False),
        )
        .first()
    )
    if existing:
        existing.severity = severity
        existing.description = description
        existing.suggested_action = suggested_action
        return None

    alert = Alert(
        classroom_id=classroom_id,
        device_id=device_id,
        category=category,
        severity=severity,
        rule_code=rule_code,
        title=title,
        description=description,
        suggested_action=suggested_action,
        is_read=False,
        is_resolved=False,
        mode=mode,
        created_at=now,
    )
    db.add(alert)
    return alert


def resolve_alert_rule(db: Session, classroom_id: int, rule_code: str, mode: str, now: datetime) -> None:
    """Resolve open alerts matching `rule_code` once condition clears."""
    open_alerts = (
        db.query(Alert)
        .filter(
            Alert.classroom_id == classroom_id,
            Alert.rule_code == rule_code,
            Alert.mode == mode,
            Alert.is_resolved.is_(False),
        )
        .all()
    )
    for alert in open_alerts:
        alert.is_resolved = True
        alert.resolved_at = now


def evaluate_alerts(
    db: Session,
    classroom: Classroom,
    device: Device,
    reading: SensorReading,
    val: ValidationResult,
    anomaly_eval: AnomalyEvaluation,
    now: datetime,
    mode: str,
) -> None:
    """Evaluate Environmental, Occupancy, Energy, Hardware, and AI Anomaly alerts."""

    # 1. HARDWARE alerts (disconnected/faulty sensors & recovered ESP32 node)
    resolve_alert_rule(db, classroom.id, "HW_ESP32_OFFLINE", mode, now)

    if not val.dht_valid:
        raise_or_update_alert(
            db,
            classroom.id,
            device.device_id,
            category="HARDWARE",
            severity="CRITICAL",
            rule_code="HW_DHT22_FAULT",
            title="DHT22 Sensor Disconnected or Returning NaN",
            description=f"Device {device.device_id} reported DHT22 status '{val.dht_status}'.",
            suggested_action="Check DHT22 data pin wiring, 3.3V supply, and 4.7k–10k pull-up resistor.",
            mode=mode,
            now=now,
        )
    else:
        resolve_alert_rule(db, classroom.id, "HW_DHT22_FAULT", mode, now)

    if not val.current_valid:
        raise_or_update_alert(
            db,
            classroom.id,
            device.device_id,
            category="HARDWARE",
            severity="WARNING",
            rule_code="HW_CURRENT_FAULT",
            title="Current Sensor Unconfigured or Faulty",
            description=f"Device {device.device_id} current sensor status: {val.current_sensor_status}.",
            suggested_action="Verify current sensor wiring on ADC1/I2C and run zero-current calibration.",
            mode=mode,
            now=now,
        )
    else:
        resolve_alert_rule(db, classroom.id, "HW_CURRENT_FAULT", mode, now)

    # 2. ENVIRONMENTAL alerts
    if val.dht_valid and reading.temperature_c is not None:
        if reading.temperature_c > float(classroom.comfort_temp_max) + 2.0:
            raise_or_update_alert(
                db,
                classroom.id,
                device.device_id,
                category="ENVIRONMENTAL",
                severity="WARNING",
                rule_code="ENV_TEMP_CRITICAL",
                title=f"High Classroom Temperature ({reading.temperature_c:.1f}°C)",
                description=f"Temperature exceeded {classroom.comfort_temp_max:.1f}°C upper comfort limit.",
                suggested_action="Activate classroom fans/cooling or open windows for cross-ventilation.",
                mode=mode,
                now=now,
            )
        else:
            resolve_alert_rule(db, classroom.id, "ENV_TEMP_CRITICAL", mode, now)

    if val.sound_valid:
        high_noise = (
            reading.estimated_db is not None and reading.estimated_db > float(classroom.noise_db_threshold)
        ) or (
            reading.sound_raw is not None and reading.sound_raw > int(classroom.noise_raw_threshold)
        )
        if high_noise:
            raise_or_update_alert(
                db,
                classroom.id,
                device.device_id,
                category="ENVIRONMENTAL",
                severity="INFO",
                rule_code="ENV_NOISE_HIGH",
                title="High Classroom Noise Level Detected",
                description="Acoustic sensor exceeded configured classroom noise threshold.",
                suggested_action="Check for open corridor doors or noisy ventilation equipment.",
                mode=mode,
                now=now,
            )
        else:
            resolve_alert_rule(db, classroom.id, "ENV_NOISE_HIGH", mode, now)

    # 3. OCCUPANCY & ENERGY waste alert
    if (
        reading.occupancy_status == "INACTIVE"
        and val.current_valid
        and reading.power_w is not None
        and reading.power_w > float(classroom.standby_power_threshold_w)
    ):
        raise_or_update_alert(
            db,
            classroom.id,
            device.device_id,
            category="ENERGY",
            severity="WARNING",
            rule_code="ENERGY_IDLE_WASTE",
            title="Energy Consumed in Inactive Classroom",
            description=(
                f"Classroom {classroom.code} is INACTIVE (no PIR motion), "
                f"but power draw is {reading.power_w:.2f} W ({reading.current_a:.3f} A)."
            ),
            suggested_action="Switch off classroom lights, fans, or bench loads.",
            mode=mode,
            now=now,
        )
    else:
        resolve_alert_rule(db, classroom.id, "ENERGY_IDLE_WASTE", mode, now)

    # 4. OCCUPANCY state notification (INFO when classroom becomes active after being inactive)
    if reading.motion_detected:
        resolve_alert_rule(db, classroom.id, "OCC_PROLONGED_INACTIVE", mode, now)

    # 5. AI ANOMALY alert
    if anomaly_eval.is_anomaly:
        raise_or_update_alert(
            db,
            classroom.id,
            device.device_id,
            category="AI_ANOMALY",
            severity="CRITICAL",
            rule_code="AI_ENERGY_ANOMALY",
            title="AI Detected Abnormal Energy Consumption",
            description=anomaly_eval.reason or "Isolation Forest flagged unusual consumption pattern.",
            suggested_action="Inspect connected electrical loads and verify no unauthorized or faulty device is drawing power.",
            mode=mode,
            now=now,
        )


def check_offline_devices(db: Session, now: datetime, timeout_sec: int, mode: str) -> list[str]:
    """Mark LIVE devices as OFFLINE if telemetry has not arrived within `timeout_sec`."""
    if mode != "LIVE":
        return []
    marked_offline: list[str] = []
    devices = db.query(Device).filter(Device.mode == "LIVE", Device.connection_status == "ONLINE").all()
    for dev in devices:
        ref_time = dev.last_seen_at or dev.last_telemetry_at
        if ref_time is None:
            continue
        if (now - ref_time).total_seconds() > timeout_sec:
            dev.connection_status = "OFFLINE"
            marked_offline.append(dev.device_id)
            raise_or_update_alert(
                db,
                dev.classroom_id,
                dev.device_id,
                category="HARDWARE",
                severity="CRITICAL",
                rule_code="HW_ESP32_OFFLINE",
                title=f"ESP32 Node {dev.device_id} Offline",
                description=f"No telemetry or heartbeat received for over {timeout_sec} seconds.",
                suggested_action="Verify ESP32 USB/VIN power, Wi-Fi connectivity, and backend server IP/port.",
                mode="LIVE",
                now=now,
            )
    return marked_offline
