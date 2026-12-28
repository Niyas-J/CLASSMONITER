"""Dashboard Views 1–6 (Graph-Free, Plain, Easy-to-Understand UI):
1. Dashboard (Main Overview)
2. Live Monitoring
3. Occupancy (+ Live Camera, Training & Teacher SMS/WhatsApp Alerts)
4. Energy Monitoring
5. Comfort Analysis
6. AI Anomaly Detection
"""

import base64
import pandas as pd
import streamlit as st

from frontend.api_client import api_get, api_post
from frontend.camera_widget import render_live_camera_component
from frontend.styles import kpi_card, page_header, status_pill


def _fmt_ts(ts: str | None) -> str:
    if not ts:
        return "—"
    return ts.replace("T", " ")[:19] + " UTC"


def _env_status(val: float | None, low: float, high: float, crit_margin: float = 3.0) -> tuple[str, str]:
    if val is None:
        return "Not Connected", "slate"
    if low <= val <= high:
        return "Normal", "green"
    if val > high + crit_margin or val < low - crit_margin:
        return "Critical", "red"
    return "Warning", "amber"


# ==============================================================================
# 1. Main Dashboard (Clean Card Overview — No Cluttered Graphs)
# ==============================================================================

def render_dashboard(mode: str, classroom_code: str, snap: dict | None = None) -> None:
    page_header(
        "Live Classroom Dashboard",
        f"Focused overview of active sensors, student presence, power load, and alerts ({classroom_code})",
    )

    if snap is None:
        snap = api_get("/api/v1/live-snapshot", {"classroom_code": classroom_code, "mode": mode})

    cfg = snap["settings"]["classroom"]
    readings = snap.get("readings", [])
    occ_resp = snap["occupancy"]
    energy_resp = snap["energy"]
    comfort_resp = snap["comfort"]
    anom_resp = snap["anomalies"]
    recs = snap.get("recommendations", [])
    alerts = snap.get("alerts", {}).get("alerts", [])
    notif_resp = snap["notifications"]
    scan = snap.get("hardware_scan", {})

    occ_st = occ_resp["current_status"]
    pres_lbl = occ_resp.get("presence_label", occ_st)
    occ_tone = "green" if occ_st == "ACTIVE" else ("amber" if occ_st == "INACTIVE" else "slate")

    if not readings:
        st.info(
            "Waiting for sensor readings in this mode. "
            "Connect your ESP32 in **Hardware & USB**, use **Presence & Camera**, or switch to **DEMO** in **Settings**."
        )

    curr = readings[-1] if readings else None
    ts_str = _fmt_ts(curr["recorded_at"]) if curr else "Waiting"

    # Row 1: Only the core required live metrics (Presence, Temp, Humidity, Power)
    r1, r2, r3, r4 = st.columns(4)
    with r1:
        kpi_card(
            "Student Presence",
            "PRESENT" if occ_st == "ACTIVE" else ("FREE" if occ_st == "INACTIVE" else "WAITING"),
            f"Active: {occ_resp.get('today_active_minutes', 0):.0f}m · Free: {occ_resp.get('today_free_minutes', 0):.0f}m",
            status_pill(pres_lbl, occ_tone),
        )
    with r2:
        if curr and curr["dht_valid"] and curr["temperature_c"] is not None:
            t_val = float(curr["temperature_c"])
            lbl, tone = _env_status(t_val, cfg["comfort_temp_min"], cfg["comfort_temp_max"])
            kpi_card("Temperature", f"{t_val:.1f} °C", f"Target: {cfg['comfort_temp_min']}–{cfg['comfort_temp_max']} °C · {ts_str}", status_pill(lbl, tone))
        else:
            kpi_card("Temperature", "NOT CONNECTED" if curr else "—", f"DHT sensor · {ts_str}", status_pill("Critical" if curr else "Waiting", "red" if curr else "slate"))
    with r3:
        if curr and curr["dht_valid"] and curr["humidity_pct"] is not None:
            h_val = float(curr["humidity_pct"])
            lbl, tone = _env_status(h_val, cfg["comfort_humidity_min"], cfg["comfort_humidity_max"], crit_margin=10.0)
            kpi_card("Humidity", f"{h_val:.1f} %", f"Target: {cfg['comfort_humidity_min']}–{cfg['comfort_humidity_max']} % · {ts_str}", status_pill(lbl, tone))
        else:
            kpi_card("Humidity", "NOT CONNECTED" if curr else "—", f"DHT sensor · {ts_str}", status_pill("Critical" if curr else "Waiting", "red" if curr else "slate"))
    with r4:
        e_lat = energy_resp["latest"]
        if curr and curr["current_valid"] and e_lat["power_w"] is not None:
            kpi_card("Electrical Power", f"{e_lat['power_w']:.2f} W", f"{e_lat['current_a']:.3f} A @ {energy_resp['nominal_voltage_v']:.1f}V · {e_lat['cumulative_kwh']:.4f} kWh", status_pill("Measured", "blue"))
        else:
            kpi_card("Electrical Power", "NO LOAD / OFF" if curr else "—", "Current sensor idle or uncalibrated", status_pill("Idle", "slate"))

    # Row 2: Mapped Digital Sensor, Comfort & AI, Teacher Alerts
    m1, m2, m3 = st.columns(3)
    with m1:
        role = scan.get("lm393_role", "PIR")
        if not curr:
            kpi_card(f"Mapped Sensor ({role})", "—", "Configure in Hardware & USB", status_pill("Waiting", "slate"))
        elif role == "SOUND":
            s_val = f"{curr['estimated_db']:.1f} dB" if curr["estimated_db"] is not None else ("TRIGGERED" if curr.get("sound_raw", 0) > 2000 else "QUIET")
            kpi_card("Mapped Sensor (SOUND)", s_val, f"LM393 Sound ({curr['sound_mode']})", status_pill("Active" if curr["sound_valid"] else "Idle", "blue" if curr["sound_valid"] else "slate"))
        elif role == "LDR":
            l_val = f"{curr['estimated_lux']:.0f} lux" if curr["estimated_lux"] is not None else ("BRIGHT" if curr.get("ldr_raw", 0) > 2000 else "DIM")
            kpi_card("Mapped Sensor (LDR)", l_val, f"LM393 Light ({curr['ldr_mode']})", status_pill("Active" if curr["ldr_valid"] else "Idle", "blue" if curr["ldr_valid"] else "slate"))
        else:
            trig = bool(curr["motion_detected"])
            kpi_card("Mapped Sensor (PIR)", "TRIGGERED" if trig else "NO MOTION", f"GPIO 27 · Timeout {cfg['occupancy_timeout_sec']}s", status_pill("Motion" if trig else "Calm", "green" if trig else "slate"))
    with m2:
        c_score = comfort_resp["overall_score"]
        c_stat = comfort_resp["status"]
        c_tone = "green" if c_stat == "OPTIMAL" else ("blue" if c_stat == "ACCEPTABLE" else ("amber" if c_stat == "SUBOPTIMAL" else "slate"))
        ai_txt = f"AI: {len(anom_resp.get('anomalies', []))} anomalies" if anom_resp["model_ready"] else f"AI warmup ({anom_resp['valid_samples']}/{anom_resp['min_samples_required']})"
        kpi_card("Comfort & AI Status", f"{c_score:.1f} / 100" if c_score is not None else "—", ai_txt, status_pill(c_stat, c_tone))
    with m3:
        n_cfg = notif_resp["config"]
        latest_notif = notif_resp["logs"][0] if notif_resp.get("logs") else None
        n_sub = f"Last: {latest_notif['event_type']} ({latest_notif['delivery_status']})" if latest_notif else f"Channel: {n_cfg['notify_channel']}"
        kpi_card("Teacher SMS / WhatsApp", n_cfg["teacher_phone_masked"], n_sub, status_pill("Ready" if n_cfg["provider_ready"] else "Setup Needed", "green" if n_cfg["provider_ready"] else "amber"))

    # Active Recommendations / Alerts (compact)
    if recs or alerts:
        st.markdown("#### Active Recommendations & Alerts")
        for r in recs[:3]:
            tone = "red" if r["priority"] == "HIGH" else "amber"
            st.markdown(
                f"""
                <div class="sc-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                        <b>{r['title']}</b>
                        {status_pill(r['priority'], tone)}
                    </div>
                    <div class="sc-card-sub">{r['description']} · <span class="mono">{r['evidence_summary']}</span></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        for a in alerts[:2]:
            sev_tone = "red" if a["severity"] == "CRITICAL" else "amber"
            st.markdown(
                f"""
                <div class="sc-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                        <b>{a['title']}</b>
                        {status_pill(a['severity'], sev_tone)}
                    </div>
                    <div class="sc-card-sub">{a['description']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    if readings:
        st.markdown("#### Recent Live Readings")
        df = pd.DataFrame(list(reversed(readings)))
        cols = ["recorded_at", "temperature_c", "humidity_pct", "occupancy_status", "current_a", "power_w", "comfort_score"]
        st.dataframe(df[[c for c in cols if c in df.columns]], width="stretch", hide_index=True)


# ==============================================================================
# 2. Live Monitoring (Clean Cards + Recent Readings Table, No Graphs)
# ==============================================================================

def render_live_monitoring(mode: str, classroom_code: str) -> None:
    page_header("Live Environmental Monitoring", "Simple live readings and recent history table (no charts)")
    resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 50})
    settings_resp = api_get("/api/v1/settings", {"classroom_code": classroom_code})
    cfg = settings_resp["classroom"]
    readings = resp.get("readings", [])

    if not readings:
        st.info("No sensor readings received yet in this mode.")
        return

    curr = readings[-1]
    ts_str = _fmt_ts(curr["recorded_at"])

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if curr["dht_valid"] and curr["temperature_c"] is not None:
            t_val = float(curr["temperature_c"])
            lbl, tone = _env_status(t_val, cfg["comfort_temp_min"], cfg["comfort_temp_max"])
            kpi_card("Temperature", f"{t_val:.1f} °C", f"Target: {cfg['comfort_temp_min']}–{cfg['comfort_temp_max']} °C", status_pill(lbl, tone))
        else:
            kpi_card("Temperature", "NOT CONNECTED", f"Updated: {ts_str}", status_pill("Critical", "red"))
    with c2:
        if curr["dht_valid"] and curr["humidity_pct"] is not None:
            h_val = float(curr["humidity_pct"])
            lbl, tone = _env_status(h_val, cfg["comfort_humidity_min"], cfg["comfort_humidity_max"], crit_margin=10.0)
            kpi_card("Humidity", f"{h_val:.1f} %", f"Target: {cfg['comfort_humidity_min']}–{cfg['comfort_humidity_max']} %", status_pill(lbl, tone))
        else:
            kpi_card("Humidity", "NOT CONNECTED", f"Updated: {ts_str}", status_pill("Critical", "red"))
    with c3:
        if curr["ldr_valid"] and (curr["estimated_lux"] is not None or curr["ldr_raw"] is not None):
            l_val = f"{curr['estimated_lux']:.0f} lux" if curr["estimated_lux"] is not None else f"ADC {curr['ldr_raw']}"
            kpi_card("Light (LDR)", l_val, f"Raw ADC: {curr['ldr_raw']} ({curr['ldr_mode']})", status_pill("Active", "green"))
        else:
            kpi_card("Light (LDR)", "NOT CONNECTED", f"Updated: {ts_str}", status_pill("Critical", "red"))
    with c4:
        if curr["sound_valid"] and (curr["estimated_db"] is not None or curr["sound_raw"] is not None):
            s_val = f"{curr['estimated_db']:.1f} dB" if curr["estimated_db"] is not None else f"ADC {curr['sound_raw']}"
            kpi_card("Noise (Sound)", s_val, f"Raw ADC: {curr['sound_raw']} ({curr['sound_mode']})", status_pill("Active", "green"))
        else:
            kpi_card("Noise (Sound)", "NOT CONNECTED", f"Updated: {ts_str}", status_pill("Critical", "red"))

    st.markdown("#### Recent Readings Table")
    df = pd.DataFrame(list(reversed(readings)))
    cols = ["recorded_at", "temperature_c", "humidity_pct", "ldr_raw", "sound_raw", "occupancy_status", "current_a", "power_w", "comfort_score"]
    st.dataframe(df[[c for c in cols if c in df.columns]], width="stretch", hide_index=True)

    st.download_button(
        "Download Readings CSV",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name=f"classroom_{classroom_code}_{mode.lower()}_readings.csv",
        mime="text/csv",
    )


