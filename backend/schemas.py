"""Pydantic schemas for ESP32 telemetry ingestion and dashboard API responses."""

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


# ------------------------------------------------------------------------------
# ESP32 Hardware Telemetry Input Schemas
# ------------------------------------------------------------------------------

class DHT22Payload(BaseModel):
    """DHT22 digital temperature & humidity reading."""

    status: Literal["OK", "DISCONNECTED_OR_NAN", "OUT_OF_RANGE", "UNKNOWN"] = "OK"
    temperature_c: float | None = None
    humidity_pct: float | None = None


class LDRPayload(BaseModel):
    """LDR light intensity reading (supports analog ADC1 or digital DO)."""

    mode: Literal["ANALOG", "DIGITAL"] = "ANALOG"
    raw_adc: int | None = None
    voltage_mv: float | None = None
    digital_state: bool | None = None
    estimated_lux: float | None = None


class SoundPayload(BaseModel):
    """Sound sensor reading (supports analog envelope/peak or digital DO)."""

    mode: Literal["ANALOG", "DIGITAL"] = "ANALOG"
    raw_adc: int | None = None
    peak_to_peak_mv: float | None = None
    digital_state: bool | None = None
    estimated_db: float | None = None


class PIRPayload(BaseModel):
    """PIR passive infrared motion sensor (presence/movement only, not headcount)."""

    motion_detected: bool = False
    raw_state: int | None = None


class CurrentSensorPayload(BaseModel):
    """Current sensor reading with model metadata for honest calibration."""

    model: Literal[
        "ACS712_5A",
        "ACS712_20A",
        "ACS712_30A",
        "SCT013_30A",
        "INA219_DC",
        "UNCONFIGURED",
    ] = "ACS712_5A"
    raw_adc: int | None = None
    voltage_mv: float | None = None
    current_a: float | None = None
    zero_offset_mv: float | None = None
    sensor_status: Literal[
        "OK",
        "CALIBRATION_NEEDED",
        "OUT_OF_RANGE",
        "NOT_CONNECTED",
        "UNKNOWN",
    ] = "OK"


class SensorBundle(BaseModel):
    """All physical sensor payloads from an ESP32 node."""

    dht22: DHT22Payload = Field(default_factory=DHT22Payload)
    ldr: LDRPayload = Field(default_factory=LDRPayload)
    sound: SoundPayload = Field(default_factory=SoundPayload)
    pir: PIRPayload = Field(default_factory=PIRPayload)
    current: CurrentSensorPayload = Field(default_factory=CurrentSensorPayload)


class TelemetryPayload(BaseModel):
    """JSON payload sent by ESP32 via HTTP POST /api/v1/telemetry."""

    device_id: str = Field(..., min_length=2, max_length=64)
    classroom_code: str = Field(default="CR-101", min_length=2, max_length=32)
    board_type: str = Field(default="ESP32-DevKit-V1", max_length=64)
    firmware_version: str = Field(default="1.0.0", max_length=32)
    wifi_ssid: str | None = Field(default=None, max_length=64)
    wifi_rssi: int | None = None
    ip_address: str | None = Field(default=None, max_length=45)
    uptime_sec: int = Field(default=0, ge=0)
    recorded_at: datetime | None = None
    pin_config: dict[str, Any] | None = None
    diagnostics: dict[str, Any] | None = None
    sensors: SensorBundle


class FlatTelemetryPayload(BaseModel):
    """Flat JSON format sent by compact ESP32 sketches or USB serial bridge."""

    device_id: str = Field(default="ESP32_CLASSROOM_01", min_length=2, max_length=64)
    classroom_code: str = Field(default="CR-101", min_length=2, max_length=32)
    mode: str | None = "LIVE"
    temperature_c: float | None = None
    humidity_percent: float | None = None
    humidity_pct: float | None = None
    lm393_digital: int | None = None
    ldr_raw: int | None = None
    sound_raw: int | None = None
    pir_motion: bool | None = None
    acs712_adc_raw: int | None = None
    acs712_output_voltage: float | None = None
    current_a: float | None = None
    current_zero_offset_v: float | None = Field(default=2.50, ge=0.0, le=5.5)
    current_sensitivity_v_per_a: float | None = Field(default=0.185, gt=0.01, le=1.0)
    wifi_ssid: str | None = None
    wifi_rssi: int | None = None
    ip_address: str | None = None
    uptime_sec: int = 0
    recorded_at: datetime | None = None


