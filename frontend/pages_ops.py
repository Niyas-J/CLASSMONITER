"""Dashboard Views 7–9 (Simple, Clean Mini-Project Interface):
7. Smart Recommendations (+ Active Alerts)
8. Hardware Connection
9. System Settings
"""

from pathlib import Path
import pandas as pd
import streamlit as st

from frontend.api_client import api_delete, api_get, api_post, api_put
from frontend.hardware_widget import render_usb_and_device_connector
from frontend.styles import kpi_card, page_header, status_pill


def _fmt_ts(ts: str | None) -> str:
    if not ts:
        return "—"
    return ts.replace("T", " ")[:19] + " UTC"


# ==============================================================================
# 7. Smart Recommendations & Alerts
# ==============================================================================

def render_recommendations(mode: str, classroom_code: str) -> None:
    page_header("Smart Recommendations & Alerts", "Automatic recommendations and alerts generated strictly from real sensor conditions")

    recs_resp = api_get("/api/v1/recommendations", {"classroom_code": classroom_code, "mode": mode})
    alerts_resp = api_get("/api/v1/alerts", {"mode": mode, "include_resolved": False})

    recs = recs_resp.get("recommendations", [])
    alerts = alerts_resp.get("alerts", [])

    st.markdown("#### Active Recommendations")
    if not recs:
        st.success("No active recommendations — classroom comfort and energy usage look good.")
    else:
        for r in recs:
            tone = "red" if r["priority"] == "HIGH" else ("amber" if r["priority"] == "MEDIUM" else "blue")
            c_main, c_btn = st.columns([5, 1])
            with c_main:
                st.markdown(
                    f"""
                    <div class="sc-card">
                        <div style="display:flex;justify-content:space-between;align-items:center;">
                            <b>{r['title']}</b>
                            {status_pill(r['priority'], tone)}
                        </div>
                        <div class="sc-card-sub">
                            {r['description']}<br/>
                            <b>Condition:</b> <span class="mono">{r['evidence_summary']}</span> · Updated: {_fmt_ts(r['updated_at'])}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_btn:
                if st.button("Dismiss", key=f"dismiss_rec_{r['id']}", width="stretch"):
                    api_post(f"/api/v1/recommendations/{r['id']}/dismiss")
                    st.rerun()

    st.markdown("---")
    st.markdown("#### Active Alerts")
    if not alerts:
        st.info("No unresolved alerts.")
    else:
        if st.button("Mark All Alerts Read"):
            api_post("/api/v1/alerts/mark-all-read", params={"mode": mode})
            st.rerun()
        for a in alerts:
            sev_tone = "red" if a["severity"] == "CRITICAL" else ("amber" if a["severity"] == "WARNING" else "blue")
            c_info, c_act = st.columns([4.5, 1.3])
            with c_info:
                st.markdown(
                    f"""
                    <div class="sc-card">
                        <div style="display:flex;justify-content:space-between;align-items:center;">
                            <div>{status_pill(a['severity'], sev_tone)} {status_pill(a['category'], 'slate')} <b style="margin-left:6px;">{a['title']}</b></div>
                            <span class="mono" style="font-size:0.75rem;color:#64748B;">{_fmt_ts(a['created_at'])}</span>
                        </div>
                        <div class="sc-card-sub">
                            {a['description']}<br/>
                            <b>Suggested Action:</b> {a['suggested_action']}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_act:
                if not a["is_read"]:
                    if st.button("Mark Read", key=f"read_{a['id']}", width="stretch"):
                        api_post(f"/api/v1/alerts/{a['id']}/read", params={"is_read": True})
                        st.rerun()
                if st.button("Resolve", key=f"res_{a['id']}", type="primary", width="stretch"):
                    api_post(f"/api/v1/alerts/{a['id']}/resolve")
                    st.rerun()


# ==============================================================================
# 8. Hardware Connection Page
# ==============================================================================

def render_hardware(mode: str, classroom_code: str) -> None:
    page_header("Live Hardware Connection & Component Scanner", "Auto-detect plugged-in USB devices, cameras, and sensors, and map any connected component")

    col_scan1, col_scan2 = st.columns([3, 1])
    with col_scan2:
        if st.button("Scan Live Hardware", type="primary", width="stretch"):
            st.rerun()

    scan = api_get("/api/v1/hardware/scan", {"classroom_code": classroom_code})
    live_devs = api_get("/api/v1/devices", {"mode": "LIVE"}).get("devices", [])
    health = api_get("/api/v1/health")
    live_readings = api_get("/api/v1/readings", {"classroom_code": classroom_code, "mode": "LIVE", "limit": 1}).get("readings", [])
    latest_live = live_readings[-1] if live_readings else None

    st.markdown("#### 1. Live USB & Browser Camera Auto-Connect")
    usb_ports = scan.get("usb_ports", [])
    if scan.get("usb_scan_supported"):
        if usb_ports:
            st.success(
                "Detected USB Port(s) on Host: "
                + ", ".join(f"`{u['port']}` ({u['description']})" for u in usb_ports)
            )
        else:
            st.info("No USB serial COM ports currently detected on host. Plug in your ESP32 via USB and click **Scan Live Hardware**.")

    render_usb_and_device_connector(classroom_code)

    st.markdown("#### 2. Detected Components Status")
    st.dataframe(pd.DataFrame(scan.get("components", [])), width="stretch", hide_index=True)

    st.markdown("#### 3. Connect / Map Any Component to Classroom")
    with st.form("bind_component_form"):
        b1, b2, b3 = st.columns(3)
        dht_opts = ["DHT11", "DHT22", "NOT_CONNECTED"]
        role_opts = ["PIR", "SOUND", "LDR", "NOT_CONNECTED"]
        curr_opts = ["ACS712_5A", "ACS712_20A", "ACS712_30A", "SCT013_30A", "INA219_DC", "UNCONFIGURED"]
        with b1:
            bind_dev_id = st.text_input("ESP32 Device ID", value=scan.get("device_id", "ESP32_CLASSROOM_01"))
            cur_dht = scan.get("dht_model", "DHT11")
            bind_dht = st.selectbox("Temp & Humidity Sensor", dht_opts, index=dht_opts.index(cur_dht) if cur_dht in dht_opts else 0)
        with b2:
            cur_role = scan.get("lm393_role", "PIR")
            bind_role = st.selectbox("Digital Pin (LM393 / GPIO 27) Role", role_opts, index=role_opts.index(cur_role) if cur_role in role_opts else 0)
            cur_curr = scan.get("current_sensor_model", "ACS712_5A")
            bind_curr = st.selectbox("Current Sensor Model", curr_opts, index=curr_opts.index(cur_curr) if cur_curr in curr_opts else 0)
        with b3:
            pins = scan.get("pin_config") or {}
            pin_dht = st.number_input("DHT GPIO Pin", 1, 39, int(pins.get("dht_gpio", pins.get("dht11_gpio", 4))))
            pin_dig = st.number_input("LM393 / PIR GPIO Pin", 1, 39, int(pins.get("lm393_gpio", pins.get("pir_gpio", 27))))
            pin_cur = st.number_input("Current Sensor ADC1 GPIO Pin", 32, 39, int(pins.get("current_gpio", pins.get("acs712_gpio", 34))))

        if st.form_submit_button("Connect & Save Component Mapping", type="primary"):
            res = api_post(
                "/api/v1/hardware/component/bind",
                {
                    "classroom_code": classroom_code,
                    "device_id": bind_dev_id.strip() or "ESP32_CLASSROOM_01",
                    "dht_model": bind_dht,
                    "lm393_role": bind_role,
                    "current_sensor_model": bind_curr,
                    "ldr_mode": "DIGITAL" if bind_role == "LDR" else "ANALOG",
                    "sound_mode": "DIGITAL" if bind_role == "SOUND" else "ANALOG",
                    "pin_config": {"dht_gpio": int(pin_dht), "lm393_gpio": int(pin_dig), "current_gpio": int(pin_cur)},
                },
            )
            st.success(f"Connected components on `{res['device_id']}`: DHT={res['dht_model']}, Digital={res['lm393_role']}, Current={res['current_sensor_model']}")
            st.rerun()

    primary = live_devs[0] if live_devs else None
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        conn = primary["connection_status"] if primary else "NEVER_CONNECTED"
        tone = "green" if conn == "ONLINE" else ("red" if conn == "OFFLINE" else "slate")
        kpi_card("ESP32 Status", conn, f"Device ID: {primary['device_id'] if primary else 'NOT CONFIGURED'}", status_pill(conn, tone))
    with c2:
        ip_addr = primary.get("ip_address") or "" if primary else ""
        is_usb = ip_addr.startswith("USB")
        ssid = primary.get("wifi_ssid") or ("USB Serial" if is_usb else "NOT CONNECTED") if primary else "NOT CONNECTED"
        rssi = f"{primary['wifi_rssi']} dBm" if primary and primary.get("wifi_rssi") is not None else ("Wired USB" if is_usb else "—")
        kpi_card("Transport", ssid, f"Link: {rssi}", status_pill("USB" if is_usb else "Wi-Fi", "blue"))
    with c3:
        api_ok = health.get("status") == "ok"
        kpi_card("API & Database", "ONLINE" if api_ok else "ERROR", f"{health.get('database', '—')}", status_pill("HTTP 200" if api_ok else "ERR", "green" if api_ok else "red"))
    with c4:
        last_tx = _fmt_ts(primary.get("last_telemetry_at")) if primary else "—"
        kpi_card("Last Data Received", last_tx, f"Addr: {ip_addr or '—'}", status_pill("Telemetry", "slate"))

    st.markdown("#### Latest LIVE Readings")
    if latest_live:
        st.dataframe(
            pd.DataFrame(
                [
                    {"Component": scan.get("dht_model", "DHT11"), "Reading": f"{latest_live['temperature_c']} °C, {latest_live['humidity_pct']} %" if latest_live["dht_valid"] else "NOT CONNECTED"},
                    {"Component": f"Digital ({scan.get('lm393_role', 'PIR')})", "Reading": f"Active={latest_live['motion_detected']} | LDR={latest_live['ldr_raw']} | Sound={latest_live['sound_raw']}"},
                    {"Component": scan.get("current_sensor_model", "ACS712_5A"), "Reading": f"{latest_live['current_a']} A ({latest_live['power_w']} W)" if latest_live["current_valid"] and latest_live["current_a"] is not None else "NOT CONFIGURED"},
                ]
            ),
            width="stretch",
            hide_index=True,
        )

    st.markdown("#### Wiring & Safety Instructions")
    st.markdown(
        "- **ADC1 Rule:** Analog sensors (`LDR`, `Sound`, `Current`) use ADC1 pins (`GPIO 32, 34, 35`) because ADC2 fails while Wi-Fi is active.\n"
        "- **Electrical Safety:** Never connect AC mains directly to ESP32 GPIO pins. Use a low-voltage 5V/12V DC bench load with `ACS712` (via `10kΩ/20kΩ` 5V→3.3V divider) or an isolated `SCT-013` CT clamp for AC."
    )

    root = Path(__file__).resolve().parent.parent
    ino_path = root / "firmware" / "esp32_smart_classroom" / "esp32_smart_classroom.ino"
    cfg_path = root / "firmware" / "esp32_smart_classroom" / "config.h"
    guide_path = root / "docs" / "HARDWARE_WIRING_GUIDE.md"

    dl1, dl2 = st.columns(2)
    with dl1:
        if ino_path.exists():
            st.download_button("Download esp32_smart_classroom.ino", data=ino_path.read_text(encoding="utf-8"), file_name="esp32_smart_classroom.ino", mime="text/plain")
    with dl2:
        if cfg_path.exists():
            st.download_button("Download config.h", data=cfg_path.read_text(encoding="utf-8"), file_name="config.h", mime="text/plain")
    if guide_path.exists():
        with st.expander("View Complete Wiring & Calibration Guide"):
            st.markdown(guide_path.read_text(encoding="utf-8"))


# ==============================================================================
# 9. System Settings
# ==============================================================================

def render_settings(mode: str, classroom_code: str) -> None:
    page_header("System Settings", "Switch LIVE/DEMO modes, trigger DEMO test scenarios, and configure classroom thresholds")
    settings_resp = api_get("/api/v1/settings", {"classroom_code": classroom_code})
    c_cfg = settings_resp["classroom"]
    sys_cfg = settings_resp["system_settings"]

    st.markdown("#### Operating Mode (LIVE vs DEMO)")
    m1, m2 = st.columns([2, 1])
    with m1:
        new_mode = st.radio(
            "Select Mode",
            ["LIVE", "DEMO"],
            index=0 if mode == "LIVE" else 1,
            horizontal=True,
            help="LIVE only displays real ESP32 hardware data. DEMO uses isolated sample telemetry.",
        )
    with m2:
        if st.button("Switch Mode", type="primary", width="stretch"):
            api_post("/api/v1/settings/mode", {"mode": new_mode})
            st.success(f"Active mode set to {new_mode}.")
            st.rerun()

    if mode == "DEMO":
        st.markdown("---")
        st.markdown("#### DEMO Mode Simulation Controls")
        st.caption("Generates isolated `mode='DEMO'` test telemetry without affecting LIVE hardware data.")
        d1, d2, d3, d4 = st.columns(4)
        with d1:
            if st.button("Seed 48 Baseline Points", width="stretch"):
                res = api_post("/api/v1/demo/seed", params={"classroom_code": classroom_code, "count": 48})
                st.success(f"Seeded {res['created_records']} points.")
                st.rerun()
        with d2:
            if st.button("Normal Occupied Class", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "normal_occupied", "ticks": 1})
                st.rerun()
        with d3:
            if st.button("Inactive + Power Waste", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "empty_waste", "ticks": 1})
                st.rerun()
        with d4:
            if st.button("AI Energy Spike", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "energy_spike_anomaly", "ticks": 1})
                st.rerun()

        d5, d6, d7 = st.columns([1, 1, 1.4])
        with d5:
            if st.button("Hot / Humid / Loud", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "hot_humid_noisy", "ticks": 1})
                st.rerun()
        with d6:
            if st.button("Sensor Disconnect", width="stretch"):
                api_post("/api/v1/demo/trigger", {"classroom_code": classroom_code, "scenario": "sensor_disconnect", "ticks": 1})
                st.rerun()
        with d7:
            confirm_reset = st.checkbox("Confirm clearing DEMO data")
            if st.button("Reset DEMO Data", disabled=not confirm_reset, width="stretch"):
                api_delete("/api/v1/demo/reset")
                st.warning("DEMO records cleared.")
                st.rerun()

    st.markdown("---")
    st.markdown(f"#### Classroom Thresholds & Electrical Config ({classroom_code})")
    with st.form("classroom_cfg_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            nominal_v = st.number_input("Nominal Voltage (V)", 0.0, 500.0, float(c_cfg["nominal_voltage_v"]), step=0.5)
            supply_type = st.selectbox("Supply Type", ["DC", "AC"], index=0 if c_cfg["supply_type"] == "DC" else 1)
            standby_w = st.number_input("Standby Threshold (W)", 0.0, 500.0, float(c_cfg["standby_power_threshold_w"]), step=0.5)
            occ_timeout = st.number_input("PIR Inactivity Timeout (sec)", 15, 3600, int(c_cfg["occupancy_timeout_sec"]), step=15)
        with col2:
            t_min = st.number_input("Min Comfort Temp (°C)", 5.0, 40.0, float(c_cfg["comfort_temp_min"]), step=0.5)
            t_max = st.number_input("Max Comfort Temp (°C)", 10.0, 45.0, float(c_cfg["comfort_temp_max"]), step=0.5)
            h_min = st.number_input("Min Comfort Humidity (%)", 10.0, 90.0, float(c_cfg["comfort_humidity_min"]), step=1.0)
            h_max = st.number_input("Max Comfort Humidity (%)", 20.0, 99.0, float(c_cfg["comfort_humidity_max"]), step=1.0)
        with col3:
            lux_min = st.number_input("Min Light (lux)", 50.0, 2000.0, float(c_cfg["comfort_lux_min"]), step=25.0)
            ldr_min = st.number_input("Min LDR Raw ADC", 0, 4095, int(c_cfg["ldr_raw_min"]), step=50)
            noise_db = st.number_input("Noise Threshold (dB)", 30.0, 120.0, float(c_cfg["noise_db_threshold"]), step=1.0)
            contam = st.slider("AI Anomaly Sensitivity", 0.01, 0.20, float(sys_cfg.get("ai_contamination", "0.05")), step=0.01)

        if st.form_submit_button("Save Settings", type="primary"):
            if t_min >= t_max or h_min >= h_max:
                st.error("Minimum threshold must be lower than maximum threshold.")
            else:
                api_put(
                    f"/api/v1/settings/classroom/{classroom_code}",
                    {
                        "nominal_voltage_v": nominal_v,
                        "supply_type": supply_type,
                        "standby_power_threshold_w": standby_w,
                        "occupancy_timeout_sec": int(occ_timeout),
                        "comfort_temp_min": t_min,
                        "comfort_temp_max": t_max,
                        "comfort_humidity_min": h_min,
                        "comfort_humidity_max": h_max,
                        "comfort_lux_min": lux_min,
                        "ldr_raw_min": int(ldr_min),
                        "noise_db_threshold": noise_db,
                    },
                )
                api_post("/api/v1/settings/system", {"ai_contamination": float(contam)})
                st.success("Settings saved.")
                st.rerun()

    st.markdown("---")
    st.markdown("#### Teacher Instant Alerts (Telegram / Phone Push / WhatsApp / Agent)")
    notif_cfg = api_get("/api/v1/notifications", {"classroom_code": classroom_code, "mode": mode})["config"]
    channels = ["TELEGRAM_BOT", "NTFY_PUSH", "WHATSAPP_CALLMEBOT", "WEBHOOK", "WHATSAPP_TWILIO", "SMS_TWILIO", "DISABLED"]
    cur_ch = notif_cfg["notify_channel"] if notif_cfg["notify_channel"] in channels else "TELEGRAM_BOT"

    st.info(
        "**Fast 2-Step Telegram Setup:** (1) Message `@BotFather` (`/newbot`) and paste your Bot Token below. "
        "(2) Send `hi` to your new bot on Telegram, then click **Auto-Detect Telegram Chat ID & Connect**."
    )

    tg_col1, tg_col2 = st.columns([2, 1])
    with tg_col1:
        quick_tg_token = st.text_input("Quick Telegram Bot Token (from @BotFather)", value="", type="password", key="quick_tg_tok")
    with tg_col2:
        st.markdown("<div style='height:26px;'></div>", unsafe_allow_html=True)
        if st.button("Auto-Detect Chat ID & Connect", type="primary", width="stretch"):
            try:
                det = api_post("/api/v1/notifications/telegram/detect-chat", {"telegram_bot_token": quick_tg_token.strip() or None})
                if det.get("detected"):
                    st.success(det["message"])
                    st.rerun()
                else:
                    st.warning(det["message"])
            except Exception as exc:
                st.error(f"Telegram detect failed: {exc}")

    with st.form("teacher_notif_form"):
        t1, t2, t3 = st.columns(3)
        with t1:
            t_chan = st.selectbox("Alert Channel", channels, index=channels.index(cur_ch))
            t_name = st.text_input("Teacher Name", value=notif_cfg["teacher_name"])
            t_cool = st.number_input("Alert Cooldown (seconds)", 10, 86400, int(notif_cfg["notify_cooldown_sec"]), step=30)
        with t2:
            t_ntfy = st.text_input("ntfy.sh Topic (for NTFY_PUSH)", value=notif_cfg.get("ntfy_topic", ""), placeholder="e.g. smartclass-cr101-alert")
            t_phone = st.text_input(
                "Teacher Phone (+91...)",
                value="",
                placeholder=f"Current: {notif_cfg['teacher_phone_masked']} (blank to keep)",
            )
            t_cmb = st.text_input("CallMeBot API Key (for WHATSAPP_CALLMEBOT)", value="", type="password", placeholder="Saved" if notif_cfg.get("callmebot_key_set") else "Paste CallMeBot key")
        with t3:
            t_tg_tok = st.text_input("Telegram Bot Token", value="", type="password", placeholder="Saved" if notif_cfg.get("telegram_token_set") else "From @BotFather")
            t_tg_chat = st.text_input("Telegram Chat ID", value=notif_cfg.get("telegram_chat_id", ""))
            t_hook = st.text_input("Webhook URL (Zapier / Make / n8n)", value="", placeholder="Saved" if notif_cfg.get("webhook_url_set") else "https://...")

        c_a, c_b, c_c = st.columns(3)
        with c_a:
            on_free = st.checkbox("Text when Classroom FREE", value=notif_cfg["notify_on_free"])
        with c_b:
            on_pres = st.checkbox("Text when Students Arrive", value=notif_cfg["notify_on_presence"])
        with c_c:
            on_waste = st.checkbox("Text if Empty + Power ON", value=notif_cfg["notify_on_idle_waste"])

        if st.form_submit_button("Save Teacher Alert Settings", type="primary"):
            payload = {
                "teacher_name": t_name.strip() or "Class Teacher",
                "notify_channel": t_chan,
                "notify_on_free": on_free,
                "notify_on_presence": on_pres,
                "notify_on_idle_waste": on_waste,
                "notify_cooldown_sec": int(t_cool),
                "ntfy_topic": t_ntfy.strip(),
                "telegram_chat_id": t_tg_chat.strip(),
            }
            if t_phone.strip():
                payload["teacher_phone"] = t_phone.strip()
            if t_cmb.strip():
                payload["callmebot_api_key"] = t_cmb.strip()
            if t_tg_tok.strip():
                payload["telegram_bot_token"] = t_tg_tok.strip()
            if t_hook.strip():
                payload["notification_webhook_url"] = t_hook.strip()
            api_post("/api/v1/notifications/settings", payload)
            st.success("Teacher notification settings saved.")
            st.rerun()