# ==============================================================================
# 3. Occupancy (+ Live Camera Option, Training & Teacher SMS/WhatsApp)
# ==============================================================================

def render_occupancy(mode: str, classroom_code: str) -> None:
    page_header(
        "Student Presence, Live Camera & Teacher Alerts",
        "Train the live camera to detect students and automatically send SMS / WhatsApp text messages to the teacher",
    )
    occ = api_get("/api/v1/occupancy", {"classroom_code": classroom_code, "mode": mode})
    notif_resp = api_get("/api/v1/notifications", {"classroom_code": classroom_code, "mode": mode, "limit": 20})

    status = occ["current_status"]
    pres_lbl = occ.get("presence_label", status)
    tone = "green" if status == "ACTIVE" else ("amber" if status == "INACTIVE" else "slate")
    sess_min = round(occ.get("current_session_sec", 0) / 60.0, 1)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card("Student Presence", "PRESENT" if status == "ACTIVE" else ("CLASSROOM FREE" if status == "INACTIVE" else "UNKNOWN"), f"In current state for {sess_min} min", status_pill(pres_lbl, tone))
    with c2:
        kpi_card("Today's Presence", f"{occ.get('today_active_minutes', 0):.0f} min", f"Free / Empty today: {occ.get('today_free_minutes', 0):.0f} min", status_pill("Today", "blue"))
    with c3:
        kpi_card("Last Movement", _fmt_ts(occ["last_motion_at"]), f"Timeout: {occ['timeout_sec']}s", status_pill("PIR + Camera", "blue"))
    with c4:
        cfg_n = notif_resp["config"]
        kpi_card(
            "Teacher SMS / WhatsApp",
            cfg_n["teacher_phone_masked"],
            f"{cfg_n['notify_channel']} · Free: {'ON' if cfg_n['notify_on_free'] else 'OFF'} · Present: {'ON' if cfg_n['notify_on_presence'] else 'OFF'}",
            status_pill("Ready" if cfg_n["provider_ready"] else "Setup Needed", "green" if cfg_n["provider_ready"] else "amber"),
        )

    st.markdown("#### Live Camera — Train & Auto-Text Teacher When Students Are Present")
    render_live_camera_component(classroom_code=classroom_code, mode=mode)

    # Snapshot fallback for offline / direct Streamlit camera capture
    with st.expander("Snapshot Fallback (Single Photo Capture / Upload)"):
        cam_img = st.camera_input("Take a classroom photo")
        if cam_img is not None:
            b64 = base64.b64encode(cam_img.getvalue()).decode("ascii")
            b1, b2, b3, b4 = st.columns(4)
            with b1:
                if st.button("Save as EMPTY", width="stretch"):
                    res = api_post("/api/v1/camera/sample", {"classroom_code": classroom_code, "label": "EMPTY", "image_base64": b64})
                    st.success(f"Saved EMPTY sample (Empty={res['empty_samples']}, Present={res['present_samples']})")
            with b2:
                if st.button("Save as STUDENTS PRESENT", width="stretch"):
                    res = api_post("/api/v1/camera/sample", {"classroom_code": classroom_code, "label": "STUDENTS_PRESENT", "image_base64": b64})
                    st.success(f"Saved STUDENTS_PRESENT sample (Empty={res['empty_samples']}, Present={res['present_samples']})")
            with b3:
                if st.button("Train Model", width="stretch"):
                    tr = api_post("/api/v1/camera/train", params={"classroom_code": classroom_code})
                    st.info(str(tr))
            with b4:
                if st.button("Detect & Text Teacher", type="primary", width="stretch"):
                    det = api_post("/api/v1/camera/detect", {"classroom_code": classroom_code, "mode": mode, "image_base64": b64, "send_alert": True})
                    st.success(f"Students Present: {det['students_present']} | Notification: {det.get('teacher_notification')}")

    # Teacher SMS / WhatsApp Panel
    st.markdown("#### Teacher SMS / WhatsApp Notification Log")
    col_t1, col_t2 = st.columns([2.2, 1.0])
    with col_t1:
        if not notif_resp["config"]["provider_ready"]:
            st.warning(
                "Set the teacher's phone number in **System Settings** and add your **Twilio** or **CallMeBot** credentials in `.env` to send real texts."
            )
    with col_t2:
        if st.button("Send Test 'Classroom Free' Text", type="primary", width="stretch"):
            res = api_post("/api/v1/notifications/test", {"classroom_code": classroom_code, "event_type": "CLASSROOM_FREE"})
            st.info(f"{res['status']}: {res['provider_response']}")
            st.rerun()

    logs = notif_resp.get("logs", [])
    if logs:
        st.dataframe(pd.DataFrame(logs), width="stretch", hide_index=True)
    else:
        st.caption("No teacher messages logged yet.")

    history = occ.get("history", [])
    if history:
        st.markdown("#### Presence Session History")
        st.dataframe(pd.DataFrame(history), width="stretch", hide_index=True)


