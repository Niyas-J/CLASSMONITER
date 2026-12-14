"""Professional CSV & Branded PDF Report Generator using PyMuPDF."""

from datetime import datetime, timedelta
import io
import pandas as pd
from sqlalchemy.orm import Session

from backend.models import Alert, Classroom, Device, EnergyConsumption, Recommendation, SensorReading
from backend.services.efficiency import compute_energy_efficiency_score
from backend.services.waste import compute_classroom_waste


REPORT_WINDOWS = {
    "daily_classroom": ("Daily Classroom Report", 1),
    "weekly_energy": ("Weekly Energy Report", 7),
    "monthly_environmental": ("Monthly Environmental Report", 30),
    "ai_anomaly": ("AI Anomaly Detection Report", 30),
    "hardware_health": ("Hardware Health & Diagnostics Report", 7),
}


def generate_report_data(
    db: Session,
    classroom: Classroom,
    report_type: str,
    mode: str,
) -> dict:
    """Gather report statistics, readings, alerts, and recommendations for `report_type`."""
    title, days = REPORT_WINDOWS.get(report_type, ("Classroom Report", 7))
    end_dt = datetime.utcnow()
    start_dt = end_dt - timedelta(days=days)

    readings = (
        db.query(SensorReading)
        .filter(
            SensorReading.classroom_id == classroom.id,
            SensorReading.mode == mode,
            SensorReading.recorded_at >= start_dt,
        )
        .order_by(SensorReading.recorded_at.asc())
        .all()
    )
    energy_rows = (
        db.query(EnergyConsumption)
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == mode,
            EnergyConsumption.recorded_at >= start_dt,
        )
        .order_by(EnergyConsumption.recorded_at.asc())
        .all()
    )
    alerts = (
        db.query(Alert)
        .filter(
            Alert.classroom_id == classroom.id,
            Alert.mode == mode,
            Alert.created_at >= start_dt,
        )
        .order_by(Alert.created_at.desc())
        .limit(20)
        .all()
    )
    recs = (
        db.query(Recommendation)
        .filter(
            Recommendation.classroom_id == classroom.id,
            Recommendation.mode == mode,
            Recommendation.is_dismissed.is_(False),
        )
        .limit(15)
        .all()
    )
    devices = db.query(Device).filter(Device.classroom_id == classroom.id).all()

    temps = [float(r.temperature_c) for r in readings if r.dht_valid and r.temperature_c is not None]
    hums = [float(r.humidity_pct) for r in readings if r.dht_valid and r.humidity_pct is not None]
    comforts = [float(r.comfort_score) for r in readings if r.comfort_score is not None]
    powers = [float(r.power_w) for r in energy_rows if r.power_w is not None]
    anomalies = [e for e in energy_rows if e.is_anomaly]

    waste = compute_classroom_waste(db, classroom, mode=mode, hours=days * 24)
    efficiency = compute_energy_efficiency_score(db, classroom, mode=mode)

    stats = {
        "Readings Count": len(readings),
        "Avg Temperature (C)": f"{sum(temps)/len(temps):.2f}" if temps else "N/A",
        "Avg Humidity (%)": f"{sum(hums)/len(hums):.2f}" if hums else "N/A",
        "Avg Comfort Score": f"{sum(comforts)/len(comforts):.1f}/100" if comforts else "N/A",
        "Energy Efficiency Index": f"{efficiency['score']}/100 ({efficiency['grade']})" if efficiency["score"] is not None else "N/A",
        "Avg Power (W)": f"{sum(powers)/len(powers):.2f}" if powers else "N/A",
        "Measured Energy (kWh)": f"{waste['total_kwh']:.5f}",
        "Wasted Idle Energy (kWh)": f"{waste['wasted_kwh']:.5f}",
        "AI Anomalies Flagged": len(anomalies),
        "Alerts Logged": len(alerts),
    }

    return {
        "title": title,
        "report_type": report_type,
        "classroom_code": classroom.code,
        "classroom_name": classroom.name,
        "mode": mode,
        "period_start": start_dt.strftime("%Y-%m-%d %H:%M UTC"),
        "period_end": end_dt.strftime("%Y-%m-%d %H:%M UTC"),
        "stats": stats,
        "readings": readings,
        "anomalies": anomalies,
        "alerts": alerts,
        "recommendations": recs,
        "devices": devices,
    }


