"""Streamlit dashboard views for Pages 1–6:
1. Dashboard (Command Center)
2. Live Monitoring
3. Classroom Occupancy
4. Energy Analytics
5. AI Anomaly Detection
6. Comfort Analysis
"""

from datetime import datetime
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from frontend.api_client import api_get, api_post
from frontend.styles import kpi_card, status_pill, style_plotly


def _fmt_ts(ts: str | None) -> str:
    if not ts:
        return "—"
    return ts.replace("T", " ")[:19] + " UTC"


def _sensor_card_html(
    title: str,
    value_str: str,
    prev_str: str,
    badge_text: str,
    badge_tone: str,
    ts_str: str,
    extra_note: str = "",
) -> str:
    return f"""
    <div class="sc-card">
        <div style="display:flex;justify-content:space-between;align-items:center;">
            <span class="sc-card-label">{title}</span>
            {status_pill(badge_text, badge_tone)}
        </div>
        <div class="sc-card-value">{value_str}</div>
        <div class="sc-card-sub">
            Previous / Trend: <b>{prev_str}</b><br/>
            Updated: <span class="mono">{ts_str}</span>
            {f'<br/><span style="color:#94A3B8">{extra_note}</span>' if extra_note else ''}
        </div>
    </div>
    """


# ==============================================================================
# 1. Overview / Command Center
# ==============================================================================