# ==============================================================================
# 4. Energy Monitoring (No Graphs — Clean Cards & Summary Table)
# ==============================================================================

def render_energy(mode: str, classroom_code: str) -> None:
    page_header("Energy Monitoring", "Current, configured voltage, power draw, and energy usage (clean table view)")
    energy = api_get("/api/v1/energy", {"classroom_code": classroom_code, "mode": mode, "limit": 100})
    waste_resp = api_get("/api/v1/energy/waste", {"classroom_code": classroom_code, "mode": mode})
    latest = energy["latest"]
    waste = waste_resp["classroom"]

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if latest["current_a"] is not None:
            kpi_card("Current (A)", f"{latest['current_a']:.3f} A", "Calibrated current sensor reading", status_pill("Measured", "blue"))
        else:
            kpi_card("Current (A)", "NOT CONFIGURED", "Current sensor uncalibrated or offline", status_pill("Not Connected", "slate"))
    with c2:
        kpi_card("Configured Voltage", f"{energy['nominal_voltage_v']:.1f} V ({energy['supply_type']})", "Editable in System Settings", status_pill(energy["supply_type"], "slate"))
    with c3:
        p_val = f"{latest['power_w']:.2f} W" if latest["power_w"] is not None else "—"
        kpi_card("Power (W)", p_val, "P = V × I", status_pill("Calculated", "blue"))
    with c4:
        kpi_card(
            "Energy Consumed",
            f"{latest['cumulative_kwh']:.5f} kWh",
            f"Today: {energy['today_kwh']:.5f} kWh · Idle waste: {waste['wasted_kwh']:.5f} kWh",
            status_pill("Wasting" if waste["currently_wasting"] else "Normal", "amber" if waste["currently_wasting"] else "green"),
        )

    series = energy.get("series", [])
    if not series:
        st.info("No energy readings available yet.")
        return

    df = pd.DataFrame(list(reversed(series)))
    st.markdown("#### Recent Electrical Readings")
    cols = ["recorded_at", "current_a", "voltage_v", "power_w", "energy_kwh_interval", "cumulative_kwh", "is_occupied", "ai_status"]
    st.dataframe(df[[c for c in cols if c in df.columns]], width="stretch", hide_index=True)