def export_report_csv(report_data: dict) -> bytes:
    """Export report rows to UTF-8 CSV."""
    rows = []
    for r in report_data["readings"]:
        rows.append(
            {
                "recorded_at": r.recorded_at.isoformat(),
                "device_id": r.device_id,
                "mode": r.mode,
                "temperature_c": r.temperature_c,
                "humidity_pct": r.humidity_pct,
                "ldr_raw": r.ldr_raw,
                "estimated_lux": r.estimated_lux,
                "sound_raw": r.sound_raw,
                "estimated_db": r.estimated_db,
                "occupancy_status": r.occupancy_status,
                "current_a": r.current_a,
                "power_w": r.power_w,
                "comfort_score": r.comfort_score,
                "data_quality_status": r.data_quality_status,
            }
        )
    df = pd.DataFrame(rows)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8")


def export_report_pdf(report_data: dict) -> bytes:
    """Generate a clean branded PDF report using PyMuPDF."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4 portrait
    y = 48

    def write_line(text: str, size: float = 10.5, bold: bool = False, color=(0.11, 0.11, 0.12), gap: float = 16):
        nonlocal page, y
        if y > 785:
            page = doc.new_page(width=595, height=842)
            y = 48
        fontname = "helv" if not bold else "hebo"
        page.insert_text((44, y), text[:105], fontsize=size, fontname=fontname, color=color)
        y += gap

    # Branding Header
    write_line("SMART CLASSROOM INTELLIGENCE", size=17, bold=True, color=(0.0, 0.48, 1.0), gap=18)
    write_line("Intelligence for Better Learning Environments.", size=9.5, color=(0.43, 0.43, 0.45), gap=22)
    page.draw_line((44, y - 8), (550, y - 8), color=(0.88, 0.88, 0.90), width=1)

    write_line(report_data["title"], size=14, bold=True, gap=18)
    write_line(
        f"Classroom: {report_data['classroom_code']} — {report_data['classroom_name']}  |  Mode: {report_data['mode']}",
        size=10,
        gap=15,
    )
    write_line(
        f"Reporting Period: {report_data['period_start']} to {report_data['period_end']}",
        size=9.5,
        color=(0.43, 0.43, 0.45),
        gap=22,
    )

    # Key Statistics
    write_line("1. Key Statistics", size=12, bold=True, gap=16)
    for k, v in report_data["stats"].items():
        write_line(f"  • {k}: {v}", size=10, gap=14)
    y += 8

    # Hardware Diagnostics (if relevant or always included)
    write_line("2. Hardware Nodes", size=12, bold=True, gap=16)
    if report_data["devices"]:
        for d in report_data["devices"]:
            write_line(
                f"  • {d.device_id} ({d.mode}) — Status: {d.connection_status}, Model: {d.current_sensor_model}, FW: {d.firmware_version}",
                size=9.5,
                gap=14,
            )
    else:
        write_line("  • No devices registered for this classroom.", size=9.5, gap=14)
    y += 8

    # Alerts
    write_line("3. Alerts Summary", size=12, bold=True, gap=16)
    if report_data["alerts"]:
        for a in report_data["alerts"][:10]:
            write_line(
                f"  • [{a.severity}] {a.title} ({a.created_at.strftime('%Y-%m-%d %H:%M UTC')})",
                size=9.5,
                gap=14,
            )
    else:
        write_line("  • No alerts logged during this reporting period.", size=9.5, gap=14)
    y += 8

    # Anomalies
    if report_data["anomalies"]:
        write_line("4. AI Energy Anomalies (Isolation Forest)", size=12, bold=True, gap=16)
        for an in report_data["anomalies"][:8]:
            write_line(
                f"  • {an.recorded_at.strftime('%Y-%m-%d %H:%M')} | {an.power_w:.2f} W | {an.anomaly_reason}",
                size=9,
                gap=14,
            )
        y += 8

    # Recommendations
    write_line("5. Actionable Recommendations", size=12, bold=True, gap=16)
    if report_data["recommendations"]:
        for r in report_data["recommendations"][:8]:
            write_line(f"  • [{r.priority}] {r.title} — {r.evidence_summary}", size=9.5, gap=14)
    else:
        write_line("  • No active optimization recommendations.", size=9.5, gap=14)

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
