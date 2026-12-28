"""End-to-end automated tests for validation, occupancy, energy, AI, alerts, and FastAPI."""

from datetime import datetime, timedelta
import os
import pytest
from fastapi.testclient import TestClient

# Use isolated in-memory/temp SQLite for unit/API tests without requiring a running MySQL daemon
TEST_DB_PATH = os.path.join(os.path.dirname(__file__), "test_smart_classroom.db")
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["ESP32_API_KEY"] = "test-secret-key"

from backend.config import get_settings

get_settings.cache_clear()

from backend.db import ensure_tables_and_seed, get_engine, init_engine
from backend.api import app
from backend.schemas import (
    CurrentSensorPayload,
    DHT22Payload,
    LDRPayload,
    PIRPayload,
    SensorBundle,
    SoundPayload,
    TelemetryPayload,
)
from backend.services.validation import validate_telemetry


@pytest.fixture(scope="module", autouse=True)
def setup_test_db():
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)
    eng = init_engine(f"sqlite:///{TEST_DB_PATH}")
    ensure_tables_and_seed(eng)
    yield
    eng.dispose()
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _make_payload(
    *,
    temp=24.0,
    hum=50.0,
    dht_status="OK",
    ldr_raw=2200,
    sound_raw=1400,
    motion=True,
    current_a=0.8,
    current_status="OK",
    recorded_at=None,
) -> dict:
    p = TelemetryPayload(
        device_id="ESP32-CR101-01",
        classroom_code="CR-101",
        wifi_ssid="LabWiFi",
        wifi_rssi=-52,
        ip_address="192.168.1.55",
        uptime_sec=120,
        recorded_at=recorded_at,
        sensors=SensorBundle(
            dht22=DHT22Payload(status=dht_status, temperature_c=temp, humidity_pct=hum),
            ldr=LDRPayload(mode="ANALOG", raw_adc=ldr_raw, estimated_lux=420.0),
            sound=SoundPayload(mode="ANALOG", raw_adc=sound_raw, estimated_db=52.0),
            pir=PIRPayload(motion_detected=motion, raw_state=1 if motion else 0),
            current=CurrentSensorPayload(
                model="ACS712_5A",
                raw_adc=2100,
                current_a=current_a,
                zero_offset_mv=1650.0,
                sensor_status=current_status,
            ),
        ),
    )
    return p.model_dump(mode="json")


def test_validation_detects_disconnected_dht_and_current():
    payload = TelemetryPayload(
        device_id="ESP32-CR101-01",
        sensors=SensorBundle(
            dht22=DHT22Payload(status="DISCONNECTED_OR_NAN", temperature_c=None, humidity_pct=None),
            ldr=LDRPayload(mode="DIGITAL", digital_state=True),
            sound=SoundPayload(mode="ANALOG", raw_adc=0),
            pir=PIRPayload(motion_detected=False),
            current=CurrentSensorPayload(model="UNCONFIGURED", sensor_status="NOT_CONNECTED"),
        ),
    )
    res = validate_telemetry(payload)
    assert res.dht_valid is False
    assert res.dht_status == "DISCONNECTED_OR_NAN"
    assert res.ldr_valid is True
    assert res.ldr_status == "DIGITAL_TRIGGER"
    assert res.sound_status == "RAIL_LOW_OR_OPEN"
    assert res.current_valid is False
    assert res.data_quality_status == "PARTIAL"


def test_api_key_required_for_live_telemetry(client):
    body = _make_payload()
    r_unauth = client.post("/api/v1/telemetry", json=body)
    assert r_unauth.status_code == 401

    r_ok = client.post("/api/v1/telemetry", json=body, headers={"X-API-Key": "test-secret-key"})
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["mode"] == "LIVE"
    assert data["occupancy_status"] == "ACTIVE"
    assert data["power_w"] == pytest.approx(9.6, rel=0.01)  # 12V * 0.8A


