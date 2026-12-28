"""Main Streamlit Dashboard Entry Point — Clean 4-Slot Navigation (Zero Iframe Reload)."""

import streamlit as st

from frontend.api_client import BackendAPIError, api_get
from frontend.pages_core import render_dashboard, render_occupancy
from frontend.pages_ops import render_hardware, render_settings
from frontend.styles import inject_theme, render_mode_banner, status_pill


st.set_page_config(
    page_title="Smart Classroom Monitor",
    page_icon="🏫",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_theme()

NAV_ITEMS = [
    "Live Dashboard",
    "Presence & Camera",
    "Hardware & USB",
    "Settings",
]


def main() -> None:
    try:
        health = api_get("/api/v1/health")
        raw_mode = health.get("active_mode")
        if raw_mode in ("LIVE", "DEMO"):
            st.session_state["last_known_mode"] = raw_mode
        mode = st.session_state.get("last_known_mode", "DEMO")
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
                    Live Comfort &amp; Energy Monitor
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

        auto_refresh = st.checkbox("Auto-refresh Dashboard (3s)", value=(mode == "LIVE"))
        if st.button("Refresh", width="stretch"):
            st.rerun()

    # Only Live Dashboard runs inside an auto-refresh fragment so interactive
    # USB Serial and Live Camera iframes never reload or disconnect!
    if selected_page == "Live Dashboard":
        poll_interval = 3 if auto_refresh else None

        @st.fragment(run_every=poll_interval)
        def _render_live_dashboard() -> None:
            try:
                snap = api_get("/api/v1/live-snapshot", {"classroom_code": selected_classroom})
                curr_mode = snap.get("active_mode")
                if curr_mode in ("LIVE", "DEMO"):
                    st.session_state["last_known_mode"] = curr_mode
                else:
                    curr_mode = st.session_state.get("last_known_mode", mode)
                curr_summary = snap.get("summary", summary)
                render_mode_banner(
                    mode=curr_mode,
                    esp32_status=curr_summary.get("esp32_connection_status", "NEVER_CONNECTED"),
                    last_seen=curr_summary.get("esp32_last_seen_at"),
                )
                render_dashboard(curr_mode, selected_classroom, snap=snap)
            except BackendAPIError as exc:
                st.error(f"Backend API communication error: {exc}")

        _render_live_dashboard()
    else:
        render_mode_banner(
            mode=mode,
            esp32_status=summary.get("esp32_connection_status", "NEVER_CONNECTED"),
            last_seen=summary.get("esp32_last_seen_at"),
        )
        if selected_page == "Presence & Camera":
            render_occupancy(mode, selected_classroom)
        elif selected_page == "Hardware & USB":
            render_hardware(mode, selected_classroom)
        elif selected_page == "Settings":
            render_settings(mode, selected_classroom)


if __name__ == "__main__":
    main()