# ==============================================================================
# 5. Comfort Analysis (No Graphs — Clean Cards & Progress Bars)
# ==============================================================================

def render_comfort(mode: str, classroom_code: str) -> None:
    page_header("Classroom Comfort Analysis", "Indicative comfort score based on temperature, humidity, and light intensity")
    comfort = api_get("/api/v1/comfort", {"classroom_code": classroom_code, "mode": mode})

    st.info(f"**Note:** {comfort['disclaimer']}")

    score = comfort["overall_score"]
    status = comfort["status"]
    tone = "green" if status == "OPTIMAL" else ("blue" if status == "ACCEPTABLE" else ("amber" if status == "SUBOPTIMAL" else "red"))

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card("Overall Comfort Score", f"{score:.1f} / 100" if score is not None else "—", f"Updated: {_fmt_ts(comfort.get('recorded_at'))}", status_pill(status, tone))
    with c2:
        t_s = comfort.get("temp_score")
        kpi_card("Temperature (45%)", f"{t_s:.1f} / 100" if t_s is not None else "—", "Thermal contribution", status_pill("Temp", "blue"))
    with c3:
        h_s = comfort.get("humidity_score")
        kpi_card("Humidity (30%)", f"{h_s:.1f} / 100" if h_s is not None else "—", "Moisture contribution", status_pill("Humidity", "blue"))
    with c4:
        l_s = comfort.get("light_score")
        kpi_card("Light Intensity (25%)", f"{l_s:.1f} / 100" if l_s is not None else "—", "Lighting contribution", status_pill("Light", "blue"))

    st.markdown("#### Suggestions to Improve Classroom Comfort")
    for sug in comfort.get("suggestions", []):
        st.markdown(f"- {sug}")