def render_dashboard(mode: str, classroom_code: str) -> None:
    st.markdown("### Command Center Overview")
    summary = api_get("/api/v1/summary", {"mode": mode})
    readings_resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 80})
    alerts_resp = api_get("/api/v1/alerts", {"mode": mode, "include_resolved": False})
    recs_resp = api_get("/api/v1/recommendations", {"classroom_code": classroom_code, "mode": mode})

    # Top Command KPI Row
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card(
            "Classrooms Monitored",
            str(summary["total_classrooms"]),
            f"Active: {summary['active_classrooms']} · Inactive: {summary['inactive_classrooms']}",
            status_pill(f"{summary['active_classrooms']} ACTIVE", "green" if summary["active_classrooms"] > 0 else "slate"),
        )
    with c2:
        t_val = f"{summary['avg_temperature_c']:.1f} °C" if summary["avg_temperature_c"] is not None else "—"
        h_val = f"{summary['avg_humidity_pct']:.1f} %" if summary["avg_humidity_pct"] is not None else "—"
        kpi_card("Avg Environment", t_val, f"Average Humidity: {h_val}", status_pill("DHT22", "blue"))
    with c3:
        p_val = f"{summary['current_power_w']:.2f} W" if summary["current_power_w"] is not None else "—"
        e_val = f"{summary['total_energy_kwh']:.4f} kWh"
        kpi_card("Current Power Draw", p_val, f"Total Consumed: {e_val}", status_pill("ENERGY", "violet"))
    with c4:
        a_cnt = summary["active_alerts_count"]
        esp_st = summary["esp32_connection_status"]
        a_tone = "red" if a_cnt > 0 else "green"
        e_tone = "green" if esp_st == "ONLINE" else ("red" if esp_st == "OFFLINE" else "slate")
        kpi_card(
            "Active Alerts & Node",
            str(a_cnt),
            f"ESP32 Status: {esp_st} · Unread: {summary['unread_alerts_count']}",
            status_pill(esp_st, e_tone),
        )

    readings = readings_resp.get("readings", [])
    if not readings:
        st.info(
            "No sensor readings recorded yet in LIVE HARDWARE MODE. "
            "Connect your ESP32 to `/api/v1/telemetry` (see **Hardware Status**) or switch to **DEMO / SIMULATION MODE** in System Settings."
        )
        return

    df = pd.DataFrame(readings)
    df["recorded_at"] = pd.to_datetime(df["recorded_at"])

    col_left, col_right = st.columns([1.6, 1.0])
    with col_left:
        st.markdown("#### Environmental & Power Telemetry Trend")
        fig = go.Figure()
        if df["temperature_c"].notna().any():
            fig.add_trace(
                go.Scatter(
                    x=df["recorded_at"], y=df["temperature_c"],
                    name="Temp (°C)", mode="lines", line=dict(color="#38BDF8", width=2),
                )
            )
        if df["humidity_pct"].notna().any():
            fig.add_trace(
                go.Scatter(
                    x=df["recorded_at"], y=df["humidity_pct"],
                    name="Humidity (%)", mode="lines", line=dict(color="#22D3EE", width=2, dash="dot"),
                )
            )
        if df["power_w"].notna().any():
            fig.add_trace(
                go.Scatter(
                    x=df["recorded_at"], y=df["power_w"],
                    name="Power (W)", mode="lines", line=dict(color="#818CF8", width=2), yaxis="y2",
                )
            )
        style_plotly(fig, height=340, y_title="Temp (°C) / Humidity (%)")
        fig.update_layout(
            yaxis2=dict(
                title="Power (W)", overlaying="y", side="right",
                gridcolor="rgba(0,0,0,0)", zeroline=False,
            )
        )
        st.plotly_chart(fig, use_container_width=True)

    with col_right:
        st.markdown("#### Active Recommendations & Alerts")
        recs = recs_resp.get("recommendations", [])
        if recs:
            for r in recs[:3]:
                tone = "red" if r["priority"] == "HIGH" else "amber"
                st.markdown(
                    f"""
                    <div class="sc-card" style="padding:12px 14px;">
                        <div style="display:flex;justify-content:space-between;">
                            <b style="font-size:0.9rem;">{r['title']}</b>
                            {status_pill(r['priority'], tone)}
                        </div>
                        <div class="sc-card-sub">{r['evidence_summary']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.success("No active optimization warnings for this classroom.")

        alerts = alerts_resp.get("alerts", [])
        if alerts:
            st.caption(f"Showing top unresolved alerts ({len(alerts)} total)")
            for a in alerts[:3]:
                st.warning(f"**[{a['category']}]** {a['title']} — _{_fmt_ts(a['created_at'])}_")


# ==============================================================================
# 2. Live Environmental Monitoring
# ==============================================================================

def render_live_monitoring(mode: str, classroom_code: str) -> None:
    st.markdown("### Live Environmental Monitoring")
    resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 100})
    settings_resp = api_get("/api/v1/settings", {"classroom_code": classroom_code})
    cfg = settings_resp["classroom"]
    readings = resp.get("readings", [])

    if not readings:
        st.info("No live environmental readings available yet for this mode.")
        return

    df = pd.DataFrame(readings)
    df["recorded_at"] = pd.to_datetime(df["recorded_at"])
    curr = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else None
    ts_str = _fmt_ts(str(curr["recorded_at"]))

    # Four individual sensor cards
    c1, c2 = st.columns(2)
    with c1:
        if curr["dht_valid"] and pd.notna(curr["temperature_c"]):
            t_now = float(curr["temperature_c"])
            t_prev = f"{float(prev['temperature_c']):.1f} °C (Δ {t_now - float(prev['temperature_c']):+.1f})" if prev is not None and pd.notna(prev["temperature_c"]) else "Initial reading"
            in_range = cfg["comfort_temp_min"] <= t_now <= cfg["comfort_temp_max"]
            st.markdown(
                _sensor_card_html(
                    "Temperature (DHT22)", f"{t_now:.1f} °C", t_prev,
                    "IN RANGE" if in_range else "OUT OF RANGE",
                    "green" if in_range else "amber", ts_str,
                    f"Target: {cfg['comfort_temp_min']}–{cfg['comfort_temp_max']} °C",
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                _sensor_card_html("Temperature (DHT22)", "FAULT / NaN", "—", "DISCONNECTED", "red", ts_str),
                unsafe_allow_html=True,
            )
        fig_t = px.area(df, x="recorded_at", y="temperature_c", color_discrete_sequence=["#38BDF8"])
        style_plotly(fig_t, height=220, y_title="°C")
        st.plotly_chart(fig_t, use_container_width=True)

    with c2:
        if curr["dht_valid"] and pd.notna(curr["humidity_pct"]):
            h_now = float(curr["humidity_pct"])
            h_prev = f"{float(prev['humidity_pct']):.1f} % (Δ {h_now - float(prev['humidity_pct']):+.1f})" if prev is not None and pd.notna(prev["humidity_pct"]) else "Initial reading"
            in_range = cfg["comfort_humidity_min"] <= h_now <= cfg["comfort_humidity_max"]
            st.markdown(
                _sensor_card_html(
                    "Relative Humidity (DHT22)", f"{h_now:.1f} %", h_prev,
                    "IN RANGE" if in_range else "OUT OF RANGE",
                    "green" if in_range else "amber", ts_str,
                    f"Target: {cfg['comfort_humidity_min']}–{cfg['comfort_humidity_max']} %",
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                _sensor_card_html("Relative Humidity (DHT22)", "FAULT / NaN", "—", "DISCONNECTED", "red", ts_str),
                unsafe_allow_html=True,
            )
        fig_h = px.area(df, x="recorded_at", y="humidity_pct", color_discrete_sequence=["#22D3EE"])
        style_plotly(fig_h, height=220, y_title="% RH")
        st.plotly_chart(fig_h, use_container_width=True)

    c3, c4 = st.columns(2)
    with c3:
        ldr_val = f"{curr['estimated_lux']:.0f} lux" if pd.notna(curr["estimated_lux"]) else f"ADC {int(curr['ldr_raw'])}" if pd.notna(curr["ldr_raw"]) else "—"
        ldr_sub = f"Raw ADC: {int(curr['ldr_raw'])} ({curr['ldr_mode']})" if pd.notna(curr["ldr_raw"]) else f"Mode: {curr['ldr_mode']}"
        ldr_prev = f"ADC {int(prev['ldr_raw'])}" if prev is not None and pd.notna(prev["ldr_raw"]) else "Initial reading"
        low_l = (pd.notna(curr["estimated_lux"]) and float(curr["estimated_lux"]) < cfg["comfort_lux_min"]) or (
            pd.notna(curr["ldr_raw"]) and int(curr["ldr_raw"]) < cfg["ldr_raw_min"]
        )
        st.markdown(
            _sensor_card_html(
                "Light Intensity (LDR)", ldr_val, ldr_prev,
                "DIM" if low_l else "ADEQUATE",
                "amber" if low_l else "green", ts_str, ldr_sub,
            ),
            unsafe_allow_html=True,
        )
        y_col = "estimated_lux" if df["estimated_lux"].notna().any() else "ldr_raw"
        fig_l = px.line(df, x="recorded_at", y=y_col, color_discrete_sequence=["#FBBF24"])
        style_plotly(fig_l, height=220, y_title="Lux" if y_col == "estimated_lux" else "ADC")
        st.plotly_chart(fig_l, use_container_width=True)

    with c4:
        snd_val = f"{curr['estimated_db']:.1f} dB" if pd.notna(curr["estimated_db"]) else f"ADC {int(curr['sound_raw'])}" if pd.notna(curr["sound_raw"]) else "—"
        snd_sub = f"Raw ADC: {int(curr['sound_raw'])} ({curr['sound_mode']})" if pd.notna(curr["sound_raw"]) else f"Mode: {curr['sound_mode']}"
        snd_prev = f"ADC {int(prev['sound_raw'])}" if prev is not None and pd.notna(prev["sound_raw"]) else "Initial reading"
        loud = (pd.notna(curr["estimated_db"]) and float(curr["estimated_db"]) > cfg["noise_db_threshold"]) or (
            pd.notna(curr["sound_raw"]) and int(curr["sound_raw"]) > cfg["noise_raw_threshold"]
        )
        st.markdown(
            _sensor_card_html(
                "Noise Level (Sound Sensor)", snd_val, snd_prev,
                "LOUD" if loud else "QUIET",
                "red" if loud else "green", ts_str, snd_sub,
            ),
            unsafe_allow_html=True,
        )
        y_col_s = "estimated_db" if df["estimated_db"].notna().any() else "sound_raw"
        fig_s = px.line(df, x="recorded_at", y=y_col_s, color_discrete_sequence=["#818CF8"])
        style_plotly(fig_s, height=220, y_title="Est. dB" if y_col_s == "estimated_db" else "ADC")
        st.plotly_chart(fig_s, use_container_width=True)


# ==============================================================================
# 3. Classroom Occupancy
# ==============================================================================

def render_occupancy(mode: str, classroom_code: str) -> None:
    st.markdown("### Classroom Occupancy Detection (PIR Sensor)")
    occ = api_get("/api/v1/occupancy", {"classroom_code": classroom_code, "mode": mode})
    readings_resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 120})

    st.info(occ["note"])

    status = occ["current_status"]
    tone = "green" if status == "ACTIVE" else ("amber" if status == "INACTIVE" else "slate")
    last_motion = _fmt_ts(occ["last_motion_at"])
    timeout_min = round(occ["timeout_sec"] / 60.0, 1)

    c1, c2, c3 = st.columns(3)
    with c1:
        kpi_card("Current Occupancy State", status, "Derived from PIR motion + timeout", status_pill(status, tone))
    with c2:
        kpi_card("Last Motion Detected", last_motion, "Timestamp of latest PIR HIGH trigger", status_pill("PIR HC-SR501", "blue"))
    with c3:
        kpi_card("Inactivity Timeout", f"{occ['timeout_sec']} s ({timeout_min} min)", "Transitions ACTIVE → INACTIVE when no motion", status_pill("CONFIGURABLE", "violet"))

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
                line=dict(color="#10B981", width=2),
                name="Occupancy (1=ACTIVE, 0=INACTIVE)",
            )
        )
        style_plotly(fig, height=260, y_title="State")
        fig.update_yaxes(tickvals=[0, 1], ticktext=["INACTIVE", "ACTIVE"])
        st.plotly_chart(fig, use_container_width=True)

    history = occ.get("history", [])
    if history:
        st.markdown("#### Occupancy Session History")
        hist_df = pd.DataFrame(history)
        st.dataframe(hist_df, use_container_width=True, hide_index=True)
    else:
        st.info("No occupancy state transitions recorded yet.")


# ==============================================================================
# 4. Energy Analytics
# ==============================================================================

def render_energy(mode: str, classroom_code: str) -> None:
    st.markdown("### Energy & Electrical Consumption Analytics")
    energy = api_get("/api/v1/energy", {"classroom_code": classroom_code, "mode": mode, "limit": 300})
    latest = energy["latest"]

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        val = f"{latest['current_a']:.3f} A" if latest["current_a"] is not None else "—"
        kpi_card("Measured Current", val, "Calibrated current sensor output", status_pill("AMPERES", "blue"))
    with c2:
        v_val = f"{energy['nominal_voltage_v']:.1f} V ({energy['supply_type']})"
        kpi_card("Configured Supply Voltage", v_val, "Configured in System Settings", status_pill(energy["supply_type"], "violet"))
    with c3:
        p_val = f"{latest['power_w']:.2f} W" if latest["power_w"] is not None else "—"
        kpi_card("Instantaneous Power", p_val, "Computed from measured I × configured V", status_pill("WATTS", "cyan" if False else "blue"))
    with c4:
        kpi_card(
            "Energy Consumed",
            f"{energy['today_kwh']:.5f} kWh",
            f"7-Day: {energy['last_7d_kwh']:.5f} kWh · Cumulative: {latest['cumulative_kwh']:.5f} kWh",
            status_pill("INTEGRATED", "green"),
        )

    series = energy.get("series", [])
    if not series:
        st.info("No electrical telemetry available yet. Connect current sensor & ESP32 or use DEMO mode.")
        return

    df = pd.DataFrame(series)
    df["recorded_at"] = pd.to_datetime(df["recorded_at"])

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["recorded_at"], y=df["power_w"],
            mode="lines", name="Power (W)", line=dict(color="#38BDF8", width=2),
            fill="tozeroy", fillcolor="rgba(56, 189, 248, 0.12)",
        )
    )
    anoms = df[df["is_anomaly"] == True]
    if not anoms.empty:
        fig.add_trace(
            go.Scatter(
                x=anoms["recorded_at"], y=anoms["power_w"],
                mode="markers", name="AI Anomaly",
                marker=dict(color="#F43F5E", size=10, symbol="diamond"),
            )
        )
    style_plotly(fig, height=320, y_title="Power (W)")
    st.plotly_chart(fig, use_container_width=True)

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### Occupied vs Unoccupied Energy Split")
        occ_summary = (
            df.groupby("is_occupied")["energy_kwh_interval"]
            .sum()
            .reset_index()
        )
        occ_summary["State"] = occ_summary["is_occupied"].map({True: "Occupied (ACTIVE)", False: "Unoccupied (INACTIVE)"})
        fig_bar = px.bar(
            occ_summary, x="State", y="energy_kwh_interval",
            color="State", color_discrete_map={"Occupied (ACTIVE)": "#10B981", "Unoccupied (INACTIVE)": "#F59E0B"},
        )
        style_plotly(fig_bar, height=260, y_title="Energy (kWh)")
        st.plotly_chart(fig_bar, use_container_width=True)

    with col_b:
        st.markdown("#### Daily Energy Summary (kWh)")
        df["date"] = df["recorded_at"].dt.date.astype(str)
        daily = df.groupby("date")["energy_kwh_interval"].sum().reset_index()
        fig_d = px.bar(daily, x="date", y="energy_kwh_interval", color_discrete_sequence=["#818CF8"])
        style_plotly(fig_d, height=260, y_title="kWh")
        st.plotly_chart(fig_d, use_container_width=True)


# ==============================================================================
# 5. AI Anomaly Detection
# ==============================================================================

def render_anomalies(mode: str, classroom_code: str) -> None:
    st.markdown("### AI-Based Energy Anomaly Detection (Isolation Forest)")
    anom_resp = api_get("/api/v1/anomalies", {"classroom_code": classroom_code, "mode": mode})
    energy_resp = api_get("/api/v1/energy", {"classroom_code": classroom_code, "mode": mode, "limit": 300})

    ready = anom_resp["model_ready"]
    samples = anom_resp["valid_samples"]
    min_req = anom_resp["min_samples_required"]
    anomalies = anom_resp.get("anomalies", [])

    c1, c2, c3 = st.columns(3)
    with c1:
        kpi_card(
            "Model Readiness",
            "ACTIVE" if ready else "COLLECTING DATA",
            f"Valid samples: {samples} / {min_req} minimum required",
            status_pill("READY" if ready else "WARMUP", "green" if ready else "amber"),
        )
    with c2:
        kpi_card("Algorithm", "Isolation Forest", "Scikit-learn multivariate outlier detector", status_pill("SCIKIT-LEARN", "violet"))
    with c3:
        kpi_card("Anomalies Flagged", str(len(anomalies)), "Abnormal power events identified", status_pill("ALERT" if anomalies else "CLEAN", "red" if anomalies else "green"))

    if not ready:
        st.progress(min(1.0, samples / max(min_req, 1)))
        st.warning(
            f"Insufficient historical data ({samples}/{min_req} samples). "
            "No synthetic AI alerts are generated until enough real baseline samples exist."
        )

    if st.button("Re-run Isolation Forest on Stored History", type="primary"):
        res = api_post("/api/v1/anomalies/retrain", params={"classroom_code": classroom_code, "mode": mode})
        st.success(f"Model evaluation completed: status={res['status']}, anomalies_found={res['anomalies_found']}")
        st.rerun()

    series = energy_resp.get("series", [])
    if series:
        df = pd.DataFrame(series)
        df["recorded_at"] = pd.to_datetime(df["recorded_at"])
        normal_df = df[df["is_anomaly"] == False]
        anom_df = df[df["is_anomaly"] == True]

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=normal_df["recorded_at"], y=normal_df["power_w"],
                mode="markers+lines", name="Normal Readings",
                line=dict(color="#38BDF8", width=1.5),
                marker=dict(color="#38BDF8", size=5),
            )
        )
        if not anom_df.empty:
            fig.add_trace(
                go.Scatter(
                    x=anom_df["recorded_at"], y=anom_df["power_w"],
                    mode="markers", name="Anomalous Readings",
                    marker=dict(color="#F43F5E", size=12, symbol="x"),
                    text=anom_df["anomaly_reason"],
                )
            )
        style_plotly(fig, height=320, y_title="Power (W)")
        st.plotly_chart(fig, use_container_width=True)

    if anomalies:
        st.markdown("#### Detected Anomaly Log")
        st.dataframe(pd.DataFrame(anomalies), use_container_width=True, hide_index=True)
    elif ready:
        st.info("No anomalies detected in the current dataset.")


# ==============================================================================
# 6. Comfort Analysis
# ==============================================================================

def render_comfort(mode: str, classroom_code: str) -> None:
    st.markdown("### Classroom Comfort Analysis")
    comfort = api_get("/api/v1/comfort", {"classroom_code": classroom_code, "mode": mode})

    st.caption(f"**Methodology Notice:** {comfort['disclaimer']}")

    score = comfort["overall_score"]
    status = comfort["status"]
    tone = "green" if status == "OPTIMAL" else ("blue" if status == "ACCEPTABLE" else ("amber" if status == "SUBOPTIMAL" else "red"))

    col_gauge, col_bars = st.columns([1.0, 1.3])
    with col_gauge:
        fig_g = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=score if score is not None else 0,
                number={"suffix": " / 100"},
                title={"text": f"Comfort Index ({status})"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": "#38BDF8"},
                    "steps": [
                        {"range": [0, 50], "color": "rgba(244,63,94,0.22)"},
                        {"range": [50, 70], "color": "rgba(245,158,11,0.22)"},
                        {"range": [70, 85], "color": "rgba(56,189,248,0.22)"},
                        {"range": [85, 100], "color": "rgba(16,185,129,0.22)"},
                    ],
                },
            )
        )
        fig_g.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#F1F5F9"),
            height=290,
            margin=dict(l=20, r=20, t=50, b=10),
        )
        st.plotly_chart(fig_g, use_container_width=True)

    with col_bars:
        kpi_card(
            "Comfort Status",
            f"{score:.1f} / 100" if score is not None else "Unavailable",
            f"Recorded at: {_fmt_ts(comfort.get('recorded_at'))}",
            status_pill(status, tone),
        )
        contrib = pd.DataFrame(
            [
                {"Parameter": "Temperature (45% wt)", "Score": comfort.get("temp_score") or 0.0},
                {"Parameter": "Humidity (30% wt)", "Score": comfort.get("humidity_score") or 0.0},
                {"Parameter": "Light Intensity (25% wt)", "Score": comfort.get("light_score") or 0.0},
            ]
        )
        fig_b = px.bar(
            contrib, x="Score", y="Parameter", orientation="h",
            range_x=[0, 100], color="Score", color_continuous_scale=["#F43F5E", "#F59E0B", "#10B981"],
        )
        style_plotly(fig_b, height=200, y_title="")
        fig_b.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_b, use_container_width=True)

    st.markdown("#### Comfort Improvement Suggestions")
    for sug in comfort.get("suggestions", []):
        st.markdown(f"- {sug}")
