"""Streamlit dashboard views for Pages 1–6 (SMART CLASSROOM INTELLIGENCE):
1. Dashboard (Executive Command Center)
2. Live Monitoring
3. Classroom Occupancy
4. Energy Analytics (+ Energy Efficiency Index & Energy Waste Detection)
5. AI Anomaly Detection
6. Comfort Analysis (+ Temp/Humidity correlation & Comfort Trend)
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from frontend.api_client import api_get, api_post
from frontend.styles import (
    intelligent_status_pill,
    kpi_card,
    page_header,
    provenance_pill,
    status_pill,
    style_plotly,
)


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
    prov_html: str = "",
    extra_note: str = "",
) -> str:
    return f"""
    <div class="sc-card">
        <div style="display:flex;justify-content:space-between;align-items:center;">
            <span class="sc-card-label">{title}</span>
            <div>{prov_html} {status_pill(badge_text, badge_tone)}</div>
        </div>
        <div class="sc-card-value">{value_str}</div>
        <div class="sc-card-sub">
            Previous: <b>{prev_str}</b><br/>
            Updated: <span class="mono">{ts_str}</span>
            {f'<br/><span>{extra_note}</span>' if extra_note else ''}
        </div>
    </div>
    """


# ==============================================================================
# 1. Executive Command Center
# ==============================================================================

def render_dashboard(mode: str, classroom_code: str) -> None:
    page_header(
        "Executive Command Center",
        "SMART CLASSROOM INTELLIGENCE — \"Intelligence for Better Learning Environments.\"",
    )
    with st.spinner("Loading campus executive metrics..."):
        exec_data = api_get("/api/v1/executive", {"mode": mode})
        readings_resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 80})

    # Top Executive KPI Row
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        eff_val = f"{exec_data['campus_energy_efficiency']:.1f} / 100" if exec_data["campus_energy_efficiency"] is not None else "—"
        kpi_card(
            "Campus Energy Efficiency",
            eff_val,
            f"Classroom Utilization: {exec_data['utilization_pct']}% ({exec_data['active_classrooms']}/{exec_data['total_classrooms']} active)",
            provenance_pill(mode, "CALCULATED"),
        )
    with c2:
        cmf_val = f"{exec_data['avg_comfort_score']:.1f} / 100" if exec_data["avg_comfort_score"] is not None else "—"
        kpi_card(
            "Avg Classroom Comfort",
            cmf_val,
            f"Monitored Rooms: {exec_data['total_classrooms']} · Selected: {classroom_code}",
            provenance_pill(mode, "ESTIMATED"),
        )
    with c3:
        cur = exec_data["currency"]
        sav_line = (
            f"Wasted: {exec_data['wasted_energy_kwh']:.5f} kWh (~{cur}{exec_data['estimated_waste_cost']:.2f})"
            if exec_data["financial_savings_available"]
            else f"Wasted: {exec_data['wasted_energy_kwh']:.5f} kWh · Power: {exec_data['total_power_w']:.1f} W"
        )
        kpi_card(
            "Total Energy Consumed",
            f"{exec_data['total_energy_kwh']:.4f} kWh",
            sav_line,
            provenance_pill(mode, "MEASURED"),
        )
    with c4:
        crit = exec_data["critical_alerts_count"]
        hw_str = f"{exec_data['active_hardware_devices']} / {exec_data['total_hardware_devices']}"
        kpi_card(
            "Critical Alerts & Hardware",
            str(crit),
            f"Online Hardware: {hw_str} · Opportunities: {exec_data['saving_opportunities_count']}",
            status_pill("Critical" if crit > 0 else "Nominal", "red" if crit > 0 else "green"),
        )

    # Campus Intelligence Summary + Quick Fleet Status
    col_sum, col_fleet = st.columns([1.0, 1.35])
    with col_sum:
        st.markdown("#### Campus Intelligence Summary")
        bullets = "".join(f"<li style='margin-bottom:6px;'>{b}</li>" for b in exec_data["campus_intelligence_summary"])
        st.markdown(
            f"""
            <div class="sc-card">
                <div class="sc-card-label">Live Database-Backed Briefing ({mode})</div>
                <ul style="margin:6px 0 0 18px;padding:0;font-size:0.9rem;line-height:1.5;">
                    {bullets}
                </ul>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Energy Consumed vs Wasted across classrooms
        fleet = exec_data.get("fleet", [])
        if fleet:
            fdf = pd.DataFrame(fleet)
            fig_w = go.Figure()
            fig_w.add_trace(go.Bar(x=fdf["classroom_code"], y=fdf["cumulative_kwh"], name="Total (kWh)", marker_color="#007AFF"))
            fig_w.add_trace(go.Bar(x=fdf["classroom_code"], y=fdf["wasted_kwh"], name="Wasted Idle (kWh)", marker_color="#FF9500"))
            style_plotly(fig_w, height=230, y_title="kWh")
            fig_w.update_layout(barmode="group")
            st.plotly_chart(fig_w, width="stretch")

    with col_fleet:
        st.markdown("#### Intelligent Classroom Status Matrix")
        fleet = exec_data.get("fleet", [])
        if fleet:
            for rm in fleet:
                st_badge = intelligent_status_pill(rm["status_color"], rm["status_label"])
                occ_badge = status_pill(rm["occupancy_status"], "green" if rm["occupancy_status"] == "ACTIVE" else "slate")
                cmf = f"{rm['comfort_score']:.1f}" if rm["comfort_score"] is not None else "—"
                eff = f"{rm['efficiency_score']:.1f}" if rm["efficiency_score"] is not None else "—"
                pwr = f"{rm['power_w']:.2f} W" if rm["power_w"] is not None else "—"
                st.markdown(
                    f"""
                    <div class="sc-card" style="padding:12px 16px;">
                        <div style="display:flex;justify-content:space-between;align-items:center;">
                            <b>{rm['classroom_code']} — {rm['classroom_name']}</b>
                            <div>{st_badge} {occ_badge}</div>
                        </div>
                        <div class="sc-card-sub">
                            Comfort: <b>{cmf}</b> · Efficiency: <b>{eff}</b> · Power: <b>{pwr}</b> ·
                            Wasted: <b>{rm['wasted_kwh']:.5f} kWh</b> · Alerts: <b>{rm['open_alerts']}</b>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    readings = readings_resp.get("readings", [])
    if not readings:
        st.info(
            "No sensor readings recorded yet in LIVE HARDWARE MODE. "
            "Connect your ESP32 to `/api/v1/telemetry` (see **Hardware Status**) or switch to **DEMO** mode in System Settings."
        )
        return

    df = pd.DataFrame(readings)
    df["recorded_at"] = pd.to_datetime(df["recorded_at"])
    st.markdown(f"#### Selected Classroom Trend ({classroom_code})")
    fig = go.Figure()
    if df["temperature_c"].notna().any():
        fig.add_trace(go.Scatter(x=df["recorded_at"], y=df["temperature_c"], name="Temp (°C)", mode="lines", line=dict(color="#007AFF", width=2.2, shape="spline")))
    if df["humidity_pct"].notna().any():
        fig.add_trace(go.Scatter(x=df["recorded_at"], y=df["humidity_pct"], name="Humidity (%)", mode="lines", line=dict(color="#32ADE6", width=2, dash="dot", shape="spline")))
    if df["power_w"].notna().any():
        fig.add_trace(go.Scatter(x=df["recorded_at"], y=df["power_w"], name="Power (W)", mode="lines", line=dict(color="#5856D6", width=2.2, shape="spline"), yaxis="y2"))
    style_plotly(fig, height=300, y_title="Temp (°C) / Humidity (%)")
    fig.update_layout(yaxis2=dict(title="Power (W)", overlaying="y", side="right", showgrid=False, zeroline=False))
    st.plotly_chart(fig, width="stretch")


# ==============================================================================
# 2. Live Environmental Monitoring
# ==============================================================================

def render_live_monitoring(mode: str, classroom_code: str) -> None:
    page_header("Live Environmental Monitoring", "Per-sensor telemetry with provenance badges (Measured vs Estimated vs Simulated)")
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

    c1, c2 = st.columns(2)
    with c1:
        if curr["dht_valid"] and pd.notna(curr["temperature_c"]):
            t_now = float(curr["temperature_c"])
            t_prev = f"{float(prev['temperature_c']):.1f} °C ({t_now - float(prev['temperature_c']):+.1f})" if prev is not None and pd.notna(prev["temperature_c"]) else "Initial reading"
            in_range = cfg["comfort_temp_min"] <= t_now <= cfg["comfort_temp_max"]
            st.markdown(
                _sensor_card_html(
                    "Temperature (DHT22)", f"{t_now:.1f} °C", t_prev,
                    "Optimal" if in_range else "Out of Range",
                    "green" if in_range else "amber", ts_str,
                    provenance_pill(mode, "MEASURED"),
                    f"Target: {cfg['comfort_temp_min']}–{cfg['comfort_temp_max']} °C",
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                _sensor_card_html("Temperature (DHT22)", "Fault / NaN", "—", "Disconnected", "red", ts_str),
                unsafe_allow_html=True,
            )
        fig_t = px.area(df, x="recorded_at", y="temperature_c", color_discrete_sequence=["#007AFF"])
        fig_t.update_traces(line=dict(width=2.2, shape="spline"), fillcolor="rgba(0,122,255,0.08)")
        style_plotly(fig_t, height=220, y_title="°C")
        st.plotly_chart(fig_t, width="stretch")

    with c2:
        if curr["dht_valid"] and pd.notna(curr["humidity_pct"]):
            h_now = float(curr["humidity_pct"])
            h_prev = f"{float(prev['humidity_pct']):.1f} % ({h_now - float(prev['humidity_pct']):+.1f})" if prev is not None and pd.notna(prev["humidity_pct"]) else "Initial reading"
            in_range = cfg["comfort_humidity_min"] <= h_now <= cfg["comfort_humidity_max"]
            st.markdown(
                _sensor_card_html(
                    "Relative Humidity (DHT22)", f"{h_now:.1f} %", h_prev,
                    "Optimal" if in_range else "Out of Range",
                    "green" if in_range else "amber", ts_str,
                    provenance_pill(mode, "MEASURED"),
                    f"Target: {cfg['comfort_humidity_min']}–{cfg['comfort_humidity_max']} %",
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                _sensor_card_html("Relative Humidity (DHT22)", "Fault / NaN", "—", "Disconnected", "red", ts_str),
                unsafe_allow_html=True,
            )
        fig_h = px.area(df, x="recorded_at", y="humidity_pct", color_discrete_sequence=["#32ADE6"])
        fig_h.update_traces(line=dict(width=2.2, shape="spline"), fillcolor="rgba(50,173,230,0.09)")
        style_plotly(fig_h, height=220, y_title="% RH")
        st.plotly_chart(fig_h, width="stretch")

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
                "Dim" if low_l else "Adequate",
                "amber" if low_l else "green", ts_str,
                provenance_pill(mode, "ESTIMATED" if pd.notna(curr["estimated_lux"]) else "MEASURED"),
                ldr_sub,
            ),
            unsafe_allow_html=True,
        )
        y_col = "estimated_lux" if df["estimated_lux"].notna().any() else "ldr_raw"
        fig_l = px.line(df, x="recorded_at", y=y_col, color_discrete_sequence=["#FF9500"])
        fig_l.update_traces(line=dict(width=2.2, shape="spline"))
        style_plotly(fig_l, height=220, y_title="Lux" if y_col == "estimated_lux" else "ADC")
        st.plotly_chart(fig_l, width="stretch")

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
                "Loud" if loud else "Quiet",
                "red" if loud else "green", ts_str,
                provenance_pill(mode, "ESTIMATED" if pd.notna(curr["estimated_db"]) else "MEASURED"),
                snd_sub,
            ),
            unsafe_allow_html=True,
        )
        y_col_s = "estimated_db" if df["estimated_db"].notna().any() else "sound_raw"
        fig_s = px.line(df, x="recorded_at", y=y_col_s, color_discrete_sequence=["#5856D6"])
        fig_s.update_traces(line=dict(width=2.2, shape="spline"))
        style_plotly(fig_s, height=220, y_title="Est. dB" if y_col_s == "estimated_db" else "ADC")
        st.plotly_chart(fig_s, width="stretch")


# ==============================================================================
# 3. Classroom Occupancy
# ==============================================================================

def render_occupancy(mode: str, classroom_code: str) -> None:
    page_header("Classroom Occupancy", "PIR motion presence detection and configurable inactivity timeout history")
    occ = api_get("/api/v1/occupancy", {"classroom_code": classroom_code, "mode": mode})
    readings_resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 120})

    st.info(occ["note"])

    status = occ["current_status"]
    tone = "green" if status == "ACTIVE" else ("amber" if status == "INACTIVE" else "slate")
    last_motion = _fmt_ts(occ["last_motion_at"])
    timeout_min = round(occ["timeout_sec"] / 60.0, 1)

    c1, c2, c3 = st.columns(3)
    with c1:
        kpi_card("Occupancy State", status, "Derived from PIR motion + timeout", status_pill(status, tone))
    with c2:
        kpi_card("Last Motion Detected", last_motion, "Latest PIR HIGH trigger timestamp", provenance_pill(mode, "MEASURED"))
    with c3:
        kpi_card("Inactivity Timeout", f"{occ['timeout_sec']} s ({timeout_min} min)", "ACTIVE → INACTIVE when idle", status_pill("Configurable", "violet"))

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
                line=dict(color="#28CD41", width=2.2),
                fillcolor="rgba(40, 205, 65, 0.12)",
                name="Occupancy (1=ACTIVE, 0=INACTIVE)",
            )
        )
        style_plotly(fig, height=260, y_title="State")
        fig.update_yaxes(tickvals=[0, 1], ticktext=["INACTIVE", "ACTIVE"])
        st.plotly_chart(fig, width="stretch")

    history = occ.get("history", [])
    if history:
        st.markdown("#### Occupancy Session History")
        st.dataframe(pd.DataFrame(history), width="stretch", hide_index=True)
    else:
        st.info("No occupancy state transitions recorded yet.")


# ==============================================================================
# 4. Energy Analytics (+ Energy Efficiency Index & Energy Waste Detection)
# ==============================================================================

def render_energy(mode: str, classroom_code: str) -> None:
    page_header("Energy Analytics & Waste Detection", "Measured electrical draw, documented Energy Efficiency Index, and idle waste intelligence")
    energy = api_get("/api/v1/energy", {"classroom_code": classroom_code, "mode": mode, "limit": 300})
    waste_resp = api_get("/api/v1/energy/waste", {"classroom_code": classroom_code, "mode": mode})
    eff = api_get("/api/v1/energy/efficiency", {"classroom_code": classroom_code, "mode": mode})

    latest = energy["latest"]
    waste = waste_resp["classroom"]
    cur = waste["currency"]

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        val = f"{latest['current_a']:.3f} A" if latest["current_a"] is not None else "—"
        kpi_card("Measured Current", val, f"Voltage: {energy['nominal_voltage_v']:.1f} V ({energy['supply_type']})", provenance_pill(mode, "MEASURED"))
    with c2:
        p_val = f"{latest['power_w']:.2f} W" if latest["power_w"] is not None else "—"
        kpi_card("Calculated Power", p_val, f"Today: {energy['today_kwh']:.5f} kWh · 7d: {energy['last_7d_kwh']:.5f} kWh", provenance_pill(mode, "CALCULATED"))
    with c3:
        eff_s = f"{eff['score']} / 100" if eff["score"] is not None else "—"
        kpi_card(
            "Energy Efficiency Index",
            eff_s,
            f"Grade {eff['grade']} ({eff['status']}) — Separate from Comfort Score",
            status_pill(f"Grade {eff['grade']}", "green" if eff["grade"] in ("A", "B") else ("amber" if eff["grade"] == "C" else "red")),
        )
    with c4:
        cost_txt = (
            f"Est. Wasted: {cur}{waste['estimated_waste_cost']:.2f} (30d proj: {cur}{waste['projected_30d_savings']:.2f})"
            if waste["financial_savings_available"]
            else f"Share: {waste['waste_share_pct']}% · Tariff: {cur}{waste['tariff_per_kwh']:.2f}/kWh"
        )
        kpi_card(
            "Wasted Idle Energy",
            f"{waste['wasted_kwh']:.5f} kWh",
            cost_txt,
            status_pill("Wasting Now" if waste["currently_wasting"] else "Idle Controlled", "red" if waste["currently_wasting"] else "green"),
        )

    st.caption(f"**Energy Efficiency Index Formula:** {eff['formula']}")

    # Energy Waste Rules Panel
    findings = waste.get("findings", [])
    if findings:
        st.markdown("#### Energy Waste Rules Triggered")
        for f in findings:
            st.warning(
                f"**[{f['rule_code']}]** {f['reason']}  \n"
                f"Detected: `{_fmt_ts(f.get('detected_at'))}` · "
                f"**Recommended Action:** {f['recommended_action']}"
            )
    else:
        st.success("No idle, nighttime, or repeated energy wastage patterns currently triggered.")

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
            mode="lines", name="Power (W)", line=dict(color="#007AFF", width=2.2, shape="spline"),
            fill="tozeroy", fillcolor="rgba(0, 122, 255, 0.08)",
        )
    )
    anoms = df[df["is_anomaly"] == True]
    if not anoms.empty:
        fig.add_trace(
            go.Scatter(
                x=anoms["recorded_at"], y=anoms["power_w"],
                mode="markers", name="AI Anomaly",
                marker=dict(color="#FF3B30", size=10, symbol="diamond"),
            )
        )
    style_plotly(fig, height=310, y_title="Power (W)")
    st.plotly_chart(fig, width="stretch")

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### Occupancy vs Energy Consumption")
        occ_summary = df.groupby("is_occupied")["energy_kwh_interval"].sum().reset_index()
        occ_summary["State"] = occ_summary["is_occupied"].map({True: "Occupied (ACTIVE)", False: "Unoccupied (INACTIVE)"})
        fig_bar = px.bar(
            occ_summary, x="State", y="energy_kwh_interval",
            color="State", color_discrete_map={"Occupied (ACTIVE)": "#34C759", "Unoccupied (INACTIVE)": "#FF9500"},
        )
        style_plotly(fig_bar, height=250, y_title="Energy (kWh)")
        st.plotly_chart(fig_bar, width="stretch")

    with col_b:
        st.markdown("#### Daily Energy Summary (kWh)")
        df["date"] = df["recorded_at"].dt.date.astype(str)
        daily = df.groupby("date")["energy_kwh_interval"].sum().reset_index()
        fig_d = px.bar(daily, x="date", y="energy_kwh_interval", color_discrete_sequence=["#5856D6"])
        style_plotly(fig_d, height=250, y_title="kWh")
        st.plotly_chart(fig_d, width="stretch")

    if waste.get("recent_waste_windows"):
        st.markdown("#### Recent Unoccupied Waste Intervals")
        st.dataframe(pd.DataFrame(waste["recent_waste_windows"]), width="stretch", hide_index=True)


# ==============================================================================
# 5. AI Anomaly Detection
# ==============================================================================

def render_anomalies(mode: str, classroom_code: str) -> None:
    page_header("AI Anomaly Detection", "Scikit-learn Isolation Forest multivariate power anomaly analysis & score distribution")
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
            "Active" if ready else "Collecting Data",
            f"Valid samples: {samples} / {min_req} required",
            status_pill("Ready" if ready else "Warmup", "green" if ready else "amber"),
        )
    with c2:
        kpi_card("Algorithm", "Isolation Forest", "Features: Power, Current, Occupied, Hour, Rolling Mean, Delta", status_pill("Scikit-learn", "violet"))
    with c3:
        kpi_card("Anomalies Flagged", str(len(anomalies)), "Abnormal consumption intervals", status_pill("Alert" if anomalies else "Clean", "red" if anomalies else "green"))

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

        col_p, col_s = st.columns(2)
        with col_p:
            st.markdown("#### Normal vs Abnormal Power (W)")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=normal_df["recorded_at"], y=normal_df["power_w"], mode="markers+lines", name="Normal", line=dict(color="#007AFF", width=1.8), marker=dict(color="#007AFF", size=5)))
            if not anom_df.empty:
                fig.add_trace(go.Scatter(x=anom_df["recorded_at"], y=anom_df["power_w"], mode="markers", name="Anomaly", marker=dict(color="#FF3B30", size=11, symbol="x"), text=anom_df["anomaly_reason"]))
            style_plotly(fig, height=300, y_title="Power (W)")
            st.plotly_chart(fig, width="stretch")

        with col_s:
            st.markdown("#### Isolation Forest Decision Score (< 0 = Anomaly)")
            scored = df[df["anomaly_score"].notna()]
            if not scored.empty:
                fig_sc = px.scatter(
                    scored, x="recorded_at", y="anomaly_score", color="ai_status",
                    color_discrete_map={"NORMAL": "#34C759", "ANOMALY": "#FF3B30"},
                )
                fig_sc.add_hline(y=0.0, line_dash="dash", line_color="#FF3B30")
                style_plotly(fig_sc, height=300, y_title="Decision Score")
                st.plotly_chart(fig_sc, width="stretch")

    if anomalies:
        st.markdown("#### Detected Anomaly Log")
        st.dataframe(pd.DataFrame(anomalies), width="stretch", hide_index=True)
    elif ready:
        st.info("No anomalies detected in the current dataset.")


# ==============================================================================
# 6. Comfort Analysis
# ==============================================================================

def render_comfort(mode: str, classroom_code: str) -> None:
    page_header("Classroom Comfort Analysis", "Indicative comfort score, parameter contributions, and Temperature–Humidity correlation")
    comfort = api_get("/api/v1/comfort", {"classroom_code": classroom_code, "mode": mode})
    readings_resp = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": mode, "limit": 120})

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
                    "bar": {"color": "#007AFF"},
                    "steps": [
                        {"range": [0, 50], "color": "rgba(255,59,48,0.14)"},
                        {"range": [50, 70], "color": "rgba(255,149,0,0.14)"},
                        {"range": [70, 85], "color": "rgba(0,122,255,0.14)"},
                        {"range": [85, 100], "color": "rgba(52,199,89,0.16)"},
                    ],
                },
            )
        )
        style_plotly(fig_g, height=280)
        st.plotly_chart(fig_g, width="stretch")

    with col_bars:
        kpi_card(
            "Comfort Status",
            f"{score:.1f} / 100" if score is not None else "Unavailable",
            f"Recorded at: {_fmt_ts(comfort.get('recorded_at'))}",
            provenance_pill(mode, "ESTIMATED") + " " + status_pill(status, tone),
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
            range_x=[0, 100], color="Score", color_continuous_scale=["#FF3B30", "#FF9500", "#34C759"],
        )
        style_plotly(fig_b, height=200, y_title="")
        fig_b.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_b, width="stretch")

    readings = readings_resp.get("readings", [])
    if readings:
        df = pd.DataFrame(readings)
        df["recorded_at"] = pd.to_datetime(df["recorded_at"])
        col_c1, col_c2 = st.columns(2)
        with col_c1:
            st.markdown("#### Comfort Score Trend")
            fig_ct = px.line(df, x="recorded_at", y="comfort_score", color_discrete_sequence=["#007AFF"])
            fig_ct.update_traces(line=dict(width=2.2, shape="spline"))
            style_plotly(fig_ct, height=250, y_title="Comfort (0–100)")
            st.plotly_chart(fig_ct, width="stretch")
        with col_c2:
            st.markdown("#### Temperature & Humidity Correlation")
            valid_th = df[df["temperature_c"].notna() & df["humidity_pct"].notna()]
            if not valid_th.empty:
                fig_corr = px.scatter(
                    valid_th, x="temperature_c", y="humidity_pct",
                    color="comfort_score", color_continuous_scale=["#FF3B30", "#FF9500", "#34C759"],
                    hover_data=["recorded_at"],
                )
                style_plotly(fig_corr, height=250, y_title="Humidity (%)")
                fig_corr.update_xaxes(title_text="Temperature (°C)")
                st.plotly_chart(fig_corr, width="stretch")

    st.markdown("#### Improvement Suggestions")
    for sug in comfort.get("suggestions", []):
        st.markdown(f"- {sug}")