def normalize_flat_payload(flat: FlatTelemetryPayload, lm393_role: str = "PIR") -> TelemetryPayload:
    """Convert a flat ESP32 JSON payload into the canonical TelemetryPayload."""
    hum = flat.humidity_percent if flat.humidity_percent is not None else flat.humidity_pct
    dht_ok = flat.temperature_c is not None and hum is not None

    # Compute calibrated ACS712 current (A) from reconstructed 5V sensor output if current_a omitted
    zero_v = float(flat.current_zero_offset_v) if flat.current_zero_offset_v is not None else 2.50
    sens_v = float(flat.current_sensitivity_v_per_a) if flat.current_sensitivity_v_per_a is not None else 0.185
    computed_current_a = flat.current_a
    curr_status = "OK"
    if computed_current_a is None:
        raw_adc_disconnected = flat.acs712_adc_raw is not None and int(flat.acs712_adc_raw) <= 20
        volt_disconnected = (
            flat.acs712_output_voltage is not None and float(flat.acs712_output_voltage) < 0.40
        )
        if raw_adc_disconnected or volt_disconnected:
            computed_current_a = None
            curr_status = "NOT_CONNECTED"
        elif flat.acs712_output_voltage is not None:
            delta_v = abs(float(flat.acs712_output_voltage) - zero_v)
            raw_a = delta_v / sens_v
            computed_current_a = 0.0 if raw_a < 0.04 else round(raw_a, 4)
        else:
            curr_status = "NOT_CONNECTED"

    # Map LM393 digital comparator to its configured component role (PIR, SOUND, or LDR)
    if flat.ldr_raw is not None:
        ldr_payload = LDRPayload(mode="ANALOG", raw_adc=flat.ldr_raw)
    elif flat.lm393_digital is not None and lm393_role == "LDR":
        ldr_payload = LDRPayload(mode="DIGITAL", digital_state=bool(flat.lm393_digital))
    else:
        ldr_payload = LDRPayload(mode="ANALOG", raw_adc=None)

    if flat.sound_raw is not None:
        sound_payload = SoundPayload(mode="ANALOG", raw_adc=flat.sound_raw)
    elif flat.lm393_digital is not None and lm393_role == "SOUND":
        sound_payload = SoundPayload(mode="DIGITAL", digital_state=bool(flat.lm393_digital))
    else:
        sound_payload = SoundPayload(mode="ANALOG", raw_adc=None)

    if flat.pir_motion is not None:
        motion_bool = bool(flat.pir_motion)
    elif flat.lm393_digital is not None and lm393_role == "PIR":
        motion_bool = bool(flat.lm393_digital)
    else:
        motion_bool = False

    return TelemetryPayload(
        device_id=flat.device_id,
        classroom_code=flat.classroom_code,
        board_type="ESP32-DevKit-V1",
        firmware_version="1.1.0-fast",
        wifi_ssid=flat.wifi_ssid,
        wifi_rssi=flat.wifi_rssi,
        ip_address=flat.ip_address,
        uptime_sec=flat.uptime_sec,
        recorded_at=flat.recorded_at,
        pin_config={"dht11_gpio": 4, "lm393_gpio": 27, "acs712_gpio": 34},
        diagnostics={"source": "flat_esp32_payload", "lm393_digital": flat.lm393_digital},
        sensors=SensorBundle(
            dht22=DHT22Payload(
                status="OK" if dht_ok else "DISCONNECTED_OR_NAN",
                temperature_c=flat.temperature_c,
                humidity_pct=hum,
            ),
            ldr=ldr_payload,
            sound=sound_payload,
            pir=PIRPayload(motion_detected=motion_bool, raw_state=1 if motion_bool else 0),
            current=CurrentSensorPayload(
                model="ACS712_5A",
                raw_adc=flat.acs712_adc_raw,
                voltage_mv=(
                    round(float(flat.acs712_output_voltage) * 1000.0, 1)
                    if flat.acs712_output_voltage is not None
                    else None
                ),
                current_a=computed_current_a,
                zero_offset_mv=round(zero_v * 1000.0, 1),
                sensor_status=curr_status,
            ),
        ),
    )


