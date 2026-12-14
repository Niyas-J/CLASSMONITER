"""Electrical calibration specs, power computation, and energy integration.

Never fabricates voltage, power, or kWh when current or supply voltage is unavailable.
"""

from dataclasses import dataclass
from datetime import datetime
from sqlalchemy.orm import Session

from backend.models import Classroom, EnergyConsumption


@dataclass(frozen=True)
class CurrentSensorSpec:
    """Physical sensitivity and rating specifications by sensor model."""

    model: str
    description: str
    sensitivity_mv_per_a: float
    max_current_a: float
    supply_notes: str


CURRENT_SENSOR_SPECS: dict[str, CurrentSensorSpec] = {
    "ACS712_5A": CurrentSensorSpec(
        model="ACS712_5A",
        description="ACS712-05B Hall-Effect (±5A)",
        sensitivity_mv_per_a=185.0,
        max_current_a=5.0,
        supply_notes="5V module Vcc; use 10k/20k voltage divider before ESP32 ADC1 (3.3V max).",
    ),
    "ACS712_20A": CurrentSensorSpec(
        model="ACS712_20A",
        description="ACS712-20A Hall-Effect (±20A)",
        sensitivity_mv_per_a=100.0,
        max_current_a=20.0,
        supply_notes="5V module Vcc; use voltage divider before ESP32 ADC1 (3.3V max).",
    ),
    "ACS712_30A": CurrentSensorSpec(
        model="ACS712_30A",
        description="ACS712-30A Hall-Effect (±30A)",
        sensitivity_mv_per_a=66.0,
        max_current_a=30.0,
        supply_notes="5V module Vcc; use voltage divider before ESP32 ADC1 (3.3V max).",
    ),
    "SCT013_30A": CurrentSensorSpec(
        model="SCT013_30A",
        description="SCT-013-030 Non-Invasive AC CT Clamp (30A / 1V)",
        sensitivity_mv_per_a=33.33,
        max_current_a=30.0,
        supply_notes="Galvanically isolated AC clamp with 1.65V mid-rail DC bias circuit on ADC1.",
    ),
    "INA219_DC": CurrentSensorSpec(
        model="INA219_DC",
        description="INA219 I2C High-Side DC Current/Power Sensor (0–26V)",
        sensitivity_mv_per_a=0.0,
        max_current_a=3.2,
        supply_notes="Ideal for 5V/12V DC bench demo via I2C (SDA=GPIO21, SCL=GPIO22).",
    ),
    "UNCONFIGURED": CurrentSensorSpec(
        model="UNCONFIGURED",
        description="Current sensor not yet selected or connected",
        sensitivity_mv_per_a=0.0,
        max_current_a=0.0,
        supply_notes="Select actual sensor model in System Settings and ESP32 config.h.",
    ),
}


def compute_electrical_metrics(
    db: Session,
    classroom: Classroom,
    current_a: float | None,
    current_valid: bool,
    recorded_at: datetime,
    mode: str,
) -> tuple[float | None, float | None, float, float]:
    """Compute voltage_v, power_w, interval energy_wh_delta, and cumulative_kwh.

    Returns:
        (voltage_v, power_w, energy_wh_delta, cumulative_kwh)
    """
    last_energy = (
        db.query(EnergyConsumption)
        .filter(EnergyConsumption.classroom_id == classroom.id, EnergyConsumption.mode == mode)
        .order_by(EnergyConsumption.recorded_at.desc(), EnergyConsumption.id.desc())
        .first()
    )
    prev_cumulative_kwh = float(last_energy.cumulative_kwh) if last_energy else 0.0

    if not current_valid or current_a is None or classroom.nominal_voltage_v <= 0:
        return None, None, 0.0, prev_cumulative_kwh

    voltage_v = round(float(classroom.nominal_voltage_v), 2)
    pf = float(classroom.power_factor) if classroom.supply_type == "AC" else 1.0
    power_w = round(voltage_v * float(current_a) * pf, 3)

    # Integrate energy using time elapsed since last valid energy interval (capped at 10 min to avoid huge jumps after downtime)
    energy_wh_delta = 0.0
    if last_energy and last_energy.power_w is not None:
        dt_sec = (recorded_at - last_energy.recorded_at).total_seconds()
        if 0 < dt_sec <= 600:
            avg_power_w = (float(last_energy.power_w) + power_w) / 2.0
            energy_wh_delta = round(avg_power_w * (dt_sec / 3600.0), 6)

    cumulative_kwh = round(prev_cumulative_kwh + (energy_wh_delta / 1000.0), 6)
    return voltage_v, power_w, energy_wh_delta, cumulative_kwh
