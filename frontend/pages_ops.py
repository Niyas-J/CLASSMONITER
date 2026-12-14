"""Streamlit dashboard views for Pages 7–11 (Apple iOS clean UI):
7. Smart Recommendations
8. Alerts & Notifications
9. Historical Reports
10. Hardware Status
11. System Settings
"""

from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import api_delete, api_get, api_post, api_put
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
                            <b style="margin-left:8px;font-size:1.0rem;color:#1D1D1F;">{r['title']}</b>
                        </div>
                        <span class="mono" style="font-size:0.76rem;color:#6E6E73;">{r['rule_code']}</span>
                    </div>
                    <p style="margin:10px 0 6px 0;color:#1D1D1F;">{r['description']}</p>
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
    page_header("Alerts & Notifications", "Real-time environmental, occupancy, energy, hardware, and AI alerts")
    col_f1, col_f2, col_f3 = st.columns([1.2, 1.2, 1.0])
    with col_f1:
        category = st.selectbox(
            "Filter Category",
            ["ALL", "ENVIRONMENTAL", "OCCUPANCY", "ENERGY", "HARDWARE", "AI_ANOMALY"],
        )
    with col_f2:
        include_resolved = st.checkbox("Show resolved alerts", value=True)
    with col_f3:
        if st.button("Mark All as Read", width="stretch"):
            api_post("/api/v1/alerts/mark-all-read", params={"mode": mode})
            st.rerun()

    resp = api_get(
        "/api/v1/alerts",
        {"mode": mode, "category": category, "include_resolved": include_resolved},
    )
    alerts = resp.get("alerts", [])
    st.caption(f"Unread active alerts: **{resp.get('unread_count', 0)}** · Total shown: **{len(alerts)}**")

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
                            <b style="margin-left:8px;color:#1D1D1F;">{a['title']}</b>
                        </div>
                        <span class="mono" style="font-size:0.76rem;color:#6E6E73;">{_fmt_ts(a['created_at'])}</span>
                    </div>
                    <p style="margin:8px 0 4px 0;color:#1D1D1F;">{a['description']}</p>
                    <div class="sc-card-sub"><b>Suggested Action:</b> {a['suggested_action']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with c_act:
            if not a["is_read"]:
                if st.button("Mark Read", key=f"read_{a['id']}", width="stretch"):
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
# 9. Historical Reports
# ==============================================================================

def render_reports(mode: str, classroom_code: str) -> None:
    page_header("Historical Reports", "Filter, inspect, and export historical environmental, occupancy, and energy logs")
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

    csv_bytes = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Export Filtered Telemetry CSV",
        data=csv_bytes,
        file_name=f"smart_classroom_{classroom_code}_{mode.lower()}_report.csv",
        mime="text/csv",
    )

    tab1, tab2, tab3, tab4 = st.tabs(
        ["Temperature & Humidity", "Light & Noise", "Energy & Anomalies", "Occupancy History"]
    )
    with tab1:
        fig_th = px.line(
            df, x="recorded_at", y=["temperature_c", "humidity_pct"],
            color_discrete_map={"temperature_c": "#007AFF", "humidity_pct": "#32ADE6"},
        )
        style_plotly(fig_th, height=340, y_title="Value")
        st.plotly_chart(fig_th, width="stretch")

    with tab2:
        y_light = "estimated_lux" if df["estimated_lux"].notna().any() else "ldr_raw"
        y_sound = "estimated_db" if df["estimated_db"].notna().any() else "sound_raw"
        fig_ln = px.line(
            df, x="recorded_at", y=[y_light, y_sound],
            color_discrete_sequence=["#FF9500", "#5856D6"],
        )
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
            style_plotly(fig_e, height=340, y_title="Power (W)")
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
# 10. Hardware Status & Setup Guide
# ==============================================================================

