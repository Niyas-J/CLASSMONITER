"""Dashboard Views 1–6 (Simple, Clean Mini-Project Interface):
1. Dashboard (Main Overview)
2. Live Monitoring
3. Occupancy
4. Energy Monitoring
5. Comfort Analysis
6. AI Anomaly Detection
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from frontend.api_client import api_get, api_post
from frontend.styles import kpi_card, page_header, status_pill, style_plotly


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
# 1. Main Dashboard (Overview of All Project Objectives)
# ==============================================================================

def render_dashboard(mode: str, classroom_code: str) -> None:
    page_header(
        "Smart Classroom Dashboard",
        f"Real-time comfort, occupancy, energy monitoring, and AI anomaly overview for {classroom_code}",
    )

    readings_resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 80})
    settings_resp = api_get("/api/v1/settings", {"classroom_code": classroom_code})
    occ_resp = api_get("/api/v1/occupancy", {"classroom_code": classroom_code, "mode": mode, "limit": 20})
    energy_resp = api_get("/api/v1/energy", {"classroom_code": classroom_code, "mode": mode, "limit": 80})
    comfort_resp = api_get("/api/v1/comfort", {"classroom_code": classroom_code, "mode": mode})
    anom_resp = api_get("/api/v1/anomalies", {"classroom_code": classroom_code, "mode": mode})
    recs_resp = api_get("/api/v1/recommendations", {"classroom_code": classroom_code, "mode": mode})

    cfg = settings_resp["classroom"]
    readings = readings_resp.get("readings", [])

    if not readings:
        st.info(
            "No sensor readings available yet in this mode. "
            "Connect your ESP32 to `/api/v1/telemetry` (see **Hardware Connection**) or switch to **DEMO** mode in **System Settings**."
        )
        return

    df = pd.DataFrame(readings)
    df["recorded_at"] = pd.to_datetime(df["recorded_at"])
    curr = df.iloc[-1]
    ts_str = _fmt_ts(str(curr["recorded_at"]))

    # A. Environmental Monitoring
    st.markdown("#### A. Environmental Monitoring")
    c1, c2, c3, c4 = st.columns(4)

    with c1:
        if curr["dht_valid"] and pd.notna(curr["temperature_c"]):
            t_val = float(curr["temperature_c"])
            lbl, tone = _env_status(t_val, cfg["comfort_temp_min"], cfg["comfort_temp_max"])
            kpi_card("Temperature (°C)", f"{t_val:.1f} °C", f"Target: {cfg['comfort_temp_min']}–{cfg['comfort_temp_max']} °C · {ts_str}", status_pill(lbl, tone))
        else:
            kpi_card("Temperature (°C)", "NOT CONNECTED", f"DHT22 fault/NaN · {ts_str}", status_pill("Critical", "red"))

    with c2:
        if curr["dht_valid"] and pd.notna(curr["humidity_pct"]):
            h_val = float(curr["humidity_pct"])
            lbl, tone = _env_status(h_val, cfg["comfort_humidity_min"], cfg["comfort_humidity_max"], crit_margin=10.0)
            kpi_card("Humidity (%)", f"{h_val:.1f} %", f"Target: {cfg['comfort_humidity_min']}–{cfg['comfort_humidity_max']} % · {ts_str}", status_pill(lbl, tone))
        else:
            kpi_card("Humidity (%)", "NOT CONNECTED", f"DHT22 fault/NaN · {ts_str}", status_pill("Critical", "red"))

    with c3:
        if curr["ldr_valid"] and (pd.notna(curr["estimated_lux"]) or pd.notna(curr["ldr_raw"])):
            l_str = f"{curr['estimated_lux']:.0f} lux" if pd.notna(curr["estimated_lux"]) else f"ADC {int(curr['ldr_raw'])}"
            low_l = (pd.notna(curr["estimated_lux"]) and float(curr["estimated_lux"]) < cfg["comfort_lux_min"]) or (
                pd.notna(curr["ldr_raw"]) and int(curr["ldr_raw"]) < cfg["ldr_raw_min"]
            )
            kpi_card("Light Intensity", l_str, f"LDR {curr['ldr_mode']} · {ts_str}", status_pill("Warning" if low_l else "Normal", "amber" if low_l else "green"))
        else:
            kpi_card("Light Intensity", "NOT CONNECTED", f"No LDR signal · {ts_str}", status_pill("Critical", "red"))

    with c4:
        if curr["sound_valid"] and (pd.notna(curr["estimated_db"]) or pd.notna(curr["sound_raw"])):
            s_str = f"{curr['estimated_db']:.1f} dB" if pd.notna(curr["estimated_db"]) else f"ADC {int(curr['sound_raw'])}"
            loud = (pd.notna(curr["estimated_db"]) and float(curr["estimated_db"]) > cfg["noise_db_threshold"]) or (
                pd.notna(curr["sound_raw"]) and int(curr["sound_raw"]) > cfg["noise_raw_threshold"]
            )
            kpi_card("Noise Level", s_str, f"Sound {curr['sound_mode']} · {ts_str}", status_pill("Warning" if loud else "Normal", "amber" if loud else "green"))
        else:
            kpi_card("Noise Level", "NOT CONNECTED", f"No sound signal · {ts_str}", status_pill("Critical", "red"))

    # B, C, D, E Summary Row
    st.markdown("#### B–E. Occupancy, Energy, Comfort & AI Anomaly Summary")
    s1, s2, s3, s4 = st.columns(4)

    with s1:
        occ_st = occ_resp["current_status"]
        pres_lbl = occ_resp.get("presence_label", occ_st)
        occ_tone = "green" if occ_st == "ACTIVE" else ("amber" if occ_st == "INACTIVE" else "slate")
        kpi_card(
            "Student Presence",
            "PRESENT" if occ_st == "ACTIVE" else ("FREE (EMPTY)" if occ_st == "INACTIVE" else "UNKNOWN"),
            f"Today Active: {occ_resp.get('today_active_minutes', 0):.0f}m · Free: {occ_resp.get('today_free_minutes', 0):.0f}m",
            status_pill(pres_lbl, occ_tone),
        )

    with s2:
        e_lat = energy_resp["latest"]
        if curr["current_valid"] and e_lat["power_w"] is not None:
            kpi_card(
                "Energy Monitoring",
                f"{e_lat['power_w']:.2f} W",
                f"{e_lat['current_a']:.3f} A @ {energy_resp['nominal_voltage_v']:.1f}V · {e_lat['cumulative_kwh']:.4f} kWh",
                status_pill("Measured", "blue"),
            )
        else:
            kpi_card(
                "Energy Monitoring",
                "NOT CONFIGURED",
                "Current sensor not connected or uncalibrated",
                status_pill("Not Connected", "slate"),
            )

    with s3:
        c_score = comfort_resp["overall_score"]
        c_stat = comfort_resp["status"]
        c_tone = "green" if c_stat == "OPTIMAL" else ("blue" if c_stat == "ACCEPTABLE" else ("amber" if c_stat == "SUBOPTIMAL" else "red"))
        kpi_card(
            "Comfort Score (Indicative)",
            f"{c_score:.1f} / 100" if c_score is not None else "—",
            "Project comfort metric (Temp, Humidity, Light)",
            status_pill(c_stat, c_tone),
        )

    with s4:
        anoms = anom_resp.get("anomalies", [])
        if not anom_resp["model_ready"]:
            kpi_card(
                "AI Anomaly Detection",
                f"{anom_resp['valid_samples']} / {anom_resp['min_samples_required']}",
                "Collecting baseline for Isolation Forest",
                status_pill("Warmup", "amber"),
            )
        else:
            kpi_card(
                "AI Anomaly Detection",
                f"{len(anoms)} Flagged",
                f"Isolation Forest active ({anom_resp['valid_samples']} samples)",
                status_pill("Anomaly" if anoms else "Normal", "red" if anoms else "green"),
            )

    # Compact Environmental & Energy Charts
    col_ch1, col_ch2 = st.columns(2)
    with col_ch1:
        st.markdown("#### Environmental Trend (Temp & Humidity)")
        fig_env = go.Figure()
        if df["temperature_c"].notna().any():
            fig_env.add_trace(go.Scatter(x=df["recorded_at"], y=df["temperature_c"], name="Temp (°C)", line=dict(color="#2563EB", width=2)))
        if df["humidity_pct"].notna().any():
            fig_env.add_trace(go.Scatter(x=df["recorded_at"], y=df["humidity_pct"], name="Humidity (%)", line=dict(color="#16A34A", width=2, dash="dot")))
        style_plotly(fig_env, height=250, y_title="Value")
        st.plotly_chart(fig_env, width="stretch")

    with col_ch2:
        st.markdown("#### Energy Consumption Trend (W)")
        e_series = energy_resp.get("series", [])
        if e_series:
            edf = pd.DataFrame(e_series)
            edf["recorded_at"] = pd.to_datetime(edf["recorded_at"])
            fig_en = go.Figure()
            fig_en.add_trace(go.Scatter(x=edf["recorded_at"], y=edf["power_w"], name="Power (W)", line=dict(color="#2563EB", width=2), fill="tozeroy", fillcolor="rgba(37,99,235,0.08)"))
            anom_pts = edf[edf["is_anomaly"] == True]
            if not anom_pts.empty:
                fig_en.add_trace(go.Scatter(x=anom_pts["recorded_at"], y=anom_pts["power_w"], mode="markers", name="AI Anomaly", marker=dict(color="#DC2626", size=9, symbol="x")))
            style_plotly(fig_en, height=250, y_title="Power (W)")
            st.plotly_chart(fig_en, width="stretch")

    # F. Smart Recommendations
    st.markdown("#### F. Smart Recommendations")
    recs = recs_resp.get("recommendations", [])
    if not recs:
        st.success("All classroom parameters are within normal thresholds. No optimization actions required.")
    else:
        for r in recs:
            tone = "red" if r["priority"] == "HIGH" else "amber"
            st.markdown(
                f"""
                <div class="sc-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                        <b>{r['title']}</b>
                        {status_pill(r['priority'], tone)}
                    </div>
                    <div class="sc-card-sub">
                        {r['description']}<br/>
                        <b>Triggering Condition:</b> <span class="mono">{r['evidence_summary']}</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


