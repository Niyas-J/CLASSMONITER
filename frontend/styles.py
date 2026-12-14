"""Premium Dark Navy / Charcoal SaaS IoT Theme & UI Components."""

import plotly.graph_objects as go
import streamlit as st


DARK_THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap');

:root {
    --bg-main: #070B19;
    --bg-card: rgba(15, 23, 42, 0.78);
    --bg-sidebar: #0B1120;
    --border-subtle: rgba(56, 189, 248, 0.16);
    --accent-blue: #38BDF8;
    --accent-cyan: #22D3EE;
    --accent-violet: #818CF8;
    --text-primary: #F1F5F9;
    --text-muted: #94A3B8;
    --ok: #10B981;
    --warn: #F59E0B;
    --crit: #F43F5E;
}

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    color: var(--text-primary);
}

.stApp {
    background: radial-gradient(circle at 12% 8%, rgba(56, 189, 248, 0.08), transparent 36%),
                radial-gradient(circle at 88% 12%, rgba(129, 140, 248, 0.08), transparent 38%),
                #070B19;
}

[data-testid="stSidebar"] {
    background-color: #0B1120;
    border-right: 1px solid rgba(148, 163, 184, 0.12);
}

/* Glassmorphic KPI & Sensor Cards */
.sc-card {
    background: rgba(15, 23, 42, 0.76);
    backdrop-filter: blur(10px);
    -webkit-backdrop-filter: blur(10px);
    border: 1px solid rgba(56, 189, 248, 0.15);
    border-radius: 14px;
    padding: 16px 18px;
    margin-bottom: 12px;
    transition: border-color 0.2s ease, transform 0.2s ease;
}

.sc-card:hover {
    border-color: rgba(56, 189, 248, 0.36);
}

.sc-card-label {
    font-size: 0.76rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #94A3B8;
    margin-bottom: 6px;
}

.sc-card-value {
    font-size: 1.75rem;
    font-weight: 700;
    color: #F8FAFC;
    line-height: 1.15;
    font-variant-numeric: tabular-nums;
}

.sc-card-sub {
    font-size: 0.80rem;
    color: #94A3B8;
    margin-top: 6px;
}

/* Status Pills */
.sc-pill {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}

.pill-green { background: rgba(16, 185, 129, 0.16); color: #34D399; border: 1px solid rgba(16, 185, 129, 0.35); }
.pill-amber { background: rgba(245, 158, 11, 0.16); color: #FBBF24; border: 1px solid rgba(245, 158, 11, 0.35); }
.pill-red   { background: rgba(244, 63, 94, 0.16);  color: #FB7185; border: 1px solid rgba(244, 63, 94, 0.35); }
.pill-blue  { background: rgba(56, 189, 248, 0.16); color: #38BDF8; border: 1px solid rgba(56, 189, 248, 0.35); }
.pill-violet{ background: rgba(129, 140, 248, 0.16);color: #A5B4FC; border: 1px solid rgba(129, 140, 248, 0.35); }
.pill-slate { background: rgba(148, 163, 184, 0.14);color: #CBD5E1; border: 1px solid rgba(148, 163, 184, 0.28); }

/* Mode Banner */
.mode-banner-live {
    background: linear-gradient(90deg, rgba(16, 185, 129, 0.15), rgba(56, 189, 248, 0.08));
    border: 1px solid rgba(16, 185, 129, 0.4);
    border-radius: 10px;
    padding: 10px 16px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.mode-banner-demo {
    background: linear-gradient(90deg, rgba(245, 158, 11, 0.18), rgba(129, 140, 248, 0.12));
    border: 1px solid rgba(245, 158, 11, 0.45);
    border-radius: 10px;
    padding: 10px 16px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.mono {
    font-family: 'JetBrains Mono', monospace;
}
</style>
"""


def inject_theme() -> None:
    """Apply dark-navy glassmorphism styling to Streamlit."""
    st.markdown(DARK_THEME_CSS, unsafe_allow_html=True)


def status_pill(text: str, tone: str = "slate") -> str:
    """Return an HTML status badge span."""
    return f'<span class="sc-pill pill-{tone}">{text}</span>'


def kpi_card(label: str, value: str, sub: str = "", badge_html: str = "") -> None:
    """Render a clean glassmorphic metric card."""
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
    """Display unmistakable LIVE HARDWARE vs DEMO SIMULATION banner."""
    if mode == "LIVE":
        conn_tone = "green" if esp32_status == "ONLINE" else ("red" if esp32_status == "OFFLINE" else "slate")
        last_txt = last_seen.replace("T", " ")[:19] + " UTC" if last_seen else "Awaiting first ESP32 packet"
        st.markdown(
            f"""
            <div class="mode-banner-live">
                <div>
                    {status_pill("LIVE HARDWARE MODE", "green")}
                    <span style="margin-left:10px;color:#E2E8F0;font-size:0.9rem;">
                        Showing strictly real ESP32 physical sensor telemetry (no simulated values).
                    </span>
                </div>
                <div style="font-size:0.82rem;color:#CBD5E1;">
                    ESP32: {status_pill(esp32_status, conn_tone)}
                    <span style="margin-left:8px;">Last packet: <span class="mono">{last_txt}</span></span>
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
                    {status_pill("DEMO / SIMULATION MODE", "amber")}
                    <span style="margin-left:10px;color:#FEF3C7;font-size:0.9rem;">
                        Displaying isolated simulated classroom data for testing & demonstration. Live hardware records remain untouched.
                    </span>
                </div>
                <div style="font-size:0.8rem;color:#FDE68A;">
                    Switch to <b>LIVE</b> in System Settings when ESP32 is connected
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def style_plotly(fig: go.Figure, height: int = 320, y_title: str = "") -> go.Figure:
    """Apply consistent dark-navy transparent layout to Plotly charts."""
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15, 23, 42, 0.45)",
        height=height,
        margin=dict(l=16, r=16, t=28, b=16),
        font=dict(family="Inter, sans-serif", color="#CBD5E1", size=12),
        xaxis=dict(gridcolor="rgba(148,163,184,0.1)", zeroline=False),
        yaxis=dict(title=y_title, gridcolor="rgba(148,163,184,0.1)", zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig
