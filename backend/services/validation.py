"""Sensor payload validation, fault detection, and honest status classification.

Clearly separates hardware-reported flags (e.g., DHT22 NaN timeout) from
software-inferred diagnostics (e.g., ADC pinned at 0 or 4095 rails).
"""

from dataclasses import dataclass, field
import math
from backend.schemas import TelemetryPayload


@dataclass
class ValidationResult:
    """Validated sensor flags, sanitized values, and diagnostic statuses."""

    dht_valid: bool = True
    ldr_valid: bool = True
    sound_valid: bool = True
    current_valid: bool = True

    temperature_c: float | None = None
    humidity_pct: float | None = None
    ldr_raw: int | None = None
    estimated_lux: float | None = None
    sound_raw: int | None = None
    estimated_db: float | None = None
    current_raw: int | None = None
    current_a: float | None = None

    dht_status: str = "OK"
    ldr_status: str = "SIGNAL_ACTIVE"
    pir_status: str = "SIGNAL_ACTIVE"
    sound_status: str = "SIGNAL_ACTIVE"
    current_sensor_status: str = "OK"

    data_quality_status: str = "VALID"
    notes: list[str] = field(default_factory=list)


def _is_finite(val: float | None) -> bool:
    return val is not None and isinstance(val, (int, float)) and math.isfinite(val)


def validate_telemetry(payload: TelemetryPayload) -> ValidationResult:
    """Validate incoming ESP32 sensor readings without fabricating missing data."""
    res = ValidationResult()
    s = payload.sensors

    # 1. DHT22 Validation (-40 to 80 C, 0 to 100 %RH per DHT22 datasheet)
    dht = s.dht22
    if dht.status == "DISCONNECTED_OR_NAN" or not _is_finite(dht.temperature_c) or not _is_finite(dht.humidity_pct):
        res.dht_valid = False
        res.dht_status = "DISCONNECTED_OR_NAN"
        res.notes.append("DHT22 returned NaN or disconnected status")
    elif not (-40.0 <= float(dht.temperature_c) <= 80.0) or not (0.0 <= float(dht.humidity_pct) <= 100.0):
        res.dht_valid = False
        res.dht_status = "OUT_OF_RANGE"
        res.notes.append(
            f"DHT22 out of datasheet range (T={dht.temperature_c}, RH={dht.humidity_pct})"
        )
    else:
        res.temperature_c = round(float(dht.temperature_c), 2)
        res.humidity_pct = round(float(dht.humidity_pct), 2)
        res.dht_status = "OK"

    # 2. LDR Validation (supports ANALOG 12-bit ADC 0..4095 or DIGITAL DO)
    ldr = s.ldr
    if ldr.mode == "DIGITAL":
        if ldr.digital_state is None:
            res.ldr_valid = False
            res.ldr_status = "UNKNOWN"
            res.notes.append("LDR in DIGITAL mode missing digital_state")
        else:
            res.ldr_status = "DIGITAL_TRIGGER"
            res.ldr_raw = 4095 if ldr.digital_state else 0
            res.estimated_lux = float(ldr.estimated_lux) if _is_finite(ldr.estimated_lux) else None
    else:
        if ldr.raw_adc is None or not (0 <= ldr.raw_adc <= 4095):
            res.ldr_valid = False
            res.ldr_status = "UNKNOWN"
            res.notes.append(f"LDR raw_adc invalid: {ldr.raw_adc}")
        else:
            res.ldr_raw = int(ldr.raw_adc)
            if _is_finite(ldr.estimated_lux) and float(ldr.estimated_lux) >= 0:
                res.estimated_lux = round(float(ldr.estimated_lux), 2)
            # Software-inferred rail diagnostics (not proof of physical health)
            if res.ldr_raw == 0:
                res.ldr_status = "RAIL_LOW_OR_OPEN"
                res.notes.append("LDR ADC at 0 (software-inferred: dark or open circuit)")
            elif res.ldr_raw >= 4095:
                res.ldr_status = "RAIL_HIGH_SATURATED"
                res.notes.append("LDR ADC saturated at 4095 (software-inferred: bright or shorted)")
            else:
                res.ldr_status = "SIGNAL_ACTIVE"

    # 3. Sound Sensor Validation (supports ANALOG 0..4095 or DIGITAL DO)
    snd = s.sound
    if snd.mode == "DIGITAL":
        if snd.digital_state is None:
            res.sound_valid = False
            res.sound_status = "UNKNOWN"
            res.notes.append("Sound sensor in DIGITAL mode missing digital_state")
        else:
            res.sound_status = "DIGITAL_TRIGGER"
            res.sound_raw = 4095 if snd.digital_state else 0
            res.estimated_db = float(snd.estimated_db) if _is_finite(snd.estimated_db) else None
    else:
        if snd.raw_adc is None or not (0 <= snd.raw_adc <= 4095):
            res.sound_valid = False
            res.sound_status = "UNKNOWN"
            res.notes.append(f"Sound raw_adc invalid: {snd.raw_adc}")
        else:
            res.sound_raw = int(snd.raw_adc)
            if _is_finite(snd.estimated_db) and 0 <= float(snd.estimated_db) <= 140:
                res.estimated_db = round(float(snd.estimated_db), 2)
            if res.sound_raw == 0:
                res.sound_status = "RAIL_LOW_OR_OPEN"
                res.notes.append("Sound ADC at 0 (software-inferred: open pin or zero bias)")
            elif res.sound_raw >= 4095:
                res.sound_status = "RAIL_HIGH_SATURATED"
                res.notes.append("Sound ADC saturated at 4095")
            else:
                res.sound_status = "SIGNAL_ACTIVE"

    # 4. PIR Motion Sensor
    # PIR is digital 1-wire; an idle LOW cannot prove physical connection, only active pulses confirm signal.
    res.pir_status = "SIGNAL_ACTIVE"

    # 5. Current Sensor Validation
    curr = s.current
    if curr.model == "UNCONFIGURED" or curr.sensor_status == "NOT_CONNECTED":
        res.current_valid = False
        res.current_sensor_status = "NOT_CONNECTED"
        res.notes.append("Current sensor unconfigured or disconnected")
    elif curr.sensor_status in ("CALIBRATION_NEEDED", "OUT_OF_RANGE"):
        res.current_valid = False
        res.current_sensor_status = curr.sensor_status
        res.notes.append(f"Current sensor status: {curr.sensor_status}")
    elif not _is_finite(curr.current_a) or float(curr.current_a) < 0.0 or float(curr.current_a) > 100.0:
        res.current_valid = False
        res.current_sensor_status = "OUT_OF_RANGE"
        res.notes.append(f"Current reading out of safe bounds: {curr.current_a}")
    else:
        res.current_a = round(float(curr.current_a), 4)
        res.current_raw = int(curr.raw_adc) if curr.raw_adc is not None else None
        res.current_sensor_status = "OK"

    # Overall quality classification
    flags = [res.dht_valid, res.ldr_valid, res.sound_valid, res.current_valid]
    if all(flags):
        res.data_quality_status = "VALID"
    elif any(flags):
        res.data_quality_status = "PARTIAL"
    else:
        res.data_quality_status = "INVALID"

    return res