# ==============================================================================
# 2. Live Monitoring
# ==============================================================================

def render_live_monitoring(mode: str, classroom_code: str) -> None:
    page_header("Live Environmental Monitoring", "Temperature, humidity, light intensity, and noise readings with historical trends")
    resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 120})
    settings_resp = api_get("/api/v1/settings", {"classroom_code": classroom_code})
    cfg = settings_resp["classroom"]
    readings = resp.get("readings", [])

    if not readings:
        st.info("No sensor readings received yet in this mode.")
        return

    df = pd.DataFrame(readings)
    df["recorded_at"] = pd.to_datetime(df["recorded_at"])
    curr = df.iloc[-1]
    ts_str = _fmt_ts(str(curr["recorded_at"]))

    c1, c2 = st.columns(2)
    with c1:
        if curr["dht_valid"] and pd.notna(curr["temperature_c"]):
            t_val = float(curr["temperature_c"])
            lbl, tone = _env_status(t_val, cfg["comfort_temp_min"], cfg["comfort_temp_max"])
            kpi_card("Temperature", f"{t_val:.1f} °C", f"Target: {cfg['comfort_temp_min']}–{cfg['comfort_temp_max']} °C · {ts_str}", status_pill(lbl, tone))
        else:
            kpi_card("Temperature", "NOT CONNECTED", f"DHT22 unavailable · {ts_str}", status_pill("Critical", "red"))
        fig_t = px.line(df, x="recorded_at", y="temperature_c", color_discrete_sequence=["#2563EB"])
        style_plotly(fig_t, height=220, y_title="°C")
        st.plotly_chart(fig_t, width="stretch")

    with c2:
        if curr["dht_valid"] and pd.notna(curr["humidity_pct"]):
            h_val = float(curr["humidity_pct"])
            lbl, tone = _env_status(h_val, cfg["comfort_humidity_min"], cfg["comfort_humidity_max"], crit_margin=10.0)
            kpi_card("Humidity", f"{h_val:.1f} %", f"Target: {cfg['comfort_humidity_min']}–{cfg['comfort_humidity_max']} % · {ts_str}", status_pill(lbl, tone))
        else:
            kpi_card("Humidity", "NOT CONNECTED", f"DHT22 unavailable · {ts_str}", status_pill("Critical", "red"))
        fig_h = px.line(df, x="recorded_at", y="humidity_pct", color_discrete_sequence=["#16A34A"])
        style_plotly(fig_h, height=220, y_title="% RH")
        st.plotly_chart(fig_h, width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        if curr["ldr_valid"] and (pd.notna(curr["estimated_lux"]) or pd.notna(curr["ldr_raw"])):
            l_val = f"{curr['estimated_lux']:.0f} lux" if pd.notna(curr["estimated_lux"]) else f"ADC {int(curr['ldr_raw'])}"
            low_l = (pd.notna(curr["estimated_lux"]) and float(curr["estimated_lux"]) < cfg["comfort_lux_min"]) or (
                pd.notna(curr["ldr_raw"]) and int(curr["ldr_raw"]) < cfg["ldr_raw_min"]
            )
            kpi_card("Light Intensity (LDR)", l_val, f"Raw ADC: {curr['ldr_raw']} ({curr['ldr_mode']}) · {ts_str}", status_pill("Warning" if low_l else "Normal", "amber" if low_l else "green"))
        else:
            kpi_card("Light Intensity (LDR)", "NOT CONNECTED", f"No valid LDR reading · {ts_str}", status_pill("Critical", "red"))
        y_l = "estimated_lux" if df["estimated_lux"].notna().any() else "ldr_raw"
        fig_l = px.line(df, x="recorded_at", y=y_l, color_discrete_sequence=["#D97706"])
        style_plotly(fig_l, height=220, y_title="Lux" if y_l == "estimated_lux" else "ADC")
        st.plotly_chart(fig_l, width="stretch")

    with c4:
        if curr["sound_valid"] and (pd.notna(curr["estimated_db"]) or pd.notna(curr["sound_raw"])):
            s_val = f"{curr['estimated_db']:.1f} dB" if pd.notna(curr["estimated_db"]) else f"ADC {int(curr['sound_raw'])}"
            loud = (pd.notna(curr["estimated_db"]) and float(curr["estimated_db"]) > cfg["noise_db_threshold"]) or (
                pd.notna(curr["sound_raw"]) and int(curr["sound_raw"]) > cfg["noise_raw_threshold"]
            )
            kpi_card("Noise Level (Sound)", s_val, f"Raw ADC: {curr['sound_raw']} ({curr['sound_mode']}) · {ts_str}", status_pill("Warning" if loud else "Normal", "amber" if loud else "green"))
        else:
            kpi_card("Noise Level (Sound)", "NOT CONNECTED", f"No valid sound reading · {ts_str}", status_pill("Critical", "red"))
        y_s = "estimated_db" if df["estimated_db"].notna().any() else "sound_raw"
        fig_s = px.line(df, x="recorded_at", y=y_s, color_discrete_sequence=["#2563EB"])
        style_plotly(fig_s, height=220, y_title="dB" if y_s == "estimated_db" else "ADC")
        st.plotly_chart(fig_s, width="stretch")

    st.download_button(
        "Download Readings CSV",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name=f"classroom_{classroom_code}_{mode.lower()}_readings.csv",
        mime="text/csv",
    )


# ==============================================================================
# 3. Occupancy
# ==============================================================================

def render_occupancy(mode: str, classroom_code: str) -> None:
    page_header("Student Presence & Teacher Alerts", "Real-time student presence tracking and automatic SMS / WhatsApp notifications to the teacher")
    occ = api_get("/api/v1/occupancy", {"classroom_code": classroom_code, "mode": mode})
    readings_resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 120})
    notif_resp = api_get("/api/v1/notifications", {"classroom_code": classroom_code, "mode": mode, "limit": 20})

    st.info(occ["note"])

    status = occ["current_status"]
    pres_lbl = occ.get("presence_label", status)
    tone = "green" if status == "ACTIVE" else ("amber" if status == "INACTIVE" else "slate")
    sess_min = round(occ.get("current_session_sec", 0) / 60.0, 1)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card("Student Presence", "PRESENT" if status == "ACTIVE" else ("CLASSROOM FREE" if status == "INACTIVE" else "UNKNOWN"), f"Current state for {sess_min} min", status_pill(pres_lbl, tone))
    with c2:
        kpi_card("Today's Presence Summary", f"{occ.get('today_active_minutes', 0):.0f} min", f"Free / Empty today: {occ.get('today_free_minutes', 0):.0f} min", status_pill("Today", "blue"))
    with c3:
        kpi_card("Last Detected Movement", _fmt_ts(occ["last_motion_at"]), "Latest motion trigger timestamp", status_pill("Sensor", "blue"))
    with c4:
        cfg_n = notif_resp["config"]
        n_ready = cfg_n["provider_ready"]
        kpi_card(
            "Teacher SMS / WhatsApp",
            cfg_n["teacher_phone_masked"],
            f"Channel: {cfg_n['notify_channel']} · Free Alert: {'ON' if cfg_n['notify_on_free'] else 'OFF'}",
            status_pill("Ready" if n_ready else "Setup Needed", "green" if n_ready else "amber"),
        )

    readings = readings_resp.get("readings", [])
    if readings:
        df = pd.DataFrame(readings)
        df["recorded_at"] = pd.to_datetime(df["recorded_at"])
        df["occ_num"] = df["occupancy_status"].map({"ACTIVE": 1, "INACTIVE": 0}).fillna(0)
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=df["recorded_at"], y=df["occ_num"],
                mode="lines", line_shape="hv", fill="tozeroy",
                line=dict(color="#16A34A", width=2),
                fillcolor="rgba(22, 163, 74, 0.12)",
                name="Presence (1=Present, 0=Free)",
            )
        )
        style_plotly(fig, height=240, y_title="Presence")
        fig.update_yaxes(tickvals=[0, 1], ticktext=["FREE / NO STUDENTS", "STUDENTS PRESENT"])
        st.plotly_chart(fig, width="stretch")

    # Teacher SMS / WhatsApp Notification Panel
    st.markdown("#### Teacher SMS / WhatsApp Presence Notifications")
    col_t1, col_t2 = st.columns([2, 1])
    with col_t1:
        if not notif_resp["config"]["provider_ready"]:
            st.warning(
                "To deliver real SMS or WhatsApp messages to the teacher's phone: "
                "set the teacher's phone number in **System Settings** and add your **Twilio** or **CallMeBot** credentials in `.env`."
            )
    with col_t2:
        if st.button("Send Test 'Classroom Free' Message", type="primary", width="stretch"):
            res = api_post("/api/v1/notifications/test", {"classroom_code": classroom_code, "event_type": "CLASSROOM_FREE"})
            if res["status"] == "SENT":
                st.success(f"Sent via {res['channel']} to {res['recipient_masked']} ({res['provider_response']})")
            else:
                st.info(f"Logged ({res['status']}): {res['provider_response']}")
            st.rerun()

    logs = notif_resp.get("logs", [])
    if logs:
        st.dataframe(pd.DataFrame(logs), width="stretch", hide_index=True)
    else:
        st.caption("No teacher notifications dispatched yet. A message is generated automatically when the classroom transitions to FREE (no students).")

    history = occ.get("history", [])
    if history:
        st.markdown("#### Occupancy Session History")
        st.dataframe(pd.DataFrame(history), width="stretch", hide_index=True)
    else:
        st.info("No occupancy history recorded yet.")


