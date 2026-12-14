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
