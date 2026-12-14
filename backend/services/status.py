"""Intelligent Classroom Status classification: GREEN, YELLOW, RED, GRAY."""

from sqlalchemy.orm import Session

from backend.models import Alert, Classroom, Device, EnergyConsumption, SensorReading
from backend.services.occupancy import get_mode_occupancy_state


def compute_classroom_status(
    db: Session,
    classroom: Classroom,
    mode: str,
) -> dict:
    """Compute deterministic GREEN / YELLOW / RED / GRAY status from live DB records."""
    reasons: list[str] = []

    latest = (
        db.query(SensorReading)
        .filter(SensorReading.classroom_id == classroom.id, SensorReading.mode == mode)
        .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
        .first()
    )
    device = (
        db.query(Device)
        .filter(Device.classroom_id == classroom.id, Device.mode == mode)
        .first()
    )
    if not device and mode == "LIVE":
        device = (
            db.query(Device)
            .filter(Device.classroom_id == classroom.id, Device.mode == "LIVE")
            .first()
        )

    # GRAY: offline device (in LIVE mode) or no telemetry available
    if latest is None:
        return {
            "status_color": "GRAY",
            "label": "No Data",
            "reasons": ["No sensor readings recorded yet in active mode."],
        }
    if mode == "LIVE" and (device is None or device.connection_status != "ONLINE"):
        conn = device.connection_status if device else "NEVER_CONNECTED"
        return {
            "status_color": "GRAY",
            "label": "Hardware Offline",
            "reasons": [f"ESP32 device status is {conn}."],
        }

    open_alerts = (
        db.query(Alert)
        .filter(
            Alert.classroom_id == classroom.id,
            Alert.mode == mode,
            Alert.is_resolved.is_(False),
        )
        .all()
    )
    latest_energy = (
        db.query(EnergyConsumption)
        .filter(EnergyConsumption.classroom_id == classroom.id, EnergyConsumption.mode == mode)
        .order_by(EnergyConsumption.recorded_at.desc(), EnergyConsumption.id.desc())
        .first()
    )
    occ_status, _ = get_mode_occupancy_state(db, classroom.id, mode)

    critical_alerts = [a for a in open_alerts if a.severity == "CRITICAL"]
    warning_alerts = [a for a in open_alerts if a.severity == "WARNING"]

    # Check RED conditions
    is_red = False
    if critical_alerts:
        is_red = True
        reasons.extend(a.title for a in critical_alerts[:2])
    if latest_energy and latest_energy.is_anomaly:
        is_red = True
        reasons.append("AI detected unusual energy consumption pattern.")
    if not latest.dht_valid or not latest.current_valid:
        is_red = True
        reasons.append("One or more critical sensors reported invalid/disconnected data.")

    if is_red:
        return {"status_color": "RED", "label": "Critical", "reasons": reasons}

    # Check YELLOW conditions
    is_yellow = False
    if warning_alerts:
        is_yellow = True
        reasons.extend(a.title for a in warning_alerts[:2])

    if (
        occ_status == "INACTIVE"
        and latest.power_w is not None
        and float(latest.power_w) > float(classroom.standby_power_threshold_w)
    ):
        is_yellow = True
        reasons.append(
            f"Inactive room consuming {latest.power_w:.2f} W (> {classroom.standby_power_threshold_w:.1f} W standby)."
        )

    if latest.comfort_score is not None and float(latest.comfort_score) < 70.0:
        is_yellow = True
        reasons.append(f"Comfort score below target ({latest.comfort_score:.1f}/100).")

    if latest.dht_valid and latest.temperature_c is not None:
        if not (float(classroom.comfort_temp_min) <= float(latest.temperature_c) <= float(classroom.comfort_temp_max)):
            is_yellow = True
            reasons.append(f"Temperature {latest.temperature_c:.1f}°C outside comfort range.")

    if is_yellow:
        return {"status_color": "YELLOW", "label": "Attention Required", "reasons": reasons}

    return {
        "status_color": "GREEN",
        "label": "Normal",
        "reasons": ["All environmental, energy, occupancy, and hardware checks are nominal."],
    }