# ==============================================================================
# 4. Energy Monitoring
# ==============================================================================

def render_energy(mode: str, classroom_code: str) -> None:
    page_header("Energy Monitoring", "Calibrated current, configured voltage, power draw, and energy consumption")
    energy = api_get("/api/v1/energy", {"classroom_code": classroom_code, "mode": mode, "limit": 300})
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
        kpi_card("Power (W)", p_val, "P = V × I (computed from valid current)", status_pill("Calculated", "blue"))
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

    df = pd.DataFrame(series)
    df["recorded_at"] = pd.to_datetime(df["recorded_at"])

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df["recorded_at"], y=df["power_w"], mode="lines", name="Power (W)", line=dict(color="#2563EB", width=2), fill="tozeroy", fillcolor="rgba(37,99,235,0.08)"))
    anoms = df[df["is_anomaly"] == True]
    if not anoms.empty:
        fig.add_trace(go.Scatter(x=anoms["recorded_at"], y=anoms["power_w"], mode="markers", name="AI Anomaly", marker=dict(color="#DC2626", size=9, symbol="x")))
    style_plotly(fig, height=290, y_title="Power (W)")
    st.plotly_chart(fig, width="stretch")

    occ_summary = df.groupby("is_occupied")["energy_kwh_interval"].sum().reset_index()
    occ_summary["State"] = occ_summary["is_occupied"].map({True: "Occupied (ACTIVE)", False: "Unoccupied (INACTIVE)"})
    fig_bar = px.bar(
        occ_summary, x="State", y="energy_kwh_interval",
        color="State", color_discrete_map={"Occupied (ACTIVE)": "#16A34A", "Unoccupied (INACTIVE)": "#D97706"},
        title="Energy Usage: Occupied vs Unoccupied (kWh)",
    )
    style_plotly(fig_bar, height=240, y_title="Energy (kWh)")
    st.plotly_chart(fig_bar, width="stretch")


