"""Energy Waste Detection & Cost-Saving Intelligence service.

Implements rules for:
1. Energy consumption when classroom is INACTIVE
2. Unexpected nighttime consumption
3. Unusual consumption increases
4. Repeated energy wastage patterns

Never claims financial savings without a configured electricity tariff (> 0) and measured energy data.
"""

from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from backend.models import Classroom, EnergyConsumption
from backend.services.ingestion import get_system_setting


def compute_classroom_waste(
    db: Session,
    classroom: Classroom,
    mode: str,
    hours: int | None = None,
) -> dict:
    """Compute occupied vs unoccupied (wasted) energy, waste rules, and cost metrics."""
    tariff = float(get_system_setting(db, "electricity_tariff_per_kwh", "8.0"))
    currency = get_system_setting(db, "currency_symbol", "₹")
    standby_w = float(classroom.standby_power_threshold_w or 1.5)

    q = db.query(EnergyConsumption).filter(
        EnergyConsumption.classroom_id == classroom.id,
        EnergyConsumption.mode == mode,
        EnergyConsumption.power_w.isnot(None),
    )
    if hours is not None:
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        q = q.filter(EnergyConsumption.recorded_at >= cutoff)

    rows = q.order_by(EnergyConsumption.recorded_at.asc(), EnergyConsumption.id.asc()).all()

    total_kwh = 0.0
    occupied_kwh = 0.0
    wasted_kwh = 0.0
    standby_kwh = 0.0
    waste_events = 0
    nighttime_waste_events = 0
    spike_events = 0
    waste_power_samples: list[float] = []
    waste_windows: list[dict] = []
    detected_findings: list[dict] = []

    power_values = [float(r.power_w) for r in rows if r.power_w is not None]
    mean_power = (sum(power_values) / len(power_values)) if power_values else 0.0

    for r in rows:
        interval_kwh = float(r.energy_kwh_interval or 0.0)
        power_w = float(r.power_w or 0.0)
        total_kwh += interval_kwh
        is_night = r.recorded_at.hour >= 21 or r.recorded_at.hour < 6

        if r.is_occupied:
            occupied_kwh += interval_kwh
            if mean_power > 1.0 and power_w > mean_power * 1.75:
                spike_events += 1
        else:
            if power_w > standby_w:
                wasted_kwh += interval_kwh
                waste_events += 1
                waste_power_samples.append(power_w)
                if is_night:
                    nighttime_waste_events += 1
                reason_tag = (
                    "Unexpected nighttime load while INACTIVE"
                    if is_night
                    else "Electrical load active while classroom INACTIVE"
                )
                waste_windows.append(
                    {
                        "recorded_at": r.recorded_at.isoformat(),
                        "power_w": round(power_w, 2),
                        "current_a": round(float(r.current_a or 0.0), 3),
                        "wasted_kwh": round(interval_kwh, 6),
                        "estimated_cost": round(interval_kwh * tariff, 4) if tariff > 0 else None,
                        "reason": reason_tag,
                    }
                )
            else:
                standby_kwh += interval_kwh

    latest_row = rows[-1] if rows else None
    currently_wasting = bool(
        latest_row
        and (not latest_row.is_occupied)
        and (latest_row.power_w is not None)
        and (float(latest_row.power_w) > standby_w)
    )

    if currently_wasting and latest_row:
        detected_findings.append(
            {
                "rule_code": "WASTE_INACTIVE_LOAD",
                "detected_at": latest_row.recorded_at.isoformat(),
                "wasted_kwh": round(wasted_kwh, 6) if wasted_kwh > 0 else None,
                "reason": f"Classroom {classroom.code} is INACTIVE but drawing {float(latest_row.power_w):.2f} W.",
                "recommended_action": "Power off lighting, fans, and bench outlets immediately.",
            }
        )
    if nighttime_waste_events > 0:
        detected_findings.append(
            {
                "rule_code": "WASTE_NIGHTTIME_LOAD",
                "detected_at": waste_windows[-1]["recorded_at"] if waste_windows else None,
                "wasted_kwh": round(wasted_kwh, 6) if wasted_kwh > 0 else None,
                "reason": f"{nighttime_waste_events} interval(s) drew >{standby_w:.1f} W during nighttime hours (21:00–06:00).",
                "recommended_action": "Enforce after-hours circuit shutdown schedule.",
            }
        )
    if spike_events > 0:
        detected_findings.append(
            {
                "rule_code": "WASTE_CONSUMPTION_SPIKE",
                "detected_at": latest_row.recorded_at.isoformat() if latest_row else None,
                "wasted_kwh": None,
                "reason": f"{spike_events} reading(s) exceeded 1.75x classroom baseline ({mean_power:.2f} W).",
                "recommended_action": "Audit high-draw appliances or faulty equipment.",
            }
        )
    if waste_events >= 3:
        detected_findings.append(
            {
                "rule_code": "WASTE_REPEATED_PATTERN",
                "detected_at": waste_windows[-1]["recorded_at"] if waste_windows else None,
                "wasted_kwh": round(wasted_kwh, 6) if wasted_kwh > 0 else None,
                "reason": f"Repeated wastage pattern detected across {waste_events} unoccupied intervals.",
                "recommended_action": "Install automated occupancy-linked relay cutoff.",
            }
        )

    span_days = 1.0
    if len(rows) >= 2:
        span_sec = max((rows[-1].recorded_at - rows[0].recorded_at).total_seconds(), 3600.0)
        span_days = max(span_sec / 86400.0, 1.0 / 24.0)

    waste_pct = (wasted_kwh / total_kwh * 100.0) if total_kwh > 0 else 0.0
    financial_available = tariff > 0 and wasted_kwh > 0
    estimated_waste_cost = round(wasted_kwh * tariff, 2) if financial_available else None
    projected_30d_waste_kwh = (wasted_kwh / span_days) * 30.0
    projected_30d_savings = round(projected_30d_waste_kwh * tariff, 2) if financial_available else None

    return {
        "classroom_code": classroom.code,
        "classroom_name": classroom.name,
        "mode": mode,
        "currency": currency,
        "tariff_per_kwh": tariff,
        "financial_savings_available": financial_available,
        "standby_threshold_w": standby_w,
        "sample_count": len(rows),
        "currently_wasting": currently_wasting,
        "current_idle_power_w": round(float(latest_row.power_w), 2) if currently_wasting and latest_row else 0.0,
        "total_kwh": round(total_kwh, 6),
        "occupied_kwh": round(occupied_kwh, 6),
        "wasted_kwh": round(wasted_kwh, 6),
        "standby_kwh": round(standby_kwh, 6),
        "waste_share_pct": round(waste_pct, 1),
        "waste_events_count": waste_events,
        "nighttime_waste_events": nighttime_waste_events,
        "spike_events": spike_events,
        "avg_waste_power_w": round(sum(waste_power_samples) / len(waste_power_samples), 2) if waste_power_samples else 0.0,
        "estimated_waste_cost": estimated_waste_cost,
        "projected_30d_waste_kwh": round(projected_30d_waste_kwh, 3),
        "projected_30d_savings": projected_30d_savings,
        "findings": detected_findings,
        "recent_waste_windows": list(reversed(waste_windows[-15:])),
    }


