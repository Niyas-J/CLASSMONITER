"""Streamlit dashboard views for Pages 7–11 (SMART CLASSROOM INTELLIGENCE):
7. Smart Recommendations
8. Alerts & Notifications
9. Professional Reporting Center (PDF & CSV + Historical Trends)
10. Hardware Status & Device Management
11. System Settings & Personalization
"""

from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import BackendAPIError, api_delete, api_get, api_get_bytes, api_post, api_put
from frontend.styles import kpi_card, page_header, status_pill, style_plotly


def _fmt_ts(ts: str | None) -> str:
    if not ts:
        return "—"
    return ts.replace("T", " ")[:19] + " UTC"


# ==============================================================================
# 7. Smart Recommendations
# ==============================================================================

def render_recommendations(mode: str, classroom_code: str) -> None:
    page_header("Smart Recommendations", "Sensor-backed and AI-derived actions to improve comfort and reduce energy waste")
    show_dismissed = st.checkbox("Include dismissed recommendations", value=False)
    resp = api_get(
        "/api/v1/recommendations",
        {"classroom_code": classroom_code, "mode": mode, "include_dismissed": show_dismissed},
    )
    recs = resp.get("recommendations", [])

    if not recs:
        st.success("All monitored metrics are within optimal thresholds. No active recommendations.")
        return

    for r in recs:
        tone = "red" if r["priority"] == "HIGH" else ("amber" if r["priority"] == "MEDIUM" else "blue")
        col_main, col_btn = st.columns([5, 1])
        with col_main:
            st.markdown(
                f"""
                <div class="sc-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                        <div>
                            {status_pill(r['priority'], tone)}
                            {status_pill(r['category'], 'violet')}
                            <b style="margin-left:8px;font-size:1.0rem;">{r['title']}</b>
                        </div>
                        <span class="mono" style="font-size:0.76rem;opacity:0.75;">{r['rule_code']}</span>
                    </div>
                    <p style="margin:10px 0 6px 0;">{r['description']}</p>
                    <div class="sc-card-sub">
                        <b>Evidence:</b> <span class="mono">{r['evidence_summary']}</span><br/>
                        <b>Impact:</b> {r.get('estimated_impact') or '—'} · <b>Updated:</b> {_fmt_ts(r['updated_at'])}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with col_btn:
            if not r["is_dismissed"]:
                if st.button("Dismiss", key=f"dismiss_rec_{r['id']}", width="stretch"):
                    api_post(f"/api/v1/recommendations/{r['id']}/dismiss")
                    st.rerun()
            else:
                st.caption("Dismissed")


# ==============================================================================
# 8. Alerts & Notifications
# ==============================================================================

def render_alerts(mode: str) -> None:
    page_header("Alerts & Notification Center", "Real-time environmental, occupancy, energy, hardware, and AI anomaly alerts")
    col_f1, col_f2, col_f3, col_f4 = st.columns([1.1, 1.3, 1.0, 1.0])
    with col_f1:
        category = st.selectbox(
            "Filter Category",
            ["ALL", "ENVIRONMENTAL", "OCCUPANCY", "ENERGY", "HARDWARE", "AI_ANOMALY"],
        )
    with col_f2:
        search_txt = st.text_input("Search Alerts", placeholder="Keyword in title or description...")
    with col_f3:
        include_resolved = st.checkbox("Show resolved", value=True)
    with col_f4:
        if st.button("Mark All as Read", width="stretch"):
            api_post("/api/v1/alerts/mark-all-read", params={"mode": mode})
            st.rerun()

    resp = api_get(
        "/api/v1/alerts",
        {"mode": mode, "category": category, "include_resolved": include_resolved},
    )
    alerts = resp.get("alerts", [])
    if search_txt.strip():
        q = search_txt.strip().lower()
        alerts = [a for a in alerts if q in f"{a['title']} {a['description']} {a['category']}".lower()]

    st.caption(f"Unread active alerts: **{resp.get('unread_count', 0)}** · Showing: **{len(alerts)}**")

    if not alerts:
        st.info("No alerts matching the selected filter.")
        return

    for a in alerts:
        sev_tone = "red" if a["severity"] == "CRITICAL" else ("amber" if a["severity"] == "WARNING" else "blue")
        read_badge = status_pill("Read", "slate") if a["is_read"] else status_pill("Unread", "blue")
        res_badge = status_pill("Resolved", "green") if a["is_resolved"] else status_pill("Open", "red")

        c_info, c_act = st.columns([4.5, 1.3])
        with c_info:
            st.markdown(
                f"""
                <div class="sc-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                        <div>
                            {status_pill(a['severity'], sev_tone)}
                            {status_pill(a['category'], 'violet')}
                            {read_badge} {res_badge}
                            <b style="margin-left:8px;">{a['title']}</b>
                        </div>
                        <span class="mono" style="font-size:0.76rem;opacity:0.75;">{_fmt_ts(a['created_at'])}</span>
                    </div>
                    <p style="margin:8px 0 4px 0;">{a['description']}</p>
                    <div class="sc-card-sub"><b>Suggested Action:</b> {a['suggested_action']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with c_act:
            if not a["is_read"]:
                if st.button("Acknowledge", key=f"read_{a['id']}", width="stretch"):
                    api_post(f"/api/v1/alerts/{a['id']}/read", params={"is_read": True})
                    st.rerun()
            else:
                if st.button("Mark Unread", key=f"unread_{a['id']}", width="stretch"):
                    api_post(f"/api/v1/alerts/{a['id']}/read", params={"is_read": False})
                    st.rerun()
            if not a["is_resolved"]:
                if st.button("Resolve", key=f"res_{a['id']}", type="primary", width="stretch"):
                    api_post(f"/api/v1/alerts/{a['id']}/resolve")
                    st.rerun()


# ==============================================================================
# 9. Professional Reporting Center & Historical Analytics
# ==============================================================================

REPORT_TYPES = {
    "Daily Classroom Report": "daily_classroom",
    "Weekly Energy Report": "weekly_energy",
    "Monthly Environmental Report": "monthly_environmental",
    "AI Anomaly Report": "ai_anomaly",
    "Hardware Health Report": "hardware_health",
}


def render_reports(mode: str, classroom_code: str) -> None:
    page_header(
        "Professional Reporting Center",
        "Generate branded PDF & CSV reports and inspect hourly, daily, and weekly historical trends",
    )

    # Branded Export Section
    with st.container():
        st.markdown("#### Export Branded Management Report (PDF & CSV)")
        rc1, rc2, rc3 = st.columns([2.2, 1.0, 1.0])
        with rc1:
            rep_label = st.selectbox("Select Report Template", list(REPORT_TYPES.keys()))
            rep_key = REPORT_TYPES[rep_label]
        with rc2:
            with st.spinner("Preparing PDF..."):
                pdf_bytes = api_get_bytes(
                    "/api/v1/reports/download",
                    {"report_type": rep_key, "fmt": "pdf", "classroom_code": classroom_code, "mode": mode},
                )
            st.download_button(
                "Download PDF Report",
                data=pdf_bytes,
                file_name=f"smart_classroom_{classroom_code}_{rep_key}_{mode.lower()}.pdf",
                mime="application/pdf",
                type="primary",
                width="stretch",
            )
        with rc3:
            csv_bytes = api_get_bytes(
                "/api/v1/reports/download",
                {"report_type": rep_key, "fmt": "csv", "classroom_code": classroom_code, "mode": mode},
            )
            st.download_button(
                "Download CSV Data",
                data=csv_bytes,
                file_name=f"smart_classroom_{classroom_code}_{rep_key}_{mode.lower()}.csv",
                mime="text/csv",
                width="stretch",
            )

    st.markdown("---")
    st.markdown("#### Interactive Historical Analytics")
    range_choice = st.selectbox(
        "Time Window",
        ["Last Hour", "Today", "Last 7 Days", "Last 30 Days", "Custom Date Range"],
        index=2,
    )
    now = datetime.utcnow()
    if range_choice == "Last Hour":
        start_dt, end_dt = now - timedelta(hours=1), now
    elif range_choice == "Today":
        start_dt, end_dt = datetime(now.year, now.month, now.day), now
    elif range_choice == "Last 7 Days":
        start_dt, end_dt = now - timedelta(days=7), now
    elif range_choice == "Last 30 Days":
        start_dt, end_dt = now - timedelta(days=30), now
    else:
        col_d1, col_d2 = st.columns(2)
        with col_d1:
            d1 = st.date_input("Start Date (UTC)", value=(now - timedelta(days=7)).date())
        with col_d2:
            d2 = st.date_input("End Date (UTC)", value=now.date())
        start_dt = datetime.combine(d1, datetime.min.time())
        end_dt = datetime.combine(d2, datetime.max.time())

    readings_resp = api_get(
        "/api/v1/readings",
        {
            "classroom_code": classroom_code,
            "mode": mode,
            "start": start_dt.isoformat(),
            "end": end_dt.isoformat(),
            "limit": 2000,
        },
    )
    energy_resp = api_get(
        "/api/v1/energy",
        {
            "classroom_code": classroom_code,
            "mode": mode,
            "start": start_dt.isoformat(),
            "end": end_dt.isoformat(),
            "limit": 2000,
        },
    )
    occ_resp = api_get("/api/v1/occupancy", {"classroom_code": classroom_code, "mode": mode, "limit": 300})

    readings = readings_resp.get("readings", [])
    if not readings:
        st.info("No historical records found in the selected time range.")
        return

    df = pd.DataFrame(readings)
    df["recorded_at"] = pd.to_datetime(df["recorded_at"])

    tab1, tab2, tab3, tab4 = st.tabs(
        ["Hourly & Daily Comparisons", "Light & Noise", "Energy & Anomalies", "Occupancy History"]
    )
    with tab1:
        fig_th = px.line(
            df, x="recorded_at", y=["temperature_c", "humidity_pct"],
            color_discrete_map={"temperature_c": "#007AFF", "humidity_pct": "#32ADE6"},
        )
        style_plotly(fig_th, height=310, y_title="Value")
        st.plotly_chart(fig_th, width="stretch")

        df["hour"] = df["recorded_at"].dt.hour
        hourly = df.groupby("hour")[["temperature_c", "power_w"]].mean().reset_index()
        fig_hr = px.bar(hourly, x="hour", y="power_w", color_discrete_sequence=["#5856D6"], title="Average Hourly Power Profile (W)")
        style_plotly(fig_hr, height=250, y_title="Avg Power (W)")
        st.plotly_chart(fig_hr, width="stretch")

    with tab2:
        y_light = "estimated_lux" if df["estimated_lux"].notna().any() else "ldr_raw"
        y_sound = "estimated_db" if df["estimated_db"].notna().any() else "sound_raw"
        fig_ln = px.line(df, x="recorded_at", y=[y_light, y_sound], color_discrete_sequence=["#FF9500", "#5856D6"])
        style_plotly(fig_ln, height=340, y_title="Level")
        st.plotly_chart(fig_ln, width="stretch")

    with tab3:
        e_series = energy_resp.get("series", [])
        if e_series:
            edf = pd.DataFrame(e_series)
            edf["recorded_at"] = pd.to_datetime(edf["recorded_at"])
            fig_e = px.scatter(
                edf, x="recorded_at", y="power_w", color="ai_status",
                color_discrete_map={
                    "NORMAL": "#007AFF",
                    "ANOMALY": "#FF3B30",
                    "INSUFFICIENT_DATA": "#8E8E93",
                    "SKIPPED_INVALID": "#FF9500",
                },
            )
            style_plotly(fig_e, height=320, y_title="Power (W)")
            st.plotly_chart(fig_e, width="stretch")
            anom_only = edf[edf["is_anomaly"] == True]
            if not anom_only.empty:
                st.markdown("#### Historical AI Anomalies in Range")
                st.dataframe(
                    anom_only[["recorded_at", "power_w", "current_a", "anomaly_score", "anomaly_reason"]],
                    width="stretch",
                    hide_index=True,
                )

    with tab4:
        occ_hist = occ_resp.get("history", [])
        if occ_hist:
            st.dataframe(pd.DataFrame(occ_hist), width="stretch", hide_index=True)


# ==============================================================================
# 10. Hardware Status & Device Management
# ==============================================================================

def render_hardware(mode: str) -> None:
    page_header("Hardware Status & Device Management", "ESP32 node diagnostics, 1-to-1 classroom assignment, wiring, and firmware")

    live_devs = api_get("/api/v1/devices", {"mode": "LIVE"}).get("devices", [])
    demo_devs = api_get("/api/v1/devices", {"mode": "DEMO"}).get("devices", []) if mode == "DEMO" else []
    fleet = api_get("/api/v1/classrooms", {"mode": mode})
    health = api_get("/api/v1/health")

    st.info(
        "**Security & Honest Diagnostics Policy:** Wi-Fi passwords and device API keys are never exposed in this dashboard. "
        "Hardware-reported flags (DHT22 NaN timeout, ESP32 heartbeat) are kept separate from software-inferred rail checks."
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        api_ok = health.get("status") == "ok"
        kpi_card("Backend REST API", "Online" if api_ok else "Degraded", f"DB: {health.get('database', '—')}", status_pill("HTTP Ready" if api_ok else "Check DB", "green" if api_ok else "red"))

    primary = live_devs[0] if live_devs else None
    with c2:
        conn = primary["connection_status"] if primary else "NEVER_CONNECTED"
        tone = "green" if conn == "ONLINE" else ("red" if conn == "OFFLINE" else "slate")
        ssid = primary.get("wifi_ssid") or "—" if primary else "—"
        rssi = f"{primary['wifi_rssi']} dBm" if primary and primary.get("wifi_rssi") is not None else "—"
        kpi_card("Primary ESP32 (LIVE)", conn, f"Wi-Fi SSID: {ssid} · RSSI: {rssi}", status_pill(conn, tone))
    with c3:
        last_tx = _fmt_ts(primary.get("last_telemetry_at")) if primary else "—"
        ip_addr = primary.get("ip_address") or "—" if primary else "—"
        kpi_card("Last Transmission", last_tx, f"Node IP: {ip_addr}", status_pill("Telemetry", "blue"))

    if live_devs:
        st.markdown("#### Registered Physical ESP32 Fleet")
        dev_table = [
            {
                "Device ID": d["device_id"],
                "Classroom ID": d["classroom_id"],
                "Status": d["connection_status"],
                "Firmware": d["firmware_version"],
                "Current Sensor": d["current_sensor_model"],
                "LDR Mode": d["ldr_mode"],
                "Sound Mode": d["sound_mode"],
                "RSSI (dBm)": d["wifi_rssi"],
                "Uptime (s)": d["uptime_sec"],
                "Last Seen": _fmt_ts(d["last_seen_at"]),
            }
            for d in live_devs
        ]
        st.dataframe(pd.DataFrame(dev_table), width="stretch", hide_index=True)

    if primary:
        st.markdown("#### Individual Sensor Diagnostics (Primary LIVE Node)")
        diag_rows = [
            {
                "Sensor": "DHT22 (Temp & Humidity)",
                "Reported / Inferred Status": primary["dht_status"],
                "Detection Basis": "Hardware-Reported (DHT library NaN/timeout flag + datasheet bounds)",
                "Default GPIO": "GPIO 4 (Digital)",
            },
            {
                "Sensor": "LDR (Light Intensity)",
                "Reported / Inferred Status": primary["ldr_status"],
                "Detection Basis": f"Software-Inferred (ADC rail check; mode={primary['ldr_mode']})",
                "Default GPIO": "GPIO 34 (ADC1) / GPIO 25 (DO)",
            },
            {
                "Sensor": "PIR Motion (HC-SR501)",
                "Reported / Inferred Status": primary["pir_status"],
                "Detection Basis": "Signal-Based (1-wire digital pulse; idle LOW cannot prove physical wiring)",
                "Default GPIO": "GPIO 27 (Digital)",
            },
            {
                "Sensor": "Sound Sensor",
                "Reported / Inferred Status": primary["sound_status"],
                "Detection Basis": f"Software-Inferred (ADC envelope/rail check; mode={primary['sound_mode']})",
                "Default GPIO": "GPIO 35 (ADC1) / GPIO 26 (DO)",
            },
            {
                "Sensor": f"Current Sensor ({primary['current_sensor_model']})",
                "Reported / Inferred Status": primary["current_sensor_status"],
                "Detection Basis": f"Firmware Status + Zero Offset ({primary['current_zero_offset_mv']} mV)",
                "Default GPIO": "GPIO 32 (ADC1) / I2C 21,22",
            },
        ]
        st.dataframe(pd.DataFrame(diag_rows), width="stretch", hide_index=True)

    if mode == "DEMO" and demo_devs:
        st.caption(f"DEMO simulated nodes active: {', '.join(d['device_id'] for d in demo_devs)}")

    # Device Registration & Classroom Assignment
    st.markdown("---")
    st.markdown("#### Register or Reassign ESP32 Device (1 Device → 1 Classroom)")
    classroom_codes = [c["classroom_code"] for c in fleet] or ["CR-101"]
    with st.form("register_device_form"):
        d1, d2, d3 = st.columns(3)
        with d1:
            reg_dev_id = st.text_input("ESP32 Device ID*", value="ESP32-CR101-01")
            reg_room = st.selectbox("Assign to Classroom*", classroom_codes)
        with d2:
            reg_board = st.text_input("Board Type", value="ESP32-DevKit-V1")
            reg_fw = st.text_input("Firmware Version", value="1.0.0")
        with d3:
            reg_curr = st.selectbox("Current Sensor Model", ["ACS712_5A", "ACS712_20A", "ACS712_30A", "SCT013_30A", "INA219_DC", "UNCONFIGURED"])
            reg_ldr = st.selectbox("LDR Mode", ["ANALOG", "DIGITAL"])
            reg_snd = st.selectbox("Sound Mode", ["ANALOG", "DIGITAL"])

        if st.form_submit_button("Register / Assign Device", type="primary"):
            try:
                res = api_post(
                    "/api/v1/devices/register",
                    {
                        "device_id": reg_dev_id.strip(),
                        "classroom_code": reg_room,
                        "board_type": reg_board.strip(),
                        "firmware_version": reg_fw.strip(),
                        "current_sensor_model": reg_curr,
                        "ldr_mode": reg_ldr,
                        "sound_mode": reg_snd,
                    },
                )
                st.success(f"Registered `{res['device_id']}` → Classroom `{res['classroom_code']}`.")
                st.rerun()
            except BackendAPIError as exc:
                st.error(f"Device registration failed: {exc}")

    st.markdown("#### ESP32 GPIO Pin Configuration & Firmware Download")
    pin_table = pd.DataFrame(
        [
            {"Component": "ESP32 DevKit V1", "Pin / Interface": "USB / VIN 5V + 3.3V", "Notes": "Use 2.4 GHz Wi-Fi; ADC1 pins only for analog sensors"},
            {"Component": "DHT22", "Pin / Interface": "GPIO 4 (Digital)", "Notes": "3.3V power + 4.7k–10k pull-up resistor on DATA"},
            {"Component": "PIR Motion Sensor", "Pin / Interface": "GPIO 27 (Digital IN)", "Notes": "5V VCC (HC-SR501 outputs 3.3V logic on OUT)"},
            {"Component": "LDR Light Sensor", "Pin / Interface": "GPIO 34 (ADC1_CH6) or GPIO 25 (DO)", "Notes": "Configurable ANALOG/DIGITAL in config.h"},
            {"Component": "Sound Sensor", "Pin / Interface": "GPIO 35 (ADC1_CH7) or GPIO 26 (DO)", "Notes": "Configurable ANALOG/DIGITAL in config.h"},
            {"Component": "Current Sensor", "Pin / Interface": "GPIO 32 (ADC1_CH4) or I2C (21/22)", "Notes": "Use 10k/20k divider for 5V ACS712; NEVER wire ESP32 directly to AC mains"},
        ]
    )
    st.dataframe(pin_table, width="stretch", hide_index=True)

    root = Path(__file__).resolve().parent.parent
    ino_path = root / "firmware" / "esp32_smart_classroom" / "esp32_smart_classroom.ino"
    cfg_path = root / "firmware" / "esp32_smart_classroom" / "config.h"
    guide_path = root / "docs" / "HARDWARE_WIRING_GUIDE.md"

    col_dl1, col_dl2 = st.columns(2)
    with col_dl1:
        if ino_path.exists():
            st.download_button("Download esp32_smart_classroom.ino", data=ino_path.read_text(encoding="utf-8"), file_name="esp32_smart_classroom.ino", mime="text/plain")
    with col_dl2:
        if cfg_path.exists():
            st.download_button("Download config.h", data=cfg_path.read_text(encoding="utf-8"), file_name="config.h", mime="text/plain")
    if guide_path.exists():
        with st.expander("View Full Hardware Wiring & Calibration Guide"):
            st.markdown(guide_path.read_text(encoding="utf-8"))


# ==============================================================================
# 11. System Settings & Personalization
# ==============================================================================

def render_settings(mode: str, classroom_code: str) -> None:
    page_header("System Settings & Personalization", "Operating mode, tariff, ML sensitivity, theme, and classroom thresholds")
    settings_resp = api_get("/api/v1/settings", {"classroom_code": classroom_code})
    c_cfg = settings_resp["classroom"]
    sys_cfg = settings_resp["system_settings"]

    # Operating Mode
    st.markdown("#### Operating Mode (Strict LIVE vs DEMO Isolation)")
    col_m1, col_m2 = st.columns([2, 1])
    with col_m1:
        new_mode = st.radio(
            "Select Active Dashboard Mode",
            ["LIVE", "DEMO"],
            index=0 if mode == "LIVE" else 1,
            horizontal=True,
            help="LIVE displays only real ESP32 hardware telemetry. DEMO runs isolated simulation scenarios.",
        )
    with col_m2:
        if st.button("Apply Mode", type="primary", width="stretch"):
            api_post("/api/v1/settings/mode", {"mode": new_mode})
            st.success(f"Switched active mode to {new_mode}")
            st.rerun()

    # Global Personalization: Tariff, ML sensitivity, Interval, Theme
    st.markdown("---")
    st.markdown("#### Platform Preferences (Tariff, AI Sensitivity, Interval & Theme)")
    with st.form("system_prefs_form"):
        p1, p2, p3, p4, p5 = st.columns(5)
        with p1:
            tariff = st.number_input("Electricity Tariff (/kWh)", 0.0, 1000.0, float(sys_cfg.get("electricity_tariff_per_kwh", "8.0")), step=0.5, help="Set to 0 to disable financial estimates")
        with p2:
            currency = st.text_input("Currency Symbol", value=sys_cfg.get("currency_symbol", "₹"), max_chars=4)
        with p3:
            contam = st.slider("AI Anomaly Sensitivity", 0.01, 0.20, float(sys_cfg.get("ai_contamination", "0.05")), step=0.01, help="Isolation Forest contamination parameter")
        with p4:
            interval_s = st.number_input("Collection Interval (s)", 1, 3600, int(sys_cfg.get("telemetry_interval_sec", "5")), step=1)
        with p5:
            cur_theme = sys_cfg.get("ui_theme", "Apple Light")
            theme_choice = st.selectbox("UI Theme", ["Apple Light", "Midnight Slate"], index=0 if cur_theme == "Apple Light" else 1)

        if st.form_submit_button("Save Platform Preferences", type="primary"):
            api_post(
                "/api/v1/settings/system",
                {
                    "electricity_tariff_per_kwh": float(tariff),
                    "currency_symbol": currency.strip() or "₹",
                    "ai_contamination": float(contam),
                    "telemetry_interval_sec": int(interval_s),
                    "ui_theme": theme_choice,
                },
            )
            st.success("Platform preferences saved.")
            st.rerun()

    if mode == "DEMO":
        st.markdown("---")
        st.markdown("#### DEMO / Simulation Scenario Controls")
        st.caption("All generated events are tagged `mode='DEMO'` and never touch LIVE hardware tables.")
        d1, d2, d3, d4 = st.columns(4)
        with d1:
            if st.button("Seed 48-Point Baseline", width="stretch"):
                res = api_post("/api/v1/demo/seed", params={"classroom_code": classroom_code, "count": 48})
                st.success(f"Created {res['created_records']} baseline points.")
                st.rerun()
        with d2:
            if st.button("Simulate Normal Class", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "normal_occupied", "ticks": 1})
                st.rerun()
        with d3:
            if st.button("Simulate Empty + Waste", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "empty_waste", "ticks": 1})
                st.rerun()
        with d4:
            if st.button("Simulate AI Power Spike", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "energy_spike_anomaly", "ticks": 1})
                st.rerun()

        d5, d6, d7 = st.columns([1, 1, 1.4])
        with d5:
            if st.button("Simulate Hot / Humid / Loud", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "hot_humid_noisy", "ticks": 1})
                st.rerun()
        with d6:
            if st.button("Simulate Sensor Disconnect", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "sensor_disconnect", "ticks": 1})
                st.rerun()
        with d7:
            confirm_reset = st.checkbox("Confirm clearing all DEMO records")
            if st.button("Reset All DEMO Data", disabled=not confirm_reset, width="stretch"):
                api_delete("/api/v1/demo/reset")
                st.warning("All DEMO records cleared.")
                st.rerun()

    st.markdown("---")
    st.markdown(f"#### Classroom Thresholds & Electrical Configuration ({classroom_code})")
    with st.form("classroom_settings_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            nominal_voltage = st.number_input("Nominal Supply Voltage (V)", 0.0, 500.0, float(c_cfg["nominal_voltage_v"]), step=0.5)
            supply_type = st.selectbox("Supply Type", ["DC", "AC"], index=0 if c_cfg["supply_type"] == "DC" else 1)
            power_factor = st.number_input("Power Factor (AC only)", 0.1, 1.0, float(c_cfg["power_factor"]), step=0.05)
            standby_w = st.number_input("Standby Waste Threshold (W)", 0.0, 500.0, float(c_cfg["standby_power_threshold_w"]), step=0.5)
        with col2:
            t_min = st.number_input("Min Comfort Temp (°C)", 5.0, 40.0, float(c_cfg["comfort_temp_min"]), step=0.5)
            t_max = st.number_input("Max Comfort Temp (°C)", 10.0, 45.0, float(c_cfg["comfort_temp_max"]), step=0.5)
            h_min = st.number_input("Min Comfort Humidity (%)", 10.0, 90.0, float(c_cfg["comfort_humidity_min"]), step=1.0)
            h_max = st.number_input("Max Comfort Humidity (%)", 20.0, 99.0, float(c_cfg["comfort_humidity_max"]), step=1.0)
        with col3:
            lux_min = st.number_input("Min Comfort Light (lux)", 50.0, 2000.0, float(c_cfg["comfort_lux_min"]), step=25.0)
            ldr_min = st.number_input("Min LDR Raw ADC", 0, 4095, int(c_cfg["ldr_raw_min"]), step=50)
            noise_db = st.number_input("Noise Alert Threshold (dB)", 30.0, 120.0, float(c_cfg["noise_db_threshold"]), step=1.0)
            occ_timeout = st.number_input("PIR Inactivity Timeout (sec)", 15, 3600, int(c_cfg["occupancy_timeout_sec"]), step=15)

        if st.form_submit_button("Save Classroom Configuration", type="primary"):
            if t_min >= t_max:
                st.error("Min Comfort Temp must be less than Max Comfort Temp.")
            elif h_min >= h_max:
                st.error("Min Comfort Humidity must be less than Max Comfort Humidity.")
            else:
                api_put(
                    f"/api/v1/settings/classroom/{classroom_code}",
                    {
                        "nominal_voltage_v": nominal_voltage,
                        "supply_type": supply_type,
                        "power_factor": power_factor,
                        "standby_power_threshold_w": standby_w,
                        "comfort_temp_min": t_min,
                        "comfort_temp_max": t_max,
                        "comfort_humidity_min": h_min,
                        "comfort_humidity_max": h_max,
                        "comfort_lux_min": lux_min,
                        "ldr_raw_min": int(ldr_min),
                        "noise_db_threshold": noise_db,
                        "occupancy_timeout_sec": int(occ_timeout),
                    },
                )
                st.success("Classroom configuration saved.")
                st.rerun()

    st.markdown("#### Supported Current Sensor Calibration Reference")
    specs_df = pd.DataFrame(list(settings_resp["current_sensor_models"].values()))
    st.dataframe(specs_df, width="stretch", hide_index=True)
