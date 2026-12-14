"""Smart Recommendation Engine grounded strictly in live sensor & AI rules."""

from datetime import datetime
from sqlalchemy.orm import Session

from backend.models import Classroom, Recommendation, SensorReading
from backend.services.anomaly_detection import AnomalyEvaluation


def _upsert_recommendation(
    db: Session,
    classroom_id: int,
    mode: str,
    rule_code: str,
    category: str,
    priority: str,
    title: str,
    description: str,
    evidence_summary: str,
    estimated_impact: str,
    now: datetime,
) -> None:
    """Create or refresh an active recommendation without spamming duplicates."""
    existing = (
        db.query(Recommendation)
        .filter(
            Recommendation.classroom_id == classroom_id,
            Recommendation.rule_code == rule_code,
            Recommendation.mode == mode,
            Recommendation.is_dismissed.is_(False),
        )
        .first()
    )
    if existing:
        existing.priority = priority
        existing.description = description
        existing.evidence_summary = evidence_summary
        existing.updated_at = now
    else:
        db.add(
            Recommendation(
                classroom_id=classroom_id,
                rule_code=rule_code,
                category=category,
                priority=priority,
                title=title,
                description=description,
                evidence_summary=evidence_summary,
                estimated_impact=estimated_impact,
                mode=mode,
                created_at=now,
                updated_at=now,
            )
        )


def _auto_clear_recommendation(db: Session, classroom_id: int, mode: str, rule_code: str) -> None:
    """Auto-dismiss an open rule recommendation once the sensor condition returns to normal."""
    open_recs = (
        db.query(Recommendation)
        .filter(
            Recommendation.classroom_id == classroom_id,
            Recommendation.rule_code == rule_code,
            Recommendation.mode == mode,
            Recommendation.is_dismissed.is_(False),
        )
        .all()
    )
    for rec in open_recs:
        rec.is_dismissed = True


