"""Apple iOS / macOS Clean Plain-Effect UI Theme & Components."""

import plotly.graph_objects as go
import streamlit as st


IOS_APPLE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

:root {
    --ios-bg: #F5F5F7;
    --ios-surface: #FFFFFF;
    --ios-sidebar: #FBFBFC;
    --ios-border: rgba(0, 0, 0, 0.07);
    --ios-text: #1D1D1F;
    --ios-muted: #6E6E73;
    --ios-subtle: #8E8E93;
    --ios-blue: #007AFF;
    --ios-green: #28CD41;
    --ios-orange: #FF9500;
    --ios-red: #FF3B30;
    --ios-indigo: #5856D6;
}

html, body, [class*="css"] {
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Inter", "Segoe UI", sans-serif;
    color: var(--ios-text);
    -webkit-font-smoothing: antialiased;
}

.stApp {
    background-color: #F5F5F7;
}

.block-container {
    padding-top: 1.6rem;
    padding-bottom: 2.5rem;
    max-width: 1280px;
}

/* Clean Apple Sidebar */
[data-testid="stSidebar"] {
    background-color: #FBFBFC;
    border-right: 1px solid #E5E5EA;
}

[data-testid="stSidebar"] .stRadio > div {
    gap: 4px;
}

[data-testid="stSidebar"] .stRadio label {
    border-radius: 10px;
    padding: 6px 10px;
    transition: background-color 0.15s ease;
}

[data-testid="stSidebar"] .stRadio label:hover {
    background-color: rgba(0, 122, 255, 0.07);
}

/* Crisp Apple Plain Elevated Cards */
.sc-card {
    background: #FFFFFF;
    border: 1px solid rgba(0, 0, 0, 0.06);
    border-radius: 18px;
    padding: 18px 20px;
    margin-bottom: 14px;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03), 0 6px 16px rgba(0, 0, 0, 0.03);
    transition: box-shadow 0.18s ease, transform 0.18s ease;
}

.sc-card:hover {
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.05), 0 10px 24px rgba(0, 0, 0, 0.05);
}

.sc-card-label {
    font-size: 0.78rem;
    font-weight: 600;
    letter-spacing: 0.01em;
    color: #6E6E73;
    margin-bottom: 6px;
}

.sc-card-value {
    font-size: 1.95rem;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: #1D1D1F;
    line-height: 1.15;
    font-variant-numeric: tabular-nums;
}

.sc-card-sub {
    font-size: 0.82rem;
    color: #6E6E73;
    margin-top: 8px;
    line-height: 1.45;
}

/* Page Header */
.ios-page-title {
    font-size: 1.65rem;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: #1D1D1F;
    margin: 0 0 2px 0;
}

.ios-page-sub {
    font-size: 0.92rem;
    color: #6E6E73;
    margin: 0 0 16px 0;
}

/* iOS Tinted Status Pills */
.sc-pill {
    display: inline-block;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 0.71rem;
    font-weight: 600;
    letter-spacing: 0.02em;
    text-transform: uppercase;
}

.pill-green  { background: rgba(52, 199, 89, 0.14);  color: #1B8A38; }
.pill-amber  { background: rgba(255, 149, 0, 0.15);  color: #B26200; }
.pill-red    { background: rgba(255, 59, 48, 0.13);  color: #C9241B; }
.pill-blue   { background: rgba(0, 122, 255, 0.12);  color: #0062CC; }
.pill-violet { background: rgba(88, 86, 214, 0.12);  color: #4644B8; }
.pill-slate  { background: rgba(142, 142, 147, 0.14); color: #55555A; }

/* Plain Apple Mode Banner */
.mode-banner-live, .mode-banner-demo {
    background: #FFFFFF;
    border: 1px solid rgba(0, 0, 0, 0.07);
    border-radius: 14px;
    padding: 11px 16px;
    margin-bottom: 18px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.03);
}

.mode-banner-live { border-left: 4px solid #34C759; }
.mode-banner-demo { border-left: 4px solid #FF9500; }

/* Clean Rounded Buttons & Inputs */
.stButton > button {
    border-radius: 10px;
    font-weight: 500;
    border: 1px solid rgba(0, 0, 0, 0.1);
}

.stButton > button[kind="primary"] {
    background-color: #007AFF;
    border: none;
    color: #FFFFFF;
}

.stTabs [data-baseweb="tab-list"] {
    gap: 8px;
    background-color: #EBEBF0;
    padding: 4px;
    border-radius: 12px;
}

.stTabs [data-baseweb="tab"] {
    border-radius: 9px;
    padding: 6px 14px;
    font-weight: 500;
}

.stTabs [aria-selected="true"] {
    background-color: #FFFFFF !important;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
}

.mono {
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
}
</style>
"""


def inject_theme() -> None:
    """Apply clean Apple iOS plain styling to Streamlit."""
    st.markdown(IOS_APPLE_CSS, unsafe_allow_html=True)


def status_pill(text: str, tone: str = "slate") -> str:
    """Return an iOS-tinted status pill span."""
    return f'<span class="sc-pill pill-{tone}">{text}</span>'


def page_header(title: str, subtitle: str) -> None:
    """Render a crisp Apple-style page title and subtitle."""
    st.markdown(
        f'<h2 class="ios-page-title">{title}</h2><p class="ios-page-sub">{subtitle}</p>',
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: str, sub: str = "", badge_html: str = "") -> None:
    """Render an iOS plain elevated metric card."""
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
    """Display crisp LIVE HARDWARE vs DEMO SIMULATION status strip."""
    if mode == "LIVE":
        conn_tone = "green" if esp32_status == "ONLINE" else ("red" if esp32_status == "OFFLINE" else "slate")
        last_txt = last_seen.replace("T", " ")[:19] + " UTC" if last_seen else "Awaiting first ESP32 packet"
        st.markdown(
            f"""
            <div class="mode-banner-live">
                <div>
                    {status_pill("Live Hardware", "green")}
                    <span style="margin-left:10px;color:#1D1D1F;font-size:0.88rem;font-weight:500;">
                        Receiving real physical ESP32 sensor telemetry
                    </span>
                </div>
                <div style="font-size:0.82rem;color:#6E6E73;">
                    ESP32 {status_pill(esp32_status, conn_tone)}
                    <span style="margin-left:8px;">Updated <span class="mono">{last_txt}</span></span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
            <div class="mode-banner-demo">
                <div>
                    {status_pill("Demo Mode", "amber")}
                    <span style="margin-left:10px;color:#1D1D1F;font-size:0.88rem;font-weight:500;">
                        Isolated simulation telemetry active — live hardware records stay untouched
                    </span>
                </div>
                <div style="font-size:0.81rem;color:#6E6E73;">
                    Switch to <b>LIVE</b> in System Settings for ESP32 hardware
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def style_plotly(fig: go.Figure, height: int = 320, y_title: str = "") -> go.Figure:
    """Apply clean Apple-light Plotly styling with crisp hairlines."""
    fig.update_layout(
        template="plotly_white",
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        height=height,
        margin=dict(l=18, r=18, t=30, b=18),
        font=dict(
            family="-apple-system, BlinkMacSystemFont, Inter, sans-serif",
            color="#3A3A3C",
            size=12,
        ),
        xaxis=dict(
            showgrid=False,
            linecolor="#E5E5EA",
            zeroline=False,
        ),
        yaxis=dict(
            title=y_title,
            gridcolor="#F2F2F7",
            linecolor="#E5E5EA",
            zeroline=False,
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            bgcolor="rgba(255,255,255,0)",
        ),
    )
    return fig