# ==============================================================================
# 5. Comfort Analysis
# ==============================================================================

def render_comfort(mode: str, classroom_code: str) -> None:
    page_header("Classroom Comfort Analysis", "Indicative comfort score based on temperature, humidity, and light intensity")
    comfort = api_get("/api/v1/comfort", {"classroom_code": classroom_code, "mode": mode})

    st.info(f"**Note:** {comfort['disclaimer']}")

    score = comfort["overall_score"]
    status = comfort["status"]
    tone = "green" if status == "OPTIMAL" else ("blue" if status == "ACCEPTABLE" else ("amber" if status == "SUBOPTIMAL" else "red"))

    col_g, col_b = st.columns([1.0, 1.3])
    with col_g:
        fig_g = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=score if score is not None else 0,
                number={"suffix": " / 100"},
                title={"text": f"Comfort Score ({status})"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": "#2563EB"},
                    "steps": [
                        {"range": [0, 50], "color": "#FEE2E2"},
                        {"range": [50, 70], "color": "#FEF3C7"},
                        {"range": [70, 85], "color": "#DBEAFE"},
                        {"range": [85, 100], "color": "#DCFCE7"},
                    ],
                },
            )
        )
        style_plotly(fig_g, height=260)
        st.plotly_chart(fig_g, width="stretch")

    with col_b:
        kpi_card(
            "Overall Comfort Status",
            f"{score:.1f} / 100" if score is not None else "Unavailable",
            f"Updated: {_fmt_ts(comfort.get('recorded_at'))}",
            status_pill(status, tone),
        )
        contrib = pd.DataFrame(
            [
                {"Parameter": "Temperature (45%)", "Score": comfort.get("temp_score") or 0.0},
                {"Parameter": "Humidity (30%)", "Score": comfort.get("humidity_score") or 0.0},
                {"Parameter": "Light Intensity (25%)", "Score": comfort.get("light_score") or 0.0},
            ]
        )
        fig_b = px.bar(
            contrib, x="Score", y="Parameter", orientation="h",
            range_x=[0, 100], color="Score", color_continuous_scale=["#DC2626", "#D97706", "#16A34A"],
        )
        style_plotly(fig_b, height=190, y_title="")
        fig_b.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_b, width="stretch")

    st.markdown("#### Suggestions to Improve Classroom Comfort")
    for sug in comfort.get("suggestions", []):
        st.markdown(f"- {sug}")