class HeartbeatPayload(BaseModel):
    """Lightweight connectivity heartbeat from ESP32."""

    device_id: str = Field(..., min_length=2, max_length=64)
    classroom_code: str = Field(default="CR-101", min_length=2, max_length=32)
    wifi_ssid: str | None = None
    wifi_rssi: int | None = None
    ip_address: str | None = None
    uptime_sec: int = Field(default=0, ge=0)
    firmware_version: str | None = None
    diagnostics: dict[str, Any] | None = None


# ------------------------------------------------------------------------------
# Settings & Control Schemas
# ------------------------------------------------------------------------------

class ModeUpdateRequest(BaseModel):
    """Switch safely between LIVE hardware mode and DEMO simulation mode."""

    mode: Literal["LIVE", "DEMO"]


class ClassroomUpdateRequest(BaseModel):
    """Editable classroom thresholds, electrical config, and occupancy timeout."""

    name: str | None = None
    building: str | None = None
    floor: str | None = None
    capacity: int | None = Field(default=None, ge=1, le=1000)
    nominal_voltage_v: float | None = Field(default=None, ge=0.0, le=500.0)
    supply_type: Literal["DC", "AC"] | None = None
    power_factor: float | None = Field(default=None, ge=0.1, le=1.0)
    standby_power_threshold_w: float | None = Field(default=None, ge=0.0, le=5000.0)
    comfort_temp_min: float | None = Field(default=None, ge=0.0, le=50.0)
    comfort_temp_max: float | None = Field(default=None, ge=0.0, le=50.0)
    comfort_humidity_min: float | None = Field(default=None, ge=0.0, le=100.0)
    comfort_humidity_max: float | None = Field(default=None, ge=0.0, le=100.0)
    comfort_lux_min: float | None = Field(default=None, ge=0.0, le=5000.0)
    ldr_raw_min: int | None = Field(default=None, ge=0, le=4095)
    noise_raw_threshold: int | None = Field(default=None, ge=0, le=4095)
    noise_db_threshold: float | None = Field(default=None, ge=20.0, le=130.0)
    occupancy_timeout_sec: int | None = Field(default=None, ge=15, le=3600)


class DemoScenarioRequest(BaseModel):
    """Trigger specific realistic classroom scenarios in DEMO mode."""

    classroom_code: str = "CR-101"
    scenario: Literal[
        "normal_occupied",
        "empty_waste",
        "energy_spike_anomaly",
        "hot_humid_noisy",
        "dim_lighting",
        "sensor_disconnect",
    ] = "normal_occupied"
    ticks: int = Field(default=1, ge=1, le=200)


class ClassroomCreateRequest(BaseModel):
    """Register a new classroom node in the campus fleet."""

    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    building: str = Field(default="Engineering Block A", max_length=120)
    floor: str = Field(default="1st Floor", max_length=32)
    capacity: int = Field(default=60, ge=1, le=1000)
    nominal_voltage_v: float = Field(default=12.0, ge=0.0, le=500.0)
    supply_type: Literal["DC", "AC"] = "DC"
    standby_power_threshold_w: float = Field(default=1.5, ge=0.0, le=5000.0)
    device_id: str | None = Field(default=None, max_length=64)
    current_sensor_model: Literal[
        "ACS712_5A",
        "ACS712_20A",
        "ACS712_30A",
        "SCT013_30A",
        "INA219_DC",
        "UNCONFIGURED",
    ] = "ACS712_5A"


class SystemTariffRequest(BaseModel):
    """Update tariff, currency, ML sensitivity, collection interval, and theme."""

    electricity_tariff_per_kwh: float | None = Field(default=None, ge=0.0, le=1000.0)
    currency_symbol: str | None = Field(default=None, min_length=1, max_length=8)
    ai_contamination: float | None = Field(default=None, ge=0.01, le=0.25)
    telemetry_interval_sec: int | None = Field(default=None, ge=1, le=3600)
    ui_theme: Literal["Apple Light", "Midnight Slate"] | None = None


