"""Clean Minimal Apple / Linear Inspired Light UI Theme (Graph-Free Easy UX)."""

import streamlit as st


MINIMAL_LIGHT_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

html, body, [class*="css"] {
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
    color: #111827;
}

.stApp {
    background-color: #F7F8FA;
}

.block-container {
    padding-top: 1.4rem;
    padding-bottom: 2.2rem;
    max-width: 1180px;
}

[data-testid="stSidebar"] {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}

[data-testid="stSidebar"] .stRadio label {
    border-radius: 8px;
    padding: 5px 8px;
}

[data-testid="stSidebar"] .stRadio label:hover {
    background-color: #F1F5F9;
}

.sc-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 15px 17px;
    margin-bottom: 10px;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.sc-card-label {
    font-size: 0.78rem;
    font-weight: 600;
    color: #64748B;
}

.sc-card-value {
    font-size: 1.6rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: #111827;
    margin-top: 4px;
    line-height: 1.2;
    font-variant-numeric: tabular-nums;
}

.sc-card-sub {
    font-size: 0.80rem;
    color: #64748B;
    margin-top: 5px;
    line-height: 1.45;
}

.page-title {
    font-size: 1.45rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: #111827;
    margin: 0 0 2px 0;
}

.page-sub {
    font-size: 0.88rem;
    color: #64748B;
    margin: 0 0 14px 0;
}

.sc-pill {
    display: inline-block;
    padding: 2px 9px;
    border-radius: 999px;
    font-size: 0.70rem;
    font-weight: 600;
    letter-spacing: 0.02em;
    text-transform: uppercase;
}

.pill-green  { background: #DCFCE7; color: #16A34A; }
.pill-amber  { background: #FEF3C7; color: #D97706; }
.pill-red    { background: #FEE2E2; color: #DC2626; }
.pill-blue   { background: #DBEAFE; color: #2563EB; }
.pill-slate  { background: #F1F5F9; color: #64748B; }

.mode-bar {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 9px 14px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
}
.mode-bar-live { border-left: 4px solid #16A34A; }
.mode-bar-demo { border-left: 4px solid #D97706; }

.stButton > button {
    border-radius: 8px;
    font-weight: 500;
    border: 1px solid #E2E8F0;
}
.stButton > button[kind="primary"] {
    background-color: #2563EB;
    border: none;
    color: #FFFFFF;
}

.mono {
    font-family: 'JetBrains Mono', ui-monospace, monospace;
}
</style>
"""


def inject_theme() -> None:
    """Apply clean minimal light styling."""
    st.markdown(MINIMAL_LIGHT_CSS, unsafe_allow_html=True)


def status_pill(text: str, tone: str = "slate") -> str:
    """Return a clean status pill."""
    return f'<span class="sc-pill pill-{tone}">{text}</span>'


def page_header(title: str, subtitle: str) -> None:
    """Render clean page title and subtitle."""
    st.markdown(
        f'<h2 class="page-title">{title}</h2><p class="page-sub">{subtitle}</p>',
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: str, sub: str = "", badge_html: str = "") -> None:
    """Render a compact white metric card."""
    st.markdown(
        f"""
        <div class="sc-card">
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <span class="sc-card-label">{label}</span>
                {badge_html}
            </div>
            <div class="sc-card-value">{value}</div>
            <div class="sc-card-sub">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_mode_banner(mode: str, esp32_status: str, last_seen: str | None) -> None:
    """Display clear LIVE MODE vs DEMO MODE status bar."""
    last_txt = last_seen.replace("T", " ")[:19] + " UTC" if last_seen else "No transmission yet"
    if mode == "LIVE":
        conn_tone = "green" if esp32_status == "ONLINE" else ("red" if esp32_status == "OFFLINE" else "slate")
        st.markdown(
            f"""
            <div class="mode-bar mode-bar-live">
                <div>
                    {status_pill("LIVE MODE", "green")}
                    <span style="margin-left:8px;font-size:0.86rem;color:#111827;font-weight:500;">
                        Showing real ESP32 hardware &amp; live camera readings
                    </span>
                </div>
                <div style="font-size:0.8rem;color:#64748B;">
                    ESP32: {status_pill(esp32_status, conn_tone)}
                    <span style="margin-left:8px;">Last received: <span class="mono">{last_txt}</span></span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    elif mode == "DEMO":
        st.markdown(
            f"""
            <div class="mode-bar mode-bar-demo">
                <div>
                    {status_pill("DEMO MODE", "amber")}
                    <span style="margin-left:8px;font-size:0.86rem;color:#111827;font-weight:500;">
                        Showing isolated sample telemetry for testing &amp; demonstration
                    </span>
                </div>
                <div style="font-size:0.8rem;color:#64748B;">
                    Switch to <b>LIVE</b> in Settings when hardware is connected
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
            <div class="mode-bar">
                <div>
                    {status_pill("SYNCING", "slate")}
                    <span style="margin-left:8px;font-size:0.86rem;color:#111827;font-weight:500;">
                        Reconnecting to backend...
                    </span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