def test_occupancy_timeout_and_inactive_energy_recommendation(client):
    base = datetime.utcnow() - timedelta(minutes=10)
    # Motion detected 10 min ago -> ACTIVE
    r1 = client.post(
        "/api/v1/telemetry",
        json=_make_payload(motion=True, current_a=1.0, recorded_at=base),
        headers={"X-API-Key": "test-secret-key"},
    )
    assert r1.status_code == 200
    assert r1.json()["occupancy_status"] == "ACTIVE"

    # 6 minutes later, no motion, still drawing 1.5A (18W > 1.5W standby) -> INACTIVE + waste recommendation
    later = base + timedelta(minutes=6)
    r2 = client.post(
        "/api/v1/telemetry",
        json=_make_payload(motion=False, current_a=1.5, recorded_at=later),
        headers={"X-API-Key": "test-secret-key"},
    )
    assert r2.status_code == 200
    assert r2.json()["occupancy_status"] == "INACTIVE"

    recs = client.get("/api/v1/recommendations", params={"mode": "LIVE"}).json()["recommendations"]
    rule_codes = {r["rule_code"] for r in recs}
    assert "REC_INACTIVE_ENERGY_WASTE" in rule_codes


def test_isolation_forest_handles_insufficient_data_then_detects_spike(client):
    # Switch to DEMO and seed 40 normal points
    assert client.post("/api/v1/settings/mode", json={"mode": "DEMO"}).status_code == 200

    # First check: before 30 samples, model_ready must be False (never fake AI alerts)
    client.delete("/api/v1/demo/reset")
    client.post("/api/v1/demo/trigger", json={"classroom_code": "CR-101", "scenario": "normal_occupied", "ticks": 3})
    anom_early = client.get("/api/v1/anomalies", params={"mode": "DEMO"}).json()
    assert anom_early["model_ready"] is False
    assert anom_early["anomalies"] == []

    # Seed full baseline (>= 30 samples) and inject a huge power spike anomaly
    client.post("/api/v1/demo/seed", params={"classroom_code": "CR-101", "count": 48})
    spike = client.post(
        "/api/v1/demo/trigger",
        json={"classroom_code": "CR-101", "scenario": "energy_spike_anomaly", "ticks": 1},
    ).json()
    assert spike["latest"]["ai_status"] == "ANOMALY"
    assert spike["latest"]["is_anomaly"] is True

    anom_ready = client.get("/api/v1/anomalies", params={"mode": "DEMO"}).json()
    assert anom_ready["model_ready"] is True
    assert len(anom_ready["anomalies"]) >= 1
    assert anom_ready["anomalies"][0]["reason"]


def test_strict_live_vs_demo_isolation_and_dashboard_endpoints(client):
    # Send a fresh LIVE packet at current UTC time so device is ONLINE
    r_live = client.post(
        "/api/v1/telemetry",
        json=_make_payload(motion=True, current_a=0.75),
        headers={"X-API-Key": "test-secret-key"},
    )
    assert r_live.status_code == 200

    # Reset DEMO data and confirm LIVE summary still retains only real LIVE readings
    client.delete("/api/v1/demo/reset")
    live_summary = client.get("/api/v1/summary", params={"mode": "LIVE"}).json()
    demo_summary = client.get("/api/v1/summary", params={"mode": "DEMO"}).json()

    assert live_summary["mode"] == "LIVE"
    assert live_summary["esp32_connection_status"] == "ONLINE"
    assert demo_summary["mode"] == "DEMO"
    assert demo_summary["classrooms"][0]["temperature_c"] is None

    # Exercise remaining API endpoints used by the 11 Streamlit pages
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/occupancy", params={"mode": "LIVE"}).status_code == 200
    assert client.get("/api/v1/energy", params={"mode": "LIVE"}).status_code == 200
    assert client.get("/api/v1/comfort", params={"mode": "LIVE"}).status_code == 200
    assert client.get("/api/v1/alerts", params={"mode": "LIVE"}).status_code == 200
    assert client.get("/api/v1/devices", params={"mode": "LIVE"}).status_code == 200
    assert client.get("/api/v1/settings").status_code == 200


