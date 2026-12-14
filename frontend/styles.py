"""Apple iOS / macOS Clean Plain-Effect UI Theme & Midnight Slate Support."""

import plotly.graph_objects as go
import streamlit as st


IOS_APPLE_LIGHT_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

:root {
    --ios-bg: #F5F5F7;
    --ios-surface: #FFFFFF;
    --ios-sidebar: #FBFBFC;
    --ios-text: #1D1D1F;
    --ios-muted: #6E6E73;
}

html, body, [class*="css"] {
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Inter", "Segoe UI", sans-serif;
    color: #1D1D1F;
    -webkit-font-smoothing: antialiased;
}

.stApp { background-color: #F5F5F7; }
.block-container { padding-top: 1.5rem; padding-bottom: 2.5rem; max-width: 1320px; }

[data-testid="stSidebar"] {
    background-color: #FBFBFC;
    border-right: 1px solid #E5E5EA;
}

[data-testid="stSidebar"] .stRadio label {
    border-radius: 10px;
    padding: 5px 10px;
    transition: background-color 0.15s ease;
}

[data-testid="stSidebar"] .stRadio label:hover {
    background-color: rgba(0, 122, 255, 0.07);
}

.sc-card {
    background: #FFFFFF;
    border: 1px solid rgba(0, 0, 0, 0.06);
    border-radius: 18px;
    padding: 16px 18px;
    margin-bottom: 12px;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03), 0 6px 16px rgba(0, 0, 0, 0.03);
    transition: box-shadow 0.18s ease;
}

.sc-card:hover {
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.05), 0 10px 24px rgba(0, 0, 0, 0.05);
}

