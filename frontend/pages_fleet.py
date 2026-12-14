"""Streamlit Views for Multi-Classroom Fleet Management & AI Classroom Assistant."""

import pandas as pd
import streamlit as st

from frontend.api_client import BackendAPIError, api_delete, api_get, api_post
from frontend.styles import intelligent_status_pill, kpi_card, page_header, status_pill


# ==============================================================================
# Multi-Classroom Fleet Management
# ==============================================================================

def render_fleet(mode: str) -> None:
    page_header(
        "Multi-Classroom Fleet Management",
        "Campus-wide classroom status, 1-to-1 ESP32 device assignments, search, and node provisioning",
    )

    with st.spinner("Loading classroom fleet..."):
        exec_data = api_get("/api/v1/executive", {"mode": mode})
        fleet = exec_data.get("fleet", [])

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card("Monitored Classrooms", str(exec_data["total_classrooms"]), f"Utilization: {exec_data['utilization_pct']}%")
    with c2:
        green_cnt = sum(1 for r in fleet if r["status_color"] == "GREEN")
        kpi_card("Normal (GREEN)", str(green_cnt), "Operating within thresholds", status_pill("Healthy", "green"))
    with c3:
        attn_cnt = sum(1 for r in fleet if r["status_color"] in ("YELLOW", "RED"))
        kpi_card("Needs Attention", str(attn_cnt), "YELLOW or RED status", status_pill("Review", "amber" if attn_cnt else "green"))
    with c4:
        kpi_card(
            "Hardware Nodes (LIVE)",
            f"{exec_data['active_hardware_devices']} / {exec_data['total_hardware_devices']}",
            "1 ESP32 device per classroom",
            status_pill("Dedicated", "blue"),
        )

    if mode == "DEMO":
        if st.button("Seed Multi-Classroom Demo Campus (CR-101, CR-102, LAB-201)", type="primary"):
            with st.spinner("Seeding multi-classroom campus scenarios..."):
                res = api_post("/api/v1/demo/seed-fleet")
            st.success(f"Multi-classroom demo fleet ready ({res['seeded_points']} new baseline points).")
            st.rerun()

    # Search & Status Filter
    col_s, col_f = st.columns([2, 1])
    with col_s:
        search_q = st.text_input("Search classrooms", placeholder="Filter by code, name, building, or ESP32 ID...")
    with col_f:
        status_filter = st.selectbox("Filter by Intelligent Status", ["ALL", "GREEN", "YELLOW", "RED", "GRAY"])

    filtered = []
    for row in fleet:
        if status_filter != "ALL" and row["status_color"] != status_filter:
            continue
        blob = f"{row['classroom_code']} {row['classroom_name']} {row['building']} {row['device_id']}".lower()
        if search_q.strip().lower() not in blob:
            continue
        filtered.append(row)

    st.markdown("#### Campus Fleet Directory")
    if not filtered:
        st.info("No classrooms match the current search/filter criteria.")
    else:
        for r in filtered:
            badge = intelligent_status_pill(r["status_color"], r["status_label"])
            occ_pill = status_pill(r["occupancy_status"], "green" if r["occupancy_status"] == "ACTIVE" else "slate")
            cmf = f"{r['comfort_score']:.1f}/100" if r["comfort_score"] is not None else "—"
            eff = f"{r['efficiency_score']:.1f}/100" if r["efficiency_score"] is not None else "—"
            pwr = f"{r['power_w']:.2f} W" if r["power_w"] is not None else "—"
            reasons = "; ".join(r["status_reasons"])
            st.markdown(
                f"""
                <div class="sc-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                        <div>
                            <b style="font-size:1.05rem;">{r['classroom_code']} — {r['classroom_name']}</b>
                            <span style="margin-left:8px;font-size:0.82rem;opacity:0.75;">{r['building']} · {r['floor']}</span>
                        </div>
                        <div>{badge} {occ_pill}</div>
                    </div>
                    <div class="sc-card-sub">
                        ESP32: <span class="mono">{r['device_id']}</span> ({r['device_status']}) ·
                        Comfort: <b>{cmf}</b> · Efficiency: <b>{eff}</b> ·
                        Power: <b>{pwr}</b> · Wasted: <b>{r['wasted_kwh']:.5f} kWh</b> ·
                        Alerts: <b>{r['open_alerts']}</b><br/>
                        <i>{reasons}</i>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("---")
    col_add, col_del = st.columns([1.6, 1.0])
    with col_add:
        st.markdown("#### Register New Classroom & Dedicated ESP32 Node")
        with st.form("add_classroom_form"):
            a1, a2 = st.columns(2)
            with a1:
                new_code = st.text_input("Classroom Code*", placeholder="e.g. CR-103")
                new_name = st.text_input("Classroom Name*", placeholder="e.g. Robotics Lab 103")
                new_bldg = st.text_input("Building", value="Engineering Block A")
                new_floor = st.text_input("Floor", value="2nd Floor")
            with a2:
                new_cap = st.number_input("Capacity", 1, 1000, 60)
                new_dev = st.text_input("Dedicated ESP32 Device ID", placeholder="Auto: ESP32-<CODE>-01")
                new_volt = st.number_input("Nominal Supply Voltage (V)", 0.0, 500.0, 12.0, step=0.5)
                new_sensor = st.selectbox(
                    "Current Sensor Model",
                    ["ACS712_5A", "ACS712_20A", "ACS712_30A", "SCT013_30A", "INA219_DC", "UNCONFIGURED"],
                )
            if st.form_submit_button("Create Classroom & Register ESP32", type="primary"):
                if not new_code.strip() or not new_name.strip():
                    st.error("Classroom Code and Name are required.")
                else:
                    try:
                        res = api_post(
                            "/api/v1/classrooms",
                            {
                                "code": new_code.strip().upper(),
                                "name": new_name.strip(),
                                "building": new_bldg.strip(),
                                "floor": new_floor.strip(),
                                "capacity": int(new_cap),
                                "nominal_voltage_v": float(new_volt),
                                "device_id": new_dev.strip() or None,
                                "current_sensor_model": new_sensor,
                            },
                        )
                        st.success(f"Created {res['classroom_code']} bound to `{res['device_id']}`.")
                        st.rerun()
                    except BackendAPIError as exc:
                        st.error(f"Could not create classroom: {exc}")

    with col_del:
        st.markdown("#### Remove Classroom")
        codes = [r["classroom_code"] for r in fleet]
        if len(codes) <= 1:
            st.caption("At least one monitored classroom must remain.")
        else:
            del_code = st.selectbox("Select Classroom to Remove", codes)
            confirm_del = st.checkbox(f"Confirm permanent deletion of {del_code} and its telemetry")
            if st.button("Delete Classroom", disabled=not confirm_del, width="stretch"):
                api_delete(f"/api/v1/classrooms/{del_code}")
                st.warning(f"Deleted classroom {del_code}.")
                st.rerun()


# ==============================================================================
# AI Assistant — Classroom Intelligence
# ==============================================================================

QUICK_PROMPTS = [
    "What is the current classroom condition?",
    "Why is the comfort score low?",
    "Which classroom consumes the most energy?",
    "Are there any unusual energy patterns?",
    "Which classrooms need attention?",
    "What are today's recommendations?",
]


def render_ai_assistant(mode: str, classroom_code: str) -> None:
    page_header(
        "AI Assistant — Classroom Intelligence",
        f"Deterministic, database-backed assistant inspecting real records for {classroom_code} ({mode} mode)",
    )
    st.caption(
        "Every answer is computed directly from live database readings, occupancy records, "
        "energy waste rules, and Scikit-learn Isolation Forest outputs—no readings are invented."
    )

    if "assistant_history" not in st.session_state:
        st.session_state["assistant_history"] = [
            {
                "role": "assistant",
                "content": (
                    f"Hello! I am inspecting **{classroom_code}** in **{mode}** mode. "
                    "Click a quick question below or ask anything about classroom comfort, energy waste, anomalies, or hardware."
                ),
            }
        ]

    # Quick-prompt buttons
    cols = st.columns(3)
    selected_prompt = None
    for idx, q in enumerate(QUICK_PROMPTS):
        with cols[idx % 3]:
            if st.button(q, key=f"quick_q_{idx}", width="stretch"):
                selected_prompt = q

    user_input = st.chat_input("Ask about classroom conditions, energy waste, anomalies, or recommendations...")
    prompt_to_send = selected_prompt or user_input

    if prompt_to_send:
        st.session_state["assistant_history"].append({"role": "user", "content": prompt_to_send})
        with st.spinner("Querying classroom intelligence..."):
            resp = api_post(
                "/api/v1/assistant/ask",
                {"question": prompt_to_send, "classroom_code": classroom_code, "mode": mode},
            )
        cite_str = " · ".join(resp.get("citations", []))
        reply = resp["answer"] + (f"\n\n*Sources: {cite_str}*" if cite_str else "")
        st.session_state["assistant_history"].append({"role": "assistant", "content": reply})

    for msg in st.session_state["assistant_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
