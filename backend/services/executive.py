"""Executive Command Center aggregation and grounded Campus Intelligence Summary."""

from sqlalchemy.orm import Session

from backend.models import Alert, Classroom, Device, EnergyConsumption, Recommendation, SensorReading
from backend.services.efficiency import compute_energy_efficiency_score
from backend.services.occupancy import get_mode_occupancy_state
from backend.services.status import compute_classroom_status
from backend.services.waste import compute_campus_waste_summary


def build_executive_overview(db: Session, mode: str) -> dict:
    """Aggregate campus-wide management KPIs and grounded intelligence bullets."""
    classrooms = db.query(Classroom).filter(Classroom.is_monitored.is_(True)).all()
    waste_summary = compute_campus_waste_summary(db, mode=mode)
    waste_by_code = {w["classroom_code"]: w for w in waste_summary["per_classroom"]}

    fleet_rows: list[dict] = []
    comfort_scores: list[float] = []
    efficiency_scores: list[float] = []
    active_count = 0
    inactive_count = 0
    env_attention_count = 0
    anomaly_classroom_count = 0
    wasting_inactive_count = 0
    total_power_w = 0.0
    total_kwh = 0.0

    for c in classrooms:
        occ_status, last_motion = get_mode_occupancy_state(db, c.id, mode)
        if occ_status == "ACTIVE":
            active_count += 1
        elif occ_status == "INACTIVE":
            inactive_count += 1

        latest = (
            db.query(SensorReading)
            .filter(SensorReading.classroom_id == c.id, SensorReading.mode == mode)
            .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
            .first()
        )
        latest_energy = (
            db.query(EnergyConsumption)
            .filter(EnergyConsumption.classroom_id == c.id, EnergyConsumption.mode == mode)
            .order_by(EnergyConsumption.recorded_at.desc(), EnergyConsumption.id.desc())
            .first()
        )
        status_info = compute_classroom_status(db, c, mode=mode)
        eff_info = compute_energy_efficiency_score(db, c, mode=mode)
        w_info = waste_by_code.get(c.code, {})

        dev = (
            db.query(Device)
            .filter(Device.classroom_id == c.id, Device.mode == ("LIVE" if mode == "LIVE" else "DEMO"))
            .first()
        )
        if not dev and mode == "LIVE":
            dev = db.query(Device).filter(Device.classroom_id == c.id, Device.mode == "LIVE").first()

        open_alerts_cnt = (
            db.query(Alert)
            .filter(Alert.classroom_id == c.id, Alert.mode == mode, Alert.is_resolved.is_(False))
            .count()
        )
        has_anom = (
            db.query(EnergyConsumption)
            .filter(
                EnergyConsumption.classroom_id == c.id,
                EnergyConsumption.mode == mode,
                EnergyConsumption.is_anomaly.is_(True),
            )
            .count()
            > 0
        )
        if has_anom:
            anomaly_classroom_count += 1

        if status_info["status_color"] in ("YELLOW", "RED"):
            env_attention_count += 1
        if w_info.get("currently_wasting"):
            wasting_inactive_count += 1

        if latest and latest.comfort_score is not None:
            comfort_scores.append(float(latest.comfort_score))
        if eff_info["score"] is not None:
            efficiency_scores.append(float(eff_info["score"]))
        if latest and latest.current_valid and latest.power_w is not None:
            total_power_w += float(latest.power_w)
        if latest_energy:
            total_kwh += float(latest_energy.cumulative_kwh)

        fleet_rows.append(
            {
                "classroom_code": c.code,
                "classroom_name": c.name,
                "building": c.building,
                "floor": c.floor,
                "device_id": dev.device_id if dev else "UNASSIGNED",
                "device_status": dev.connection_status if dev else "NEVER_CONNECTED",
                "status_color": status_info["status_color"],
                "status_label": status_info["label"],
                "status_reasons": status_info["reasons"],
                "occupancy_status": occ_status,
                "last_motion_at": last_motion.isoformat() if last_motion else None,
                "temperature_c": latest.temperature_c if latest else None,
                "humidity_pct": latest.humidity_pct if latest else None,
                "comfort_score": latest.comfort_score if latest else None,
                "efficiency_score": eff_info["score"],
                "power_w": latest.power_w if latest else None,
                "cumulative_kwh": round(float(latest_energy.cumulative_kwh), 6) if latest_energy else 0.0,
                "wasted_kwh": w_info.get("wasted_kwh", 0.0),
                "open_alerts": open_alerts_cnt,
                "last_updated_at": latest.recorded_at.isoformat() if latest else None,
            }
        )

    total_rooms = len(classrooms)
    utilization_pct = round((active_count / total_rooms) * 100.0, 1) if total_rooms > 0 else 0.0
    avg_comfort = round(sum(comfort_scores) / len(comfort_scores), 1) if comfort_scores else None
    campus_efficiency = round(sum(efficiency_scores) / len(efficiency_scores), 1) if efficiency_scores else None

    live_devs = db.query(Device).filter(Device.mode == "LIVE").all()
    active_hw_devices = sum(1 for d in live_devs if d.connection_status == "ONLINE")
    critical_alerts = (
        db.query(Alert)
        .filter(Alert.mode == mode, Alert.is_resolved.is_(False), Alert.severity == "CRITICAL")
        .count()
    )
    open_recommendations = (
        db.query(Recommendation)
        .filter(Recommendation.mode == mode, Recommendation.is_dismissed.is_(False))
        .count()
    )
    total_anomalies = (
        db.query(EnergyConsumption)
        .filter(EnergyConsumption.mode == mode, EnergyConsumption.is_anomaly.is_(True))
        .count()
    )

    # Strictly grounded Campus Intelligence Summary bullets
    summary_bullets: list[str] = []
    if total_rooms == 0:
        summary_bullets.append("No monitored classrooms configured.")
    else:
        summary_bullets.append(
            f"{active_count} of {total_rooms} monitored classroom(s) currently ACTIVE; {inactive_count} INACTIVE."
        )
        if wasting_inactive_count > 0:
            summary_bullets.append(
                f"Energy consumption continues in {wasting_inactive_count} inactive classroom(s)."
            )
        if env_attention_count > 0:
            summary_bullets.append(
                f"{env_attention_count} classroom(s) require environmental, energy, or alert attention."
            )
        if total_anomalies > 0:
            summary_bullets.append(
                f"{total_anomalies} unusual energy pattern(s) flagged by Isolation Forest across {anomaly_classroom_count} classroom(s)."
            )
        if mode == "LIVE" and active_hw_devices == 0:
            summary_bullets.append("No physical ESP32 hardware nodes are currently ONLINE in LIVE mode.")
        if not wasting_inactive_count and not env_attention_count and not total_anomalies and len(comfort_scores) > 0:
            summary_bullets.append("All monitored classrooms are operating within normal comfort and energy parameters.")

    return {
        "mode": mode,
        "total_classrooms": total_rooms,
        "active_classrooms": active_count,
        "inactive_classrooms": inactive_count,
        "utilization_pct": utilization_pct,
        "campus_energy_efficiency": campus_efficiency,
        "avg_comfort_score": avg_comfort,
        "total_power_w": round(total_power_w, 2),
        "total_energy_kwh": round(total_kwh, 6),
        "wasted_energy_kwh": waste_summary["wasted_kwh"],
        "estimated_waste_cost": waste_summary["estimated_waste_cost"],
        "projected_30d_savings": waste_summary["projected_30d_savings"],
        "currency": waste_summary["currency"],
        "tariff_per_kwh": waste_summary["tariff_per_kwh"],
        "financial_savings_available": waste_summary["financial_savings_available"],
        "active_hardware_devices": active_hw_devices,
        "total_hardware_devices": len(live_devs),
        "critical_alerts_count": critical_alerts,
        "saving_opportunities_count": open_recommendations,
        "campus_intelligence_summary": summary_bullets,
        "fleet": fleet_rows,
    }