# ==============================================================================
# 6. AI Anomaly Detection
# ==============================================================================

def render_anomalies(mode: str, classroom_code: str) -> None:
    page_header("AI Anomaly Detection", "Scikit-learn Isolation Forest analysis of historical energy consumption")
    anom_resp = api_get("/api/v1/anomalies", {"classroom_code": classroom_code, "mode": mode})
    energy_resp = api_get("/api/v1/energy", {"classroom_code": classroom_code, "mode": mode, "limit": 300})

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

    series = energy_resp.get("series", [])
    if series:
        df = pd.DataFrame(series)
        df["recorded_at"] = pd.to_datetime(df["recorded_at"])
        normal_df = df[df["is_anomaly"] == False]
        anom_df = df[df["is_anomaly"] == True]

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=normal_df["recorded_at"], y=normal_df["power_w"], mode="markers+lines", name="Normal Consumption", line=dict(color="#2563EB", width=1.8), marker=dict(color="#2563EB", size=5)))
        if not anom_df.empty:
            fig.add_trace(go.Scatter(x=anom_df["recorded_at"], y=anom_df["power_w"], mode="markers", name="Unusual Consumption", marker=dict(color="#DC2626", size=10, symbol="x"), text=anom_df["anomaly_reason"]))
        style_plotly(fig, height=290, y_title="Power (W)")
        st.plotly_chart(fig, width="stretch")

    if anomalies:
        st.markdown("#### Detected Anomalies & Explanations")
        st.dataframe(pd.DataFrame(anomalies), width="stretch", hide_index=True)
    elif ready:
        st.info("No unusual energy consumption patterns detected.")
