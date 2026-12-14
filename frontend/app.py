"""Main Streamlit Dashboard Entry Point — Clean 9-Page Navigation."""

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
from frontend.pages_ops import (
    render_hardware,
    render_recommendations,
    render_settings,
)
from frontend.styles import inject_theme, render_mode_banner, status_pill


st.set_page_config(
    page_title="Smart Classroom Monitor",
    page_icon="🏫",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_theme()

NAV_ITEMS = [
    "Dashboard",
    "Live Monitoring",
    "Occupancy",
    "Energy Monitoring",
    "Comfort Analysis",
    "AI Anomaly Detection",
    "Smart Recommendations",
    "Hardware Connection",
    "System Settings",
]


def main() -> None:
    try:
        health = api_get("/api/v1/health")
        mode = health.get("active_mode", "DEMO")
        summary = api_get("/api/v1/summary", {"mode": mode})
    except BackendAPIError as exc:
        st.error(
            f"**Cannot connect to Python FastAPI Backend** (`{exc}`).\n\n"
            "Start the backend server:\n"
            "```powershell\npython -m uvicorn backend.api:app --host 0.0.0.0 --port 8000\n```"
        )
        return

    classrooms = [c["classroom_code"] for c in summary.get("classrooms", [])] or ["CR-101"]

    with st.sidebar:
        st.markdown(
            """
            <div style="padding: 4px 0 6px 0;">
                <div style="font-size:1.05rem;font-weight:700;color:#111827;">
                    Smart Classroom
                </div>
                <div style="font-size:0.78rem;color:#64748B;">
                    Comfort & Energy Optimization
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        mode_tone = "green" if mode == "LIVE" else "amber"
        st.markdown(
            f'<div style="margin-bottom:8px;">{status_pill(mode + " MODE", mode_tone)}</div>',
            unsafe_allow_html=True,
        )

        selected_classroom = st.selectbox("Classroom", classrooms, index=0)
        selected_page = st.radio("Navigation", NAV_ITEMS, index=0, label_visibility="collapsed")

        st.markdown("---")
        unread = summary.get("unread_alerts_count", 0)
        if unread > 0:
            st.warning(f"{unread} unread alert(s)")

        auto_refresh = st.checkbox("Auto-refresh (2s)", value=(mode == "LIVE"))
        if st.button("Refresh", width="stretch"):
            st.rerun()

    render_mode_banner(
        mode=mode,
        esp32_status=summary.get("esp32_connection_status", "NEVER_CONNECTED"),
        last_seen=summary.get("esp32_last_seen_at"),
    )

    try:
        if selected_page == "Dashboard":
            render_dashboard(mode, selected_classroom)
        elif selected_page == "Live Monitoring":
            render_live_monitoring(mode, selected_classroom)
        elif selected_page == "Occupancy":
            render_occupancy(mode, selected_classroom)
        elif selected_page == "Energy Monitoring":
            render_energy(mode, selected_classroom)
        elif selected_page == "Comfort Analysis":
            render_comfort(mode, selected_classroom)
        elif selected_page == "AI Anomaly Detection":
            render_anomalies(mode, selected_classroom)
        elif selected_page == "Smart Recommendations":
            render_recommendations(mode, selected_classroom)
        elif selected_page == "Hardware Connection":
            render_hardware(mode, selected_classroom)
        elif selected_page == "System Settings":
            render_settings(mode, selected_classroom)
    except BackendAPIError as exc:
        st.error(f"Backend API communication error: {exc}")

    if auto_refresh:
        time.sleep(2)
        st.rerun()


if __name__ == "__main__":
    main()
