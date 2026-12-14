"""Separate Energy Efficiency Index (0-100) computed from measurable energy & occupancy.

Explicitly distinct from Classroom Comfort Score.
"""

from sqlalchemy.orm import Session

from backend.models import Classroom, EnergyConsumption


EFFICIENCY_FORMULA_DOC = (
    "Energy Efficiency Index = 100 - 60*(Wasted_kWh / Total_kWh) "
    "- 25*(Idle_Waste_Intervals / Total_Intervals) "
    "- 15*(AI_Anomaly_Intervals / Total_Intervals), clamped to [0, 100]. "
    "Distinct from Classroom Comfort Score (thermal/lighting index)."
)


def compute_energy_efficiency_score(
    db: Session,
    classroom: Classroom,
    mode: str,
) -> dict:
    """Calculate Energy Efficiency Index from measured energy intervals and occupancy."""
    standby_w = float(classroom.standby_power_threshold_w or 1.5)
    rows = (
        db.query(EnergyConsumption)
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == mode,
            EnergyConsumption.power_w.isnot(None),
        )
        .all()
    )
    total_samples = len(rows)
    if total_samples == 0:
        return {
            "classroom_code": classroom.code,
            "score": None,
            "grade": "N/A",
            "status": "INSUFFICIENT_DATA",
            "formula": EFFICIENCY_FORMULA_DOC,
            "components": {},
        }

    total_kwh = sum(float(r.energy_kwh_interval or 0.0) for r in rows)
    wasted_kwh = sum(
        float(r.energy_kwh_interval or 0.0)
        for r in rows
        if (not r.is_occupied) and float(r.power_w or 0.0) > standby_w
    )
    idle_waste_count = sum(
        1 for r in rows if (not r.is_occupied) and float(r.power_w or 0.0) > standby_w
    )
    anomaly_count = sum(1 for r in rows if r.is_anomaly)

    kwh_waste_ratio = (wasted_kwh / total_kwh) if total_kwh > 0 else (idle_waste_count / total_samples)
    idle_event_ratio = idle_waste_count / total_samples
    anomaly_ratio = anomaly_count / total_samples

    penalty_kwh = 60.0 * kwh_waste_ratio
    penalty_idle = 25.0 * idle_event_ratio
    penalty_anom = 15.0 * anomaly_ratio

    score = round(max(0.0, min(100.0, 100.0 - penalty_kwh - penalty_idle - penalty_anom)), 1)
    if score >= 85.0:
        grade, status = "A", "EXCELLENT"
    elif score >= 70.0:
        grade, status = "B", "GOOD"
    elif score >= 50.0:
        grade, status = "C", "MODERATE"
    else:
        grade, status = "D", "INEFFICIENT"

    return {
        "classroom_code": classroom.code,
        "score": score,
        "grade": grade,
        "status": status,
        "formula": EFFICIENCY_FORMULA_DOC,
        "components": {
            "total_kwh": round(total_kwh, 6),
            "wasted_kwh": round(wasted_kwh, 6),
            "idle_waste_intervals": idle_waste_count,
            "anomaly_intervals": anomaly_count,
            "total_intervals": total_samples,
            "penalty_wasted_kwh": round(penalty_kwh, 2),
            "penalty_idle_frequency": round(penalty_idle, 2),
            "penalty_anomalies": round(penalty_anom, 2),
        },
    }