def render_hardware(mode: str) -> None:
    page_header("Hardware Status & Setup Guide", "ESP32 connection diagnostics, sensor health basis, GPIO pinout, and firmware")

    live_devs = api_get("/api/v1/devices", {"mode": "LIVE"}).get("devices", [])
    demo_devs = api_get("/api/v1/devices", {"mode": "DEMO"}).get("devices", []) if mode == "DEMO" else []
    health = api_get("/api/v1/health")

    st.info(
        "**Honest Diagnostics Policy:** Hardware-reported flags (e.g., DHT22 NaN timeout, ESP32 Wi-Fi heartbeat) "
        "are explicitly separated from software-inferred checks (e.g., analog ADC rail at 0 or 4095). "
        "A numeric reading alone is never claimed as proof that a sensor is physically healthy."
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
        kpi_card("ESP32 Node (LIVE)", conn, f"Wi-Fi: {ssid} · RSSI: {rssi}", status_pill(conn, tone))
    with c3:
        last_tx = _fmt_ts(primary.get("last_telemetry_at")) if primary else "—"
        ip_addr = primary.get("ip_address") or "—" if primary else "—"
        kpi_card("Last Transmission", last_tx, f"Device IP: {ip_addr}", status_pill("Telemetry", "blue"))

    if primary:
        st.markdown("#### Individual Sensor Diagnostics (Physical LIVE Node)")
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
        st.caption(f"DEMO simulated device active: `{demo_devs[0]['device_id']}` (strictly separate from LIVE hardware above).")

    st.markdown("---")
    st.markdown("#### ESP32 GPIO Pin Configuration & Wiring Guide")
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

    st.markdown("#### Required Arduino Libraries & Firmware Files")
    st.markdown(
        "- `DHT sensor library` (Adafruit) + `Adafruit Unified Sensor`\n"
        "- `ArduinoJson` (v7.x by Benoit Blanchon)\n"
        "- `Adafruit INA219` (only if using `INA219_DC`)"
    )

    root = Path(__file__).resolve().parent.parent
    ino_path = root / "firmware" / "esp32_smart_classroom" / "esp32_smart_classroom.ino"
    cfg_path = root / "firmware" / "esp32_smart_classroom" / "config.h"
    guide_path = root / "docs" / "HARDWARE_WIRING_GUIDE.md"

    col_dl1, col_dl2 = st.columns(2)
    with col_dl1:
        if ino_path.exists():
            st.download_button(
                "Download esp32_smart_classroom.ino",
                data=ino_path.read_text(encoding="utf-8"),
                file_name="esp32_smart_classroom.ino",
                mime="text/plain",
            )
    with col_dl2:
        if cfg_path.exists():
            st.download_button(
                "Download config.h",
                data=cfg_path.read_text(encoding="utf-8"),
                file_name="config.h",
                mime="text/plain",
            )

    if guide_path.exists():
        with st.expander("View Full Hardware Wiring & Calibration Guide"):
            st.markdown(guide_path.read_text(encoding="utf-8"))


# ==============================================================================
# 11. System Settings
# ==============================================================================

def render_settings(mode: str, classroom_code: str) -> None:
    page_header("System Settings", "Operating mode switch, demonstration scenarios, and classroom comfort/electrical parameters")
    settings_resp = api_get("/api/v1/settings", {"classroom_code": classroom_code})
    c_cfg = settings_resp["classroom"]

    st.markdown("#### Operating Mode (Strict Isolation)")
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
            if st.button("Simulate Empty + Power Waste", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "empty_waste", "ticks": 1})
                st.rerun()
        with d4:
            if st.button("Simulate AI Power Spike", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "energy_spike_anomaly", "ticks": 1})
                st.rerun()

        d5, d6, d7 = st.columns(3)
        with d5:
            if st.button("Simulate Hot / Humid / Loud", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "hot_humid_noisy", "ticks": 1})
                st.rerun()
        with d6:
            if st.button("Simulate Sensor Disconnect", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "sensor_disconnect", "ticks": 1})
                st.rerun()
        with d7:
            if st.button("Reset All DEMO Data", width="stretch"):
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