# ==============================================================================
# 6. AI Anomaly Detection (No Graphs — Clean Summary & Anomaly Table)
# ==============================================================================

def render_anomalies(mode: str, classroom_code: str) -> None:
    page_header("AI Anomaly Detection", "Scikit-learn Isolation Forest analysis of energy consumption")
    anom_resp = api_get("/api/v1/anomalies", {"classroom_code": classroom_code, "mode": mode})

    ready = anom_resp["model_ready"]
    samples = anom_resp["valid_samples"]
    min_req = anom_resp["min_samples_required"]
    anomalies = anom_resp.get("anomalies", [])

    c1, c2, c3 = st.columns(3)
    with c1:
        kpi_card("Model Status", "Active" if ready else "Collecting Data", f"{samples} / {min_req} valid samples", status_pill("Ready" if ready else "Warmup", "green" if ready else "amber"))
    with c2:
        kpi_card("Algorithm", "Isolation Forest", "Scikit-learn outlier detection", status_pill("ML", "blue"))
    with c3:
        kpi_card("Anomalies Detected", str(len(anomalies)), "Unusual power intervals", status_pill("Alert" if anomalies else "Normal", "red" if anomalies else "green"))

    if not ready:
        st.progress(min(1.0, samples / max(min_req, 1)))
        st.warning(f"Insufficient training data ({samples}/{min_req} samples). No random or fake AI alerts are generated.")

    if st.button("Re-run Isolation Forest Analysis", type="primary"):
        res = api_post("/api/v1/anomalies/retrain", params={"classroom_code": classroom_code, "mode": mode})
        st.success(f"Evaluation completed: status={res['status']}, anomalies_found={res['anomalies_found']}")
        st.rerun()

    if anomalies:
        st.markdown("#### Detected Anomalies & Explanations")
        st.dataframe(pd.DataFrame(anomalies), width="stretch", hide_index=True)
    elif ready:
        st.info("No unusual energy consumption patterns detected.")