def evaluate_recommendations(
    db: Session,
    classroom: Classroom,
    reading: SensorReading,
    anomaly_eval: AnomalyEvaluation,
    now: datetime,
    mode: str,
) -> None:
    """Evaluate all rule-based and AI-backed recommendations against actual telemetry."""

    # Rule 1: Classroom INACTIVE but electricity consumption continues
    if (
        reading.occupancy_status == "INACTIVE"
        and reading.current_valid
        and reading.power_w is not None
        and reading.power_w > float(classroom.standby_power_threshold_w)
    ):
        _upsert_recommendation(
            db,
            classroom.id,
            mode,
            rule_code="REC_INACTIVE_ENERGY_WASTE",
            category="ENERGY_SAVING",
            priority="HIGH",
            title="Turn Off Loads in Unoccupied Classroom",
            description=(
                f"Classroom {classroom.code} has had no PIR motion beyond its "
                f"{classroom.occupancy_timeout_sec}s inactivity timeout, yet electrical load remains active."
            ),
            evidence_summary=(
                f"Occupancy=INACTIVE | Power={reading.power_w:.2f} W "
                f"(Current={reading.current_a:.3f} A > standby {classroom.standby_power_threshold_w:.2f} W)"
            ),
            estimated_impact=f"Saves ~{reading.power_w:.1f} Wh per idle hour",
            now=now,
        )
    elif reading.occupancy_status == "ACTIVE" or (
        reading.power_w is not None and reading.power_w <= float(classroom.standby_power_threshold_w)
    ):
        _auto_clear_recommendation(db, classroom.id, mode, "REC_INACTIVE_ENERGY_WASTE")

    # Rule 2: Temperature outside configured comfort band
    if reading.dht_valid and reading.temperature_c is not None:
        t = reading.temperature_c
        if t > float(classroom.comfort_temp_max):
            _upsert_recommendation(
                db,
                classroom.id,
                mode,
                rule_code="REC_TEMP_HIGH",
                category="THERMAL_COMFORT",
                priority="HIGH" if t > float(classroom.comfort_temp_max) + 3.0 else "MEDIUM",
                title="Reduce Elevated Classroom Temperature",
                description="Enable fans/ventilation or adjust HVAC cooling setpoint to restore thermal comfort.",
                evidence_summary=f"Temperature={t:.1f}°C > max comfort {classroom.comfort_temp_max:.1f}°C",
                estimated_impact="Improves thermal comfort score",
                now=now,
            )
            _auto_clear_recommendation(db, classroom.id, mode, "REC_TEMP_LOW")
        elif t < float(classroom.comfort_temp_min):
            _upsert_recommendation(
                db,
                classroom.id,
                mode,
                rule_code="REC_TEMP_LOW",
                category="THERMAL_COMFORT",
                priority="MEDIUM",
                title="Classroom Temperature Below Comfort Range",
                description="Reduce cooling output or close exterior vents to avoid over-cooling and wasted HVAC energy.",
                evidence_summary=f"Temperature={t:.1f}°C < min comfort {classroom.comfort_temp_min:.1f}°C",
                estimated_impact="Prevents over-cooling energy waste",
                now=now,
            )
            _auto_clear_recommendation(db, classroom.id, mode, "REC_TEMP_HIGH")
        else:
            _auto_clear_recommendation(db, classroom.id, mode, "REC_TEMP_HIGH")
            _auto_clear_recommendation(db, classroom.id, mode, "REC_TEMP_LOW")

    # Rule 3: Humidity out of comfort range
    if reading.dht_valid and reading.humidity_pct is not None:
        rh = reading.humidity_pct
        if rh > float(classroom.comfort_humidity_max) or rh < float(classroom.comfort_humidity_min):
            direction = "high" if rh > float(classroom.comfort_humidity_max) else "low"
            _upsert_recommendation(
                db,
                classroom.id,
                mode,
                rule_code="REC_HUMIDITY_OUT_OF_RANGE",
                category="THERMAL_COMFORT",
                priority="MEDIUM",
                title=f"Address {direction.capitalize()} Classroom Humidity",
                description=(
                    "Increase fresh-air ventilation or dehumidification."
                    if direction == "high"
                    else "Check air circulation; indoor air humidity is below comfort target."
                ),
                evidence_summary=(
                    f"Humidity={rh:.1f}% (target {classroom.comfort_humidity_min:.0f}–"
                    f"{classroom.comfort_humidity_max:.0f}%)"
                ),
                estimated_impact="Improves air quality & student focus",
                now=now,
            )
        else:
            _auto_clear_recommendation(db, classroom.id, mode, "REC_HUMIDITY_OUT_OF_RANGE")

    # Rule 4: Insufficient lighting while occupied
    if reading.ldr_valid and reading.occupancy_status == "ACTIVE":
        low_light = False
        evidence = ""
        if reading.estimated_lux is not None and reading.estimated_lux < float(classroom.comfort_lux_min):
            low_light = True
            evidence = f"Estimated illumination={reading.estimated_lux:.0f} lux < target {classroom.comfort_lux_min:.0f} lux"
        elif reading.ldr_raw is not None and reading.ldr_raw < int(classroom.ldr_raw_min):
            low_light = True
            evidence = f"LDR raw ADC={reading.ldr_raw} < minimum threshold {classroom.ldr_raw_min}"

        if low_light:
            _upsert_recommendation(
                db,
                classroom.id,
                mode,
                rule_code="REC_LOW_LIGHTING",
                category="LIGHTING",
                priority="MEDIUM",
                title="Increase Classroom Lighting While Occupied",
                description="Classroom is ACTIVE with insufficient illumination. Open window blinds first or switch on LED task lighting.",
                evidence_summary=evidence,
                estimated_impact="Reduces eye strain with daylight-first priority",
                now=now,
            )
        else:
            _auto_clear_recommendation(db, classroom.id, mode, "REC_LOW_LIGHTING")

    # Rule 5: Unusually high noise levels
    if reading.sound_valid:
        high_noise = False
        noise_ev = ""
        if reading.estimated_db is not None and reading.estimated_db > float(classroom.noise_db_threshold):
            high_noise = True
            noise_ev = f"Noise={reading.estimated_db:.1f} dB > threshold {classroom.noise_db_threshold:.1f} dB"
        elif reading.sound_raw is not None and reading.sound_raw > int(classroom.noise_raw_threshold):
            high_noise = True
            noise_ev = f"Sound raw ADC={reading.sound_raw} > threshold {classroom.noise_raw_threshold}"

        if high_noise:
            _upsert_recommendation(
                db,
                classroom.id,
                mode,
                rule_code="REC_HIGH_NOISE",
                category="ACOUSTIC",
                priority="MEDIUM",
                title="Mitigate Elevated Classroom Noise",
                description="Sound levels exceed classroom acoustic threshold. Close corridor doors or inspect noisy equipment.",
                evidence_summary=noise_ev,
                estimated_impact="Improves lecture intelligibility",
                now=now,
            )
        else:
            _auto_clear_recommendation(db, classroom.id, mode, "REC_HIGH_NOISE")

    # Rule 6: AI-detected energy anomaly
    if anomaly_eval.is_anomaly:
        _upsert_recommendation(
            db,
            classroom.id,
            mode,
            rule_code="REC_AI_ENERGY_ANOMALY",
            category="AI_INSIGHT",
            priority="HIGH",
            title="Inspect Unusual Power Consumption Pattern",
            description="Isolation Forest detected an atypical electrical load relative to historical classroom patterns.",
            evidence_summary=anomaly_eval.reason or "Isolation Forest outlier detected",
            estimated_impact="Prevents equipment fault or hidden energy waste",
            now=now,
        )