.sc-card-label { font-size: 0.77rem; font-weight: 600; color: #6E6E73; margin-bottom: 6px; }
.sc-card-value { font-size: 1.85rem; font-weight: 700; letter-spacing: -0.025em; color: #1D1D1F; line-height: 1.15; font-variant-numeric: tabular-nums; }
.sc-card-sub { font-size: 0.81rem; color: #6E6E73; margin-top: 7px; line-height: 1.45; }

.ios-page-title { font-size: 1.6rem; font-weight: 700; letter-spacing: -0.025em; color: #1D1D1F; margin: 0 0 2px 0; }
.ios-page-sub { font-size: 0.91rem; color: #6E6E73; margin: 0 0 14px 0; }

.sc-pill {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.70rem;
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

.mode-banner-live, .mode-banner-demo {
    background: #FFFFFF;
    border: 1px solid rgba(0, 0, 0, 0.07);
    border-radius: 14px;
    padding: 10px 16px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.03);
}
.mode-banner-live { border-left: 4px solid #34C759; }
.mode-banner-demo { border-left: 4px solid #FF9500; }

.stButton > button { border-radius: 10px; font-weight: 500; border: 1px solid rgba(0, 0, 0, 0.1); }
.stButton > button[kind="primary"] { background-color: #007AFF; border: none; color: #FFFFFF; }
.mono { font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace; }
</style>
"""

MIDNIGHT_SLATE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

html, body, [class*="css"] {
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", sans-serif;
    color: #F1F5F9;
}
.stApp { background-color: #0B1120; }
.block-container { padding-top: 1.5rem; padding-bottom: 2.5rem; max-width: 1320px; }
[data-testid="stSidebar"] { background-color: #0F172A; border-right: 1px solid rgba(148,163,184,0.14); }
.sc-card {
    background: #131C31;
    border: 1px solid rgba(148,163,184,0.15);
    border-radius: 18px;
    padding: 16px 18px;
    margin-bottom: 12px;
}
.sc-card-label { font-size: 0.77rem; font-weight: 600; color: #94A3B8; margin-bottom: 6px; }
.sc-card-value { font-size: 1.85rem; font-weight: 700; color: #F8FAFC; line-height: 1.15; font-variant-numeric: tabular-nums; }
.sc-card-sub { font-size: 0.81rem; color: #94A3B8; margin-top: 7px; line-height: 1.45; }
.ios-page-title { font-size: 1.6rem; font-weight: 700; color: #F8FAFC; margin: 0 0 2px 0; }
.ios-page-sub { font-size: 0.91rem; color: #94A3B8; margin: 0 0 14px 0; }
.sc-pill { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 0.70rem; font-weight: 600; text-transform: uppercase; }
.pill-green  { background: rgba(52, 199, 89, 0.18);  color: #4ADE80; }
.pill-amber  { background: rgba(255, 149, 0, 0.18);  color: #FBBF24; }
.pill-red    { background: rgba(255, 59, 48, 0.18);  color: #FB7185; }
.pill-blue   { background: rgba(56, 189, 248, 0.18); color: #38BDF8; }
.pill-violet { background: rgba(129, 140, 248, 0.18);color: #A5B4FC; }
.pill-slate  { background: rgba(148, 163, 184, 0.18);color: #CBD5E1; }
.mode-banner-live, .mode-banner-demo {
    background: #131C31;
    border: 1px solid rgba(148,163,184,0.16);
    border-radius: 14px;
    padding: 10px 16px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}
.mode-banner-live { border-left: 4px solid #34C759; }
.mode-banner-demo { border-left: 4px solid #FF9500; }
.mono { font-family: 'JetBrains Mono', monospace; }
</style>
"""


def inject_theme(theme_name: str = "Apple Light") -> None:
    """Apply selected dashboard theme (Apple Light or Midnight Slate)."""
    st.session_state["ui_theme"] = theme_name
    css = MIDNIGHT_SLATE_CSS if theme_name == "Midnight Slate" else IOS_APPLE_LIGHT_CSS
    st.markdown(css, unsafe_allow_html=True)


def status_pill(text: str, tone: str = "slate") -> str:
    """Return a clean tinted status pill span."""
    return f'<span class="sc-pill pill-{tone}">{text}</span>'


def intelligent_status_pill(status_color: str, label: str) -> str:
    """Map GREEN / YELLOW / RED / GRAY intelligent classroom status to pill."""
    tone_map = {"GREEN": "green", "YELLOW": "amber", "RED": "red", "GRAY": "slate"}
    return status_pill(f"{status_color} · {label}", tone_map.get(status_color, "slate"))


def provenance_pill(mode: str, kind: str = "MEASURED") -> str:
    """Explicitly distinguish Measured, Calculated, Estimated, and Simulated values."""
    if mode == "DEMO":
        return status_pill("Simulated", "amber")
    tone = {"MEASURED": "green", "CALCULATED": "blue", "ESTIMATED": "violet"}.get(kind, "slate")
    return status_pill(kind.title(), tone)


def page_header(title: str, subtitle: str) -> None:
    """Render a crisp page title and subtitle."""
    st.markdown(
        f'<h2 class="ios-page-title">{title}</h2><p class="ios-page-sub">{subtitle}</p>',
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: str, sub: str = "", badge_html: str = "") -> None:
    """Render an elevated plain metric card."""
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


def render_mode_banner(
    mode: str,
    esp32_status: str,
    last_seen: str | None,
    unread_alerts: int = 0,
    critical_alerts: int = 0,
) -> None:
    """Display header banner with LIVE/DEMO state, ESP32 link, and Notification Bell."""
    bell_tone = "red" if critical_alerts > 0 else ("amber" if unread_alerts > 0 else "slate")
    bell_text = f"🔔 {unread_alerts} Unread" + (f" ({critical_alerts} Critical)" if critical_alerts > 0 else "")

    if mode == "LIVE":
        conn_tone = "green" if esp32_status == "ONLINE" else ("red" if esp32_status == "OFFLINE" else "slate")
        last_txt = last_seen.replace("T", " ")[:19] + " UTC" if last_seen else "Awaiting ESP32"
        st.markdown(
            f"""
            <div class="mode-banner-live">
                <div>
                    {status_pill("Live Hardware", "green")}
                    <span style="margin-left:10px;font-size:0.87rem;font-weight:500;">
                        SMART CLASSROOM INTELLIGENCE · Physical ESP32 telemetry
                    </span>
                </div>
                <div style="font-size:0.81rem;">
                    ESP32 {status_pill(esp32_status, conn_tone)}
                    <span style="margin:0 8px;">{status_pill(bell_text, bell_tone)}</span>
                    <span class="mono">{last_txt}</span>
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
                    {status_pill("Demo Simulation", "amber")}
                    <span style="margin-left:10px;font-size:0.87rem;font-weight:500;">
                        SMART CLASSROOM INTELLIGENCE · Isolated simulation data
                    </span>
                </div>
                <div style="font-size:0.81rem;">
                    {status_pill(bell_text, bell_tone)}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def style_plotly(fig: go.Figure, height: int = 320, y_title: str = "") -> go.Figure:
    """Apply consistent Plotly styling respecting active UI theme."""
    is_dark = st.session_state.get("ui_theme") == "Midnight Slate"
    fig.update_layout(
        template="plotly_dark" if is_dark else "plotly_white",
        paper_bgcolor="#131C31" if is_dark else "#FFFFFF",
        plot_bgcolor="#131C31" if is_dark else "#FFFFFF",
        height=height,
        margin=dict(l=18, r=18, t=30, b=18),
        font=dict(
            family="-apple-system, BlinkMacSystemFont, Inter, sans-serif",
            color="#E2E8F0" if is_dark else "#3A3A3C",
            size=12,
        ),
        xaxis=dict(showgrid=False, linecolor="#334155" if is_dark else "#E5E5EA", zeroline=False),
        yaxis=dict(
            title=y_title,
            gridcolor="rgba(148,163,184,0.12)" if is_dark else "#F2F2F7",
            linecolor="#334155" if is_dark else "#E5E5EA",
            zeroline=False,
        ),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, bgcolor="rgba(0,0,0,0)"),
    )
    return fig
