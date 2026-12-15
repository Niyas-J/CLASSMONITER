"""DEMO / SIMULATION mode telemetry generator.

Strictly isolated to `mode='DEMO'` rows so simulated data NEVER contaminates LIVE hardware data.
"""

from datetime import datetime, timedelta
import math
import random
from sqlalchemy.orm import Session

from backend.models import Classroom, Device, EnergyConsumption
from backend.schemas import (
    CurrentSensorPayload,
    DHT22Payload,
    LDRPayload,
    PIRPayload,
    SensorBundle,
    SoundPayload,
    TelemetryPayload,
)


def build_demo_payload(
    classroom: Classroom,
    scenario: str,
    timestamp: datetime,
    rng: random.Random | None = None,
) -> TelemetryPayload:
    """Create a realistic simulated ESP32 TelemetryPayload for the requested scenario."""
    r = rng or random.Random()
    hour = timestamp.hour + timestamp.minute / 60.0

    # Baseline diurnal classroom curves
    temp = 23.0 + 1.5 * math.sin((hour - 9.0) * math.pi / 12.0) + r.uniform(-0.3, 0.3)
    humidity = 50.0 + r.uniform(-2.5, 2.5)
    ldr_raw = int(2300 + r.uniform(-120, 120))
    lux = round((ldr_raw / 4095.0) * 650.0, 1)
    sound_raw = int(1450 + r.uniform(-150, 200))
    db_est = round(48.0 + (sound_raw / 4095.0) * 28.0, 1)
    motion = True
    current_a = round(0.85 + r.uniform(-0.08, 0.08), 4)  # ~10.2W on 12V bench test
    dht_status = "OK"
    curr_status = "OK"

    if scenario == "empty_waste":
        motion = False
        sound_raw = int(820 + r.uniform(-40, 40))
        db_est = round(34.0 + r.uniform(-1.5, 1.5), 1)
        current_a = round(1.45 + r.uniform(-0.05, 0.08), 4)  # ~17.4W left on while empty
    elif scenario == "energy_spike_anomaly":
        motion = False
        sound_raw = int(950 + r.uniform(-50, 50))
        db_est = 37.5
        current_a = round(3.85 + r.uniform(-0.1, 0.25), 4)  # ~46W sudden spike!
    elif scenario == "hot_humid_noisy":
        temp = round(30.8 + r.uniform(-0.4, 0.6), 2)
        humidity = round(74.5 + r.uniform(-1.5, 2.0), 2)
        sound_raw = int(3100 + r.uniform(-150, 200))
        db_est = round(78.5 + r.uniform(-2.0, 3.0), 1)
        motion = True
        current_a = round(1.95 + r.uniform(-0.05, 0.05), 4)
    elif scenario == "dim_lighting":
        ldr_raw = int(580 + r.uniform(-80, 80))
        lux = round((ldr_raw / 4095.0) * 650.0, 1)
        motion = True
        current_a = round(0.55 + r.uniform(-0.05, 0.05), 4)
    elif scenario == "sensor_disconnect":
        dht_status = "DISCONNECTED_OR_NAN"
        temp = None  # type: ignore[assignment]
        humidity = None  # type: ignore[assignment]
        curr_status = "NOT_CONNECTED"
        current_a = None  # type: ignore[assignment]

    return TelemetryPayload(
        device_id=f"DEMO-{classroom.code}-01",
        classroom_code=classroom.code,
        board_type="ESP32-DevKit-V1 (SIMULATED)",
        firmware_version="1.0.0-demo",
        wifi_ssid="Campus-IoT-Demo",
        wifi_rssi=-54 + r.randint(-4, 4),
        ip_address="192.168.1.199",
        uptime_sec=int((timestamp - datetime(2026, 1, 1)).total_seconds()) % 864000,
        recorded_at=timestamp,
        pin_config={
            "dht22_gpio": 4,
            "pir_gpio": 27,
            "ldr_adc1_gpio": 34,
            "sound_adc1_gpio": 35,
            "current_adc1_gpio": 32,
        },
        diagnostics={"simulated": True, "scenario": scenario},
        sensors=SensorBundle(
            dht22=DHT22Payload(status=dht_status, temperature_c=temp, humidity_pct=humidity),
            ldr=LDRPayload(
                mode="ANALOG",
                raw_adc=ldr_raw,
                voltage_mv=round((ldr_raw / 4095.0) * 3300.0, 1),
                estimated_lux=lux,
            ),
            sound=SoundPayload(
                mode="ANALOG",
                raw_adc=sound_raw,
                peak_to_peak_mv=round((sound_raw / 4095.0) * 3300.0, 1),
                estimated_db=db_est,
            ),
            pir=PIRPayload(motion_detected=motion, raw_state=1 if motion else 0),
            current=CurrentSensorPayload(
                model="ACS712_5A",
                raw_adc=2048 + int((current_a or 0.0) * 230),
                current_a=current_a,
                zero_offset_mv=1650.0,
                sensor_status=curr_status,
            ),
        ),
    )


def seed_demo_baseline(db: Session, classroom: Classroom, process_fn, count: int = 48) -> int:
    """Populate realistic DEMO baseline readings so charts & Isolation Forest work immediately."""
    existing = (
        db.query(EnergyConsumption)
        .filter(EnergyConsumption.classroom_id == classroom.id, EnergyConsumption.mode == "DEMO")
        .count()
    )
    if existing >= count:
        return 0

    rng = random.Random(42)
    now = datetime.utcnow()
    created = 0
    for i in range(count, 0, -1):
        ts = now - timedelta(minutes=i * 15)
        hour = ts.hour
        payload = build_demo_payload(classroom, "normal_occupied", ts, rng)
        # Daytime hours mostly occupied; late evening/early morning unoccupied idle
        if not (8 <= hour <= 17):
            payload.sensors.pir.motion_detected = False
            payload.sensors.pir.raw_state = 0
            payload.sensors.current.current_a = round(0.05 + rng.uniform(0.0, 0.03), 4)
            payload.sensors.sound.raw_adc = 650
            payload.sensors.sound.estimated_db = 33.0

        process_fn(db, payload, mode="DEMO", commit_each=False, notify=False)
        created += 1

    # Ensure demo device exists
    demo_dev = db.query(Device).filter(Device.device_id == f"DEMO-{classroom.code}-01").first()
    if demo_dev:
        demo_dev.mode = "DEMO"
    return created