def test_executive_fleet_waste_efficiency_assistant_and_reports(client):
    # Multi-classroom DEMO fleet + Executive Command Center
    seed_fleet = client.post("/api/v1/demo/seed-fleet")
    assert seed_fleet.status_code == 200

    exec_data = client.get("/api/v1/executive", params={"mode": "DEMO"}).json()
    assert exec_data["total_classrooms"] >= 3
    assert len(exec_data["campus_intelligence_summary"]) >= 1
    assert any(r["status_color"] in ("GREEN", "YELLOW", "RED", "GRAY") for r in exec_data["fleet"])

    # Create a custom classroom + 1-to-1 device binding, then clean up
    cr = client.post(
        "/api/v1/classrooms",
        json={"code": "CR-999", "name": "Test Seminar Room", "device_id": "ESP32-CR999-01"},
    )
    assert cr.status_code == 200
    assert client.delete("/api/v1/classrooms/CR-999").status_code == 200

    # Energy Efficiency Index & Waste Detection (verify tariff=0 disables financial savings)
    eff = client.get("/api/v1/energy/efficiency", params={"classroom_code": "CR-102", "mode": "DEMO"}).json()
    assert eff["score"] is not None
    assert "Energy Efficiency Index" in eff["formula"]

    client.post("/api/v1/settings/system", json={"electricity_tariff_per_kwh": 0.0})
    waste_no_tariff = client.get("/api/v1/energy/waste", params={"classroom_code": "CR-102", "mode": "DEMO"}).json()
    assert waste_no_tariff["classroom"]["financial_savings_available"] is False
    assert waste_no_tariff["classroom"]["estimated_waste_cost"] is None

    client.post("/api/v1/settings/system", json={"electricity_tariff_per_kwh": 8.0})

    # AI Classroom Assistant grounded response
    ai_resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "Which classrooms need attention?", "classroom_code": "CR-101", "mode": "DEMO"},
    )
    assert ai_resp.status_code == 200
    assert len(ai_resp.json()["answer"]) > 20

    # Branded PDF and CSV Report exports
    pdf_resp = client.get(
        "/api/v1/reports/download",
        params={"report_type": "weekly_energy", "fmt": "pdf", "classroom_code": "CR-101", "mode": "DEMO"},
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    csv_resp = client.get(
        "/api/v1/reports/download",
        params={"report_type": "daily_classroom", "fmt": "csv", "classroom_code": "CR-101", "mode": "DEMO"},
    )
    assert csv_resp.status_code == 200
    assert b"recorded_at" in csv_resp.content


def test_duplicate_telemetry_protection(client):
    fixed_ts = datetime.utcnow() - timedelta(seconds=2)
    body = _make_payload(recorded_at=fixed_ts, current_a=0.9)
    r1 = client.post("/api/v1/telemetry", json=body, headers={"X-API-Key": "test-secret-key"})
    assert r1.status_code == 200
    assert r1.json()["status"] == "accepted"

    r2 = client.post("/api/v1/telemetry", json=body, headers={"X-API-Key": "test-secret-key"})
    assert r2.status_code == 200
    assert r2.json()["status"] == "duplicate_skipped"


def test_flat_esp32_payload_and_usb_text_parser(client):
    from scripts.usb_bridge import parse_text_block

    sample_serial = [
        "SMART CLASSROOM READINGS",
        "Temperature: 28.40 C",
        "Humidity: 61.20 %",
        "LM393 Digital: 1",
        "ACS712 ADC: 2350",
        "ACS712 Output: 2.685 V",
    ]
    parsed = parse_text_block(sample_serial)
    assert parsed is not None
    assert parsed["temperature_c"] == pytest.approx(28.4)
    assert parsed["humidity_percent"] == pytest.approx(61.2)
    assert parsed["lm393_digital"] == 1
    assert parsed["acs712_output_voltage"] == pytest.approx(2.685)

    # Post flat JSON directly to /api/v1/telemetry (auto-activates LIVE mode)
    r = client.post("/api/v1/telemetry", json=parsed, headers={"X-API-Key": "test-secret-key"})
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "accepted"
    assert data["mode"] == "LIVE"
    assert data["power_w"] == pytest.approx(12.0, rel=0.05)  # |(2.685-2.5)/0.185| = 1.0A * 12V = 12W
    assert client.get("/api/v1/health").json()["active_mode"] == "LIVE"


def test_teacher_sms_whatsapp_notifications_on_free_classroom(client):
    # Configure teacher phone & preferences (secrets remain masked)
    r_cfg = client.post(
        "/api/v1/notifications/settings",
        json={
            "teacher_name": "Prof. Sharma",
            "teacher_phone": "+919876543210",
            "notify_channel": "WHATSAPP_TWILIO",
            "notify_on_free": True,
            "notify_on_presence": True,
            "notify_cooldown_sec": 300,
        },
    )
    assert r_cfg.status_code == 200

    # Trigger ACTIVE -> INACTIVE transition (classroom becomes FREE)
    t1 = datetime.utcnow() - timedelta(minutes=8)
    client.post(
        "/api/v1/telemetry",
        json=_make_payload(motion=True, current_a=1.0, recorded_at=t1),
        headers={"X-API-Key": "test-secret-key"},
    )
    t2 = t1 + timedelta(minutes=6)
    client.post(
        "/api/v1/telemetry",
        json=_make_payload(motion=False, current_a=0.05, recorded_at=t2),
        headers={"X-API-Key": "test-secret-key"},
    )

    notif_res = client.get("/api/v1/notifications", params={"mode": "LIVE"}).json()
    assert notif_res["config"]["teacher_phone_masked"] == "+91******3210"
    event_types = {log["event_type"] for log in notif_res["logs"]}
    assert "CLASSROOM_FREE" in event_types

    # Test manual test message endpoint (logs NOT_CONFIGURED cleanly when Twilio SID absent)
    test_res = client.post(
        "/api/v1/notifications/test",
        json={"classroom_code": "CR-101", "event_type": "CLASSROOM_FREE"},
    )
    assert test_res.status_code == 200
    assert test_res.json()["status"] == "NOT_CONFIGURED"
    assert "FREE" in test_res.json()["message_body"]


def test_camera_training_and_presence_text_trigger(client):
    import base64
    import io
    from PIL import Image, ImageDraw
    from backend.db import get_db_session
    from backend.models import NotificationLog

    with get_db_session() as db:
        db.query(NotificationLog).delete()

    def make_b64_img(with_person_shapes: bool) -> str:
        img = Image.new("RGB", (64, 48), (235, 238, 242))
        if with_person_shapes:
            draw = ImageDraw.Draw(img)
            draw.rectangle([16, 10, 30, 44], fill=(30, 50, 120))
            draw.rectangle([34, 12, 48, 44], fill=(120, 40, 40))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    client.delete("/api/v1/camera/reset", params={"classroom_code": "CR-101"})

    # Save 2 EMPTY and 2 STUDENTS_PRESENT training frames
    for _ in range(2):
        r_e = client.post(
            "/api/v1/camera/sample",
            json={"classroom_code": "CR-101", "label": "EMPTY", "image_base64": make_b64_img(False)},
        )
        assert r_e.status_code == 200
        r_p = client.post(
            "/api/v1/camera/sample",
            json={"classroom_code": "CR-101", "label": "STUDENTS_PRESENT", "image_base64": make_b64_img(True)},
        )
        assert r_p.status_code == 200

    train_res = client.post("/api/v1/camera/train", params={"classroom_code": "CR-101"}).json()
    assert train_res["trained"] is True
    assert train_res["train_accuracy"] >= 0.9

    # Detect students present via trained model -> triggers STUDENTS_PRESENT text
    det_res = client.post(
        "/api/v1/camera/detect",
        json={
            "classroom_code": "CR-101",
            "mode": "LIVE",
            "image_base64": make_b64_img(True),
            "send_alert": True,
        },
    ).json()
    assert det_res["students_present"] is True
    assert det_res["occupancy_status"] == "ACTIVE"
    assert det_res["model_used"] == "TRAINED_RANDOM_FOREST"
    assert det_res["teacher_notification"] is not None
    assert det_res["teacher_notification"]["event_type"] == "STUDENTS_PRESENT"


def test_live_hardware_scan_and_component_bind(client):
    bind_res = client.post(
        "/api/v1/hardware/component/bind",
        json={
            "classroom_code": "CR-101",
            "device_id": "ESP32_CLASSROOM_01",
            "dht_model": "DHT11",
            "lm393_role": "SOUND",
            "current_sensor_model": "ACS712_5A",
            "ldr_mode": "ANALOG",
            "sound_mode": "DIGITAL",
        },
    )
    assert bind_res.status_code == 200
    assert bind_res.json()["lm393_role"] == "SOUND"

    scan = client.get("/api/v1/hardware/scan", params={"classroom_code": "CR-101"}).json()
    assert scan["dht_model"] == "DHT11"
    assert scan["lm393_role"] == "SOUND"
    assert len(scan["components"]) == 5


def test_unconnected_adc_zero_and_online_device_priority(client):
    # Grounded/unconnected ACS712 pin (adc_raw=0, output_voltage=0.0) must not fabricate current
    r = client.post(
        "/api/v1/telemetry",
        json={
            "device_id": "ESP32_CLASSROOM_01",
            "mode": "LIVE",
            "temperature_c": 28.5,
            "humidity_percent": 80.0,
            "lm393_digital": 0,
            "acs712_adc_raw": 0,
            "acs712_output_voltage": 0.0,
            "wifi_ssid": "USB (COM9)",
            "ip_address": "USB:COM9",
        },
        headers={"X-API-Key": "test-secret-key"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["power_w"] is None

    # /api/v1/summary must pick the active ONLINE USB device first instead of seeded NEVER_CONNECTED row
    summary = client.get("/api/v1/summary", params={"mode": "LIVE"}).json()
    assert summary["esp32_connection_status"] == "ONLINE"
    assert summary["esp32_last_seen_at"] is not None

    latest = client.get("/api/v1/readings", params={"classroom_code": "CR-101", "mode": "LIVE", "limit": 1}).json()["readings"][0]
    assert latest["current_valid"] is False
    assert latest["current_a"] is None


def test_zero_offset_zero_and_live_snapshot(client):
    # Ensure DEMO mode initially, then ingest ESP32 packet with current_zero_offset_v=0.0
    client.post("/api/v1/settings/mode", json={"mode": "DEMO"})
    r = client.post(
        "/api/v1/telemetry",
        json={
            "device_id": "ESP32_CLASSROOM_01",
            "classroom_code": "CR-101",
            "mode": "LIVE",
            "temperature_c": 26.4,
            "humidity_percent": 58.0,
            "lm393_digital": 1,
            "acs712_adc_raw": 0,
            "acs712_output_voltage": 0.0,
            "current_zero_offset_v": 0.0,
            "wifi_ssid": "USB (COM5)",
            "ip_address": "USB:COM5",
        },
        headers={"X-API-Key": "test-secret-key"},
    )
    assert r.status_code == 200
    assert r.json()["mode"] == "LIVE"

    snap = client.get("/api/v1/live-snapshot", params={"classroom_code": "CR-101"})
    assert snap.status_code == 200
    data = snap.json()
    assert data["active_mode"] == "LIVE"
    assert data["live_device"]["connection_status"] == "ONLINE"
    assert len(data["readings"]) >= 1


def test_easy_in_ui_notification_channels(client, monkeypatch):
    sent_calls = []

    class _MockResp:
        status_code = 200
        text = "ok"

        def json(self):
            return {"ok": True}

    def _fake_post(url, **kwargs):
        sent_calls.append((url, kwargs))
        return _MockResp()

    monkeypatch.setattr("backend.services.notifications.requests.post", _fake_post)

    # 1. Zero-key ntfy.sh push alert configured purely from UI settings
    assert client.post(
        "/api/v1/notifications/settings",
        json={"notify_channel": "NTFY_PUSH", "ntfy_topic": "smartclass-test-topic"},
    ).status_code == 200
    r_ntfy = client.post("/api/v1/notifications/test", json={"classroom_code": "CR-101", "event_type": "MANUAL_TEST"})
    assert r_ntfy.status_code == 200
    assert r_ntfy.json()["status"] == "SENT"
    assert "ntfy.sh/smartclass-test-topic" in sent_calls[-1][0]

    # 2. Telegram bot configured purely from UI settings
    assert client.post(
        "/api/v1/notifications/settings",
        json={"notify_channel": "TELEGRAM_BOT", "telegram_bot_token": "123:ABC", "telegram_chat_id": "99999"},
    ).status_code == 200
    r_tg = client.post("/api/v1/notifications/test", json={"classroom_code": "CR-101", "event_type": "MANUAL_TEST"})
    assert r_tg.status_code == 200
    assert r_tg.json()["status"] == "SENT"
    assert "api.telegram.org/bot123:ABC/sendMessage" in sent_calls[-1][0]

    # 3. Webhook agent (Zapier / Make / n8n) configured purely from UI settings
    assert client.post(
        "/api/v1/notifications/settings",
        json={"notify_channel": "WEBHOOK", "notification_webhook_url": "https://hooks.example.com/trigger"},
    ).status_code == 200
    r_hook = client.post("/api/v1/notifications/test", json={"classroom_code": "CR-101", "event_type": "CLASSROOM_FREE"})
    assert r_hook.status_code == 200
    assert r_hook.json()["status"] == "SENT"
    assert sent_calls[-1][0] == "https://hooks.example.com/trigger"

    # 4. Telegram auto-detect Chat ID endpoint
    class _MockGetResp:
        status_code = 200

        def json(self):
            return {"ok": True, "result": [{"message": {"chat": {"id": 5551234, "username": "niyas_admin"}}}]}

    monkeypatch.setattr("requests.get", lambda url, **kw: _MockGetResp())
    monkeypatch.setattr("requests.post", _fake_post)
    det_tg = client.post(
        "/api/v1/notifications/telegram/detect-chat",
        json={"telegram_bot_token": "999:XYZ"},
    )
    assert det_tg.status_code == 200
    assert det_tg.json()["detected"] is True
    assert det_tg.json()["chat_id"] == "5551234"
    assert det_tg.json()["notify_channel"] == "TELEGRAM_BOT"
    assert det_tg.json()["test_sent"] is True


def test_camera_student_count_and_5sec_alerts(client, monkeypatch):
    from backend.db import get_db_session
    from backend.models import NotificationLog

    with get_db_session() as db:
        db.query(NotificationLog).delete()

    class _MockResp:
        status_code = 200
        text = "ok"

        def json(self):
            return {"ok": True}

    monkeypatch.setattr("backend.services.notifications.requests.post", lambda url, **kw: _MockResp())
    client.post(
        "/api/v1/notifications/settings",
        json={
            "notify_channel": "TELEGRAM_BOT",
            "telegram_bot_token": "123:ABC",
            "telegram_chat_id": "99999",
            "notify_cooldown_sec": 5,
            "notify_on_free": True,
            "notify_on_presence": True,
        },
    )

    # 3 students detected -> message includes count 3
    d_pres = client.post(
        "/api/v1/camera/detect",
        json={"classroom_code": "CR-101", "mode": "LIVE", "persons_detected": 3, "send_alert": True},
    )
    assert d_pres.status_code == 200
    body_p = d_pres.json()
    assert body_p["students_present"] is True
    assert body_p["teacher_notification"]["status"] == "SENT"
    assert "3 students PRESENT" in body_p["teacher_notification"]["message"]

    # 0 students detected -> immediately sends NO students (Count: 0)
    d_empty = client.post(
        "/api/v1/camera/detect",
        json={"classroom_code": "CR-101", "mode": "LIVE", "persons_detected": 0, "send_alert": True},
    )
    assert d_empty.status_code == 200
    body_e = d_empty.json()
    assert body_e["students_present"] is False
    assert body_e["occupancy_status"] == "INACTIVE"
    assert body_e["teacher_notification"]["event_type"] == "CLASSROOM_FREE"
    assert body_e["teacher_notification"]["status"] == "SENT"
    assert "NO students" in body_e["teacher_notification"]["message"]
    assert "Count: 0" in body_e["teacher_notification"]["message"]
