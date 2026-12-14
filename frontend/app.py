"""Main Streamlit Dashboard Entry Point — SMART CLASSROOM INTELLIGENCE."""

import time
import streamlit as st

from frontend.api_client import BackendAPIError, api_get
from frontend.pages_core import (
    render_anomalies,
    render_comfort,
    render_dashboard,
    render_energy,
    render_live_monitoring,
    render_occupancy,
)
from frontend.pages_fleet import render_ai_assistant, render_fleet
from frontend.pages_ops import (
    render_alerts,
    render_hardware,
    render_recommendations,
    render_reports,
    render_settings,
)
from frontend.styles import inject_theme, render_mode_banner, status_pill


st.set_page_config(
    page_title="SMART CLASSROOM INTELLIGENCE",
    page_icon="🏫",
    layout="wide",
    initial_sidebar_state="expanded",
)

NAV_ITEMS = [
    "Dashboard",
    "Classroom Fleet",
    "Live Monitoring",
    "Classroom Occupancy",
    "Energy Analytics",
    "AI Anomaly Detection",
    "Comfort Analysis",
    "AI Assistant",
    "Smart Recommendations",
    "Alerts & Notifications",
    "Historical Reports",
    "Hardware Status",
    "System Settings",
]


def main() -> None:
    try:
        health = api_get("/api/v1/health")
        mode = health.get("active_mode", "DEMO")
        summary = api_get("/api/v1/summary", {"mode": mode})
        exec_info = api_get("/api/v1/executive", {"mode": mode})
        settings_info = api_get("/api/v1/settings")
    except BackendAPIError as exc:
        inject_theme("Apple Light")
        st.error(
            f"**Cannot connect to Python FastAPI Backend** (`{exc}`).\n\n"
            "Start the backend server first:\n"
            "```powershell\nuvicorn backend.api:app --host 0.0.0.0 --port 8000\n```"
        )
        return

    theme_name = settings_info.get("system_settings", {}).get("ui_theme", "Apple Light")
    inject_theme(theme_name)

    classrooms = [c["classroom_code"] for c in summary.get("classrooms", [])] or ["CR-101"]

    with st.sidebar:
        st.markdown(
            """
            <div style="padding: 4px 0 8px 0;">
                <div style="font-size:1.05rem;font-weight:700;letter-spacing:-0.02em;">
                    SMART CLASSROOM INTELLIGENCE
                </div>
                <div style="font-size:0.78rem;opacity:0.72;">
                    Intelligence for Better Learning Environments.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        mode_tone = "green" if mode == "LIVE" else "amber"
        st.markdown(
            f'<div style="margin-bottom:10px;">{status_pill(mode + " MODE", mode_tone)}</div>',
            unsafe_allow_html=True,
        )

        selected_classroom = st.selectbox("Classroom Selector", classrooms, index=0)
        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
        selected_page = st.radio("Navigation", NAV_ITEMS, index=0, label_visibility="collapsed")

        st.markdown("---")
        unread = summary.get("unread_alerts_count", 0)
        crit = exec_info.get("critical_alerts_count", 0)
        if unread > 0:
            st.warning(f"🔔 {unread} unread alert(s) ({crit} critical)")

        auto_refresh = st.checkbox("Auto-refresh (5s)", value=False)
        if st.button("Refresh", width="stretch"):
            st.rerun()

    if "last_toasted_unread" not in st.session_state:
        st.session_state["last_toasted_unread"] = 0
    unread_now = summary.get("unread_alerts_count", 0)
    if unread_now > st.session_state["last_toasted_unread"]:
        st.toast(f"New classroom alert ({unread_now} unread)")
    st.session_state["last_toasted_unread"] = unread_now

    render_mode_banner(
        mode=mode,
        esp32_status=summary.get("esp32_connection_status", "NEVER_CONNECTED"),
        last_seen=summary.get("esp32_last_seen_at"),
        unread_alerts=unread_now,
        critical_alerts=exec_info.get("critical_alerts_count", 0),
    )

    try:
        if selected_page == "Dashboard":
            render_dashboard(mode, selected_classroom)
        elif selected_page == "Classroom Fleet":
            render_fleet(mode)
        elif selected_page == "Live Monitoring":
            render_live_monitoring(mode, selected_classroom)
        elif selected_page == "Classroom Occupancy":
            render_occupancy(mode, selected_classroom)
        elif selected_page == "Energy Analytics":
            render_energy(mode, selected_classroom)
        elif selected_page == "AI Anomaly Detection":
            render_anomalies(mode, selected_classroom)
        elif selected_page == "Comfort Analysis":
            render_comfort(mode, selected_classroom)
        elif selected_page == "AI Assistant":
            render_ai_assistant(mode, selected_classroom)
        elif selected_page == "Smart Recommendations":
            render_recommendations(mode, selected_classroom)
        elif selected_page == "Alerts & Notifications":
            render_alerts(mode)
        elif selected_page == "Historical Reports":
            render_reports(mode, selected_classroom)
        elif selected_page == "Hardware Status":
            render_hardware(mode)
        elif selected_page == "System Settings":
            render_settings(mode, selected_classroom)
    except BackendAPIError as exc:
        st.error(f"Backend API communication error: {exc}")

    if auto_refresh:
        time.sleep(5)
        st.rerun()


if __name__ == "__main__":
    main()
