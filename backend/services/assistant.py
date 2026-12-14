"""Interactive AI Classroom Assistant grounded strictly in live DB & ML state.

Uses deterministic Python analytics over real database records. Never fabricates telemetry.
"""

from sqlalchemy.orm import Session

from backend.models import Alert, Classroom, Device, EnergyConsumption, Recommendation, SensorReading
from backend.services.comfort import compute_comfort_score
from backend.services.efficiency import compute_energy_efficiency_score
from backend.services.occupancy import get_mode_occupancy_state
from backend.services.status import compute_classroom_status
from backend.services.waste import compute_campus_waste_summary, compute_classroom_waste


def answer_classroom_question(
    db: Session,
    question: str,
    classroom_code: str | None,
    mode: str,
) -> dict:
    """Inspect live DB/ML state and produce a structured, grounded assistant response."""
    q_low = question.strip().lower()
    classroom = (
        db.query(Classroom).filter(Classroom.code == classroom_code).first()
        if classroom_code
        else db.query(Classroom).order_by(Classroom.id.asc()).first()
    )
    if not classroom:
        return {
            "answer": "No monitored classroom found in the database.",
            "intent": "error",
            "mode": mode,
            "citations": [],
        }

    latest = (
        db.query(SensorReading)
        .filter(SensorReading.classroom_id == classroom.id, SensorReading.mode == mode)
        .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
        .first()
    )
    occ_status, last_motion = get_mode_occupancy_state(db, classroom.id, mode)
    waste = compute_classroom_waste(db, classroom, mode=mode)
    campus_waste = compute_campus_waste_summary(db, mode=mode)
    efficiency = compute_energy_efficiency_score(db, classroom, mode=mode)
    room_status = compute_classroom_status(db, classroom, mode=mode)

    open_alerts = (
        db.query(Alert)
        .filter(Alert.classroom_id == classroom.id, Alert.mode == mode, Alert.is_resolved.is_(False))
        .order_by(Alert.created_at.desc())
        .all()
    )
    active_recs = (
        db.query(Recommendation)
        .filter(
            Recommendation.classroom_id == classroom.id,
            Recommendation.mode == mode,
            Recommendation.is_dismissed.is_(False),
        )
        .all()
    )
    anomalies = (
        db.query(EnergyConsumption)
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == mode,
            EnergyConsumption.is_anomaly.is_(True),
        )
        .order_by(EnergyConsumption.recorded_at.desc())
        .limit(5)
        .all()
    )

    citations: list[str] = [f"Mode: {mode}", f"Classroom: {classroom.code}"]

    # 1. Which classrooms need attention?
    if any(k in q_low for k in ["attention", "problem", "issue", "critical", "status of classrooms", "which classrooms"]):
        all_rooms = db.query(Classroom).filter(Classroom.is_monitored.is_(True)).all()
        attention_lines = []
        for rm in all_rooms:
            st = compute_classroom_status(db, rm, mode=mode)
            if st["status_color"] in ("RED", "YELLOW", "GRAY"):
                attention_lines.append(
                    f"- **{rm.code}** (`{st['status_color']} — {st['label']}`): {'; '.join(st['reasons'])}"
                )
        if not attention_lines:
            answer = f"All {len(all_rooms)} monitored classroom(s) are currently **GREEN (Normal)** in `{mode}` mode."
        else:
            answer = f"### Classrooms Requiring Attention ({mode})\n\n" + "\n".join(attention_lines)
        return {"answer": answer, "intent": "attention", "mode": mode, "citations": citations}

    # 2. Which classroom consumes the most energy? / Energy Waste & Savings
    if any(k in q_low for k in ["most energy", "highest", "waste", "save", "cost", "bill", "tariff", "idle"]):
        top_consumer = max(campus_waste["per_classroom"], key=lambda x: x["total_kwh"], default=waste)
        top_waster = max(campus_waste["per_classroom"], key=lambda x: x["wasted_kwh"], default=waste)
        cur = waste["currency"]
        cost_line = (
            f"Estimated cost wasted: `{cur}{waste['estimated_waste_cost']:.2f}` "
            f"(projected 30-day savings `{cur}{waste['projected_30d_savings']:.2f}` at `{cur}{waste['tariff_per_kwh']:.2f}/kWh`)."
            if waste["financial_savings_available"]
            else "Financial savings unavailable (requires configured tariff > 0 and measurable wasted kWh)."
        )
        answer = (
            f"### Campus Energy & Waste Breakdown ({mode})\n\n"
            f"- **Highest Total Consumption:** `{top_consumer['classroom_code']}` (`{top_consumer['total_kwh']:.5f} kWh`).\n"
            f"- **Highest Wasted Energy:** `{top_waster['classroom_code']}` (`{top_waster['wasted_kwh']:.5f} kWh`).\n"
            f"- **{classroom.code} Efficiency Index:** `{efficiency['score']}/100 ({efficiency['grade']})`.\n"
            f"- **{classroom.code} Wasted Energy:** `{waste['wasted_kwh']:.5f} kWh` across {waste['waste_events_count']} idle intervals.\n"
            f"- {cost_line}"
        )
        return {"answer": answer, "intent": "energy_waste", "mode": mode, "citations": citations}

    # 3. Are there any unusual energy patterns? (AI Anomaly Detection)
    if any(k in q_low for k in ["anomaly", "anomalies", "unusual", "ml", "machine learning", "isolation", "spike"]):
        total_energy_pts = (
            db.query(EnergyConsumption)
            .filter(
                EnergyConsumption.classroom_id == classroom.id,
                EnergyConsumption.mode == mode,
                EnergyConsumption.power_w.isnot(None),
            )
            .count()
        )
        if total_energy_pts < 30:
            answer = (
                f"### Isolation Forest Status ({classroom.code} · {mode})\n\n"
                f"Collecting baseline data (`{total_energy_pts}/30` valid samples required). "
                "No synthetic anomalies are generated until 30 samples exist."
            )
        elif not anomalies:
            answer = (
                f"### Isolation Forest Status ({classroom.code} · {mode})\n\n"
                f"Evaluated `{total_energy_pts}` samples — **0 unusual energy patterns** detected."
            )
        else:
            bullets = "\n".join(
                f"- `{a.recorded_at.strftime('%Y-%m-%d %H:%M')} UTC` · **{a.power_w:.2f} W** "
                f"(score `{a.anomaly_score:.4f}`): {a.anomaly_reason}"
                for a in anomalies
            )
            answer = (
                f"### Unusual Energy Patterns Detected ({classroom.code} · {mode})\n\n"
                f"Isolation Forest flagged **{len(anomalies)} recent anomalies**:\n{bullets}"
            )
        citations.append(f"Samples: {total_energy_pts}")
        return {"answer": answer, "intent": "anomaly", "mode": mode, "citations": citations}

    # 4. Why is the comfort score low? / Current classroom condition?
    if any(k in q_low for k in ["comfort", "condition", "temp", "humidity", "light", "lux", "noise", "low"]):
        if not latest:
            return {
                "answer": f"No sensor readings recorded yet for `{classroom.code}` in `{mode}` mode.",
                "intent": "comfort",
                "mode": mode,
                "citations": citations,
            }
        comfort = compute_comfort_score(
            classroom,
            latest.temperature_c if latest.dht_valid else None,
            latest.humidity_pct if latest.dht_valid else None,
            latest.ldr_raw if latest.ldr_valid else None,
            latest.estimated_lux if latest.ldr_valid else None,
        )
        sug_lines = "\n".join(f"- {s}" for s in comfort.suggestions)
        answer = (
            f"### Current Classroom Condition ({classroom.code} · {mode})\n\n"
            f"- **Overall Status:** `{room_status['status_color']} ({room_status['label']})`\n"
            f"- **Occupancy:** `{occ_status}` · **Comfort Score:** `{comfort.overall_score}/100 ({comfort.status})`\n"
            f"- **Temperature:** `{latest.temperature_c} °C` (score `{comfort.temp_score}`) · "
            f"**Humidity:** `{latest.humidity_pct} %` (score `{comfort.humidity_score}`)\n"
            f"- **Lighting:** `{latest.estimated_lux or latest.ldr_raw}` (score `{comfort.light_score}`) · "
            f"**Power:** `{latest.power_w} W`\n\n"
            f"**Diagnosis & Suggestions:**\n{sug_lines}"
        )
        citations.append(f"Reading ID: {latest.id}")
        return {"answer": answer, "intent": "comfort", "mode": mode, "citations": citations}

    # 5. What are today's recommendations?
    if any(k in q_low for k in ["recommend", "today", "action", "suggest"]):
        if not active_recs:
            return {
                "answer": f"No active recommendations for `{classroom.code}` in `{mode}` mode right now.",
                "intent": "recommendations",
                "mode": mode,
                "citations": citations,
            }
        rec_lines = "\n".join(
            f"- **[{r.priority}] {r.title}:** {r.description} _(Evidence: {r.evidence_summary})_"
            for r in active_recs
        )
        return {
            "answer": f"### Active Recommendations ({classroom.code} · {mode})\n\n{rec_lines}",
            "intent": "recommendations",
            "mode": mode,
            "citations": citations,
        }

    # 6. Hardware / ESP32 diagnostics
    if any(k in q_low for k in ["hardware", "esp32", "sensor", "pin", "wifi", "device"]):
        dev = db.query(Device).filter(Device.classroom_id == classroom.id, Device.mode == "LIVE").first()
        if not dev:
            answer = f"No physical LIVE ESP32 device registered for `{classroom.code}` yet."
        else:
            answer = (
                f"### Hardware Diagnostics ({dev.device_id})\n\n"
                f"- **Connection:** `{dev.connection_status}` (RSSI: `{dev.wifi_rssi} dBm`)\n"
                f"- **Sensors:** DHT22=`{dev.dht_status}`, LDR=`{dev.ldr_status}`, PIR=`{dev.pir_status}`, "
                f"Sound=`{dev.sound_status}`, Current(`{dev.current_sensor_model}`)=`{dev.current_sensor_status}`"
            )
        return {"answer": answer, "intent": "hardware", "mode": mode, "citations": citations}

    # Default Executive Briefing
    rec_lines = "\n".join(f"- **{r.priority}:** {r.title}" for r in active_recs[:4]) or "- No active recommendations."
    answer = (
        f"### Smart Classroom Briefing ({classroom.code} · {mode})\n\n"
        f"- **Status:** `{room_status['status_color']} ({room_status['label']})` · **Occupancy:** `{occ_status}`\n"
        f"- **Comfort Index:** `{latest.comfort_score if latest else '—'}/100` · "
        f"**Energy Efficiency Index:** `{efficiency['score']}/100 ({efficiency['grade']})`\n"
        f"- **Open Alerts:** `{len(open_alerts)}` · **Recent AI Anomalies:** `{len(anomalies)}`\n\n"
        f"**Top Recommendations:**\n{rec_lines}"
    )
    return {"answer": answer, "intent": "summary", "mode": mode, "citations": citations}