def compute_campus_waste_summary(db: Session, mode: str) -> dict:
    """Aggregate Energy Waste Detection across all monitored classrooms."""
    classrooms = db.query(Classroom).filter(Classroom.is_monitored.is_(True)).all()
    per_classroom = [compute_classroom_waste(db, c, mode=mode) for c in classrooms]
    currency = get_system_setting(db, "currency_symbol", "₹")
    tariff = float(get_system_setting(db, "electricity_tariff_per_kwh", "8.0"))

    total_kwh = sum(item["total_kwh"] for item in per_classroom)
    wasted_kwh = sum(item["wasted_kwh"] for item in per_classroom)
    financial_available = tariff > 0 and wasted_kwh > 0

    estimated_cost = (
        round(sum(item["estimated_waste_cost"] or 0.0 for item in per_classroom), 2)
        if financial_available
        else None
    )
    projected_30d_savings = (
        round(sum(item["projected_30d_savings"] or 0.0 for item in per_classroom), 2)
        if financial_available
        else None
    )

    return {
        "mode": mode,
        "currency": currency,
        "tariff_per_kwh": tariff,
        "financial_savings_available": financial_available,
        "total_kwh": round(total_kwh, 6),
        "wasted_kwh": round(wasted_kwh, 6),
        "waste_share_pct": round((wasted_kwh / total_kwh * 100.0) if total_kwh > 0 else 0.0, 1),
        "estimated_waste_cost": estimated_cost,
        "projected_30d_savings": projected_30d_savings,
        "classrooms_currently_wasting": [
            item["classroom_code"] for item in per_classroom if item["currently_wasting"]
        ],
        "per_classroom": per_classroom,
    }