class DeviceRegisterRequest(BaseModel):
    """Register or reassign an ESP32 hardware device to a single classroom."""

    device_id: str = Field(..., min_length=2, max_length=64)
    classroom_code: str = Field(..., min_length=2, max_length=32)
    board_type: str = Field(default="ESP32-DevKit-V1", max_length=64)
    firmware_version: str = Field(default="1.0.0", max_length=32)
    current_sensor_model: Literal[
        "ACS712_5A",
        "ACS712_20A",
        "ACS712_30A",
        "SCT013_30A",
        "INA219_DC",
        "UNCONFIGURED",
    ] = "ACS712_5A"
    ldr_mode: Literal["ANALOG", "DIGITAL"] = "ANALOG"
    sound_mode: Literal["ANALOG", "DIGITAL"] = "ANALOG"


class AssistantQueryRequest(BaseModel):
    """Question submitted to the grounded AI Classroom Assistant."""

    question: str = Field(..., min_length=1, max_length=500)
    classroom_code: str | None = None
    mode: Literal["LIVE", "DEMO"] | None = None


class TeacherNotificationConfigRequest(BaseModel):
    """Teacher SMS / WhatsApp / Push / Webhook alert configuration."""

    teacher_name: str | None = Field(default=None, max_length=80)
    teacher_phone: str | None = Field(default=None, max_length=32)
    notify_channel: Literal[
        "NTFY_PUSH",
        "WHATSAPP_CALLMEBOT",
        "TELEGRAM_BOT",
        "WEBHOOK",
        "WHATSAPP_TWILIO",
        "SMS_TWILIO",
        "DISABLED",
    ] | None = None
    notify_on_free: bool | None = None
    notify_on_presence: bool | None = None
    notify_on_idle_waste: bool | None = None
    notify_cooldown_sec: int | None = Field(default=None, ge=10, le=86400)
    ntfy_topic: str | None = Field(default=None, max_length=128)
    callmebot_api_key: str | None = Field(default=None, max_length=128)
    telegram_bot_token: str | None = Field(default=None, max_length=160)
    telegram_chat_id: str | None = Field(default=None, max_length=64)
    notification_webhook_url: str | None = Field(default=None, max_length=512)


class TestNotificationRequest(BaseModel):
    """Trigger an immediate test SMS / WhatsApp alert to the configured teacher."""

    classroom_code: str = "CR-101"
    event_type: Literal["CLASSROOM_FREE", "STUDENTS_PRESENT", "IDLE_ENERGY_WASTE", "MANUAL_TEST"] = "CLASSROOM_FREE"


class TelegramDetectRequest(BaseModel):
    """Auto-detect Telegram Chat ID from bot updates and connect Telegram alerts."""

    telegram_bot_token: str | None = Field(default=None, max_length=160)


class CameraSampleRequest(BaseModel):
    """Labeled camera frame uploaded for training student presence detection."""

    classroom_code: str = "CR-101"
    label: Literal["EMPTY", "STUDENTS_PRESENT"]
    image_base64: str = Field(..., min_length=20)


class CameraDetectRequest(BaseModel):
    """Live camera detection request (frame image and/or browser person count)."""

    classroom_code: str = "CR-101"
    mode: Literal["LIVE", "DEMO"] | None = None
    image_base64: str | None = None
    persons_detected: int | None = Field(default=None, ge=0, le=500)
    send_alert: bool = True


class HardwareComponentBindRequest(BaseModel):
    """Connect / map a detected hardware component to a classroom device slot."""

    classroom_code: str = "CR-101"
    device_id: str = "ESP32_CLASSROOM_01"
    dht_model: Literal["DHT11", "DHT22", "NOT_CONNECTED"] = "DHT11"
    lm393_role: Literal["PIR", "SOUND", "LDR", "NOT_CONNECTED"] = "PIR"
    current_sensor_model: Literal[
        "ACS712_5A",
        "ACS712_20A",
        "ACS712_30A",
        "SCT013_30A",
        "INA219_DC",
        "UNCONFIGURED",
    ] = "ACS712_5A"
    ldr_mode: Literal["ANALOG", "DIGITAL"] = "ANALOG"
    sound_mode: Literal["ANALOG", "DIGITAL"] = "DIGITAL"
    pin_config: dict[str, int] | None = None
