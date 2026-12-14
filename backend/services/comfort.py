"""Indicative Classroom Comfort Score calculation (project metric, not a certified standard)."""

from dataclasses import dataclass
from backend.models import Classroom


COMFORT_DISCLAIMER = (
    "Indicative project comfort metric (0–100) computed from classroom Temperature, "
    "Humidity, and Light Intensity thresholds. Not a certified ASHRAE 55 or ISO 7730 standard."
)


@dataclass
class ComfortBreakdown:
    """Detailed breakdown of classroom comfort contributions."""

    overall_score: float | None
    status: str
    temp_score: float | None
    humidity_score: float | None
    light_score: float | None
    weights: dict[str, float]
    suggestions: list[str]
    disclaimer: str = COMFORT_DISCLAIMER


def _band_score(value: float, low: float, high: float, falloff_span: float) -> float:
    """Return 100.0 inside [low, high], decaying linearly outside over falloff_span."""
    if low <= value <= high:
        return 100.0
    distance = (low - value) if value < low else (value - high)
    return round(max(0.0, 100.0 * (1.0 - distance / max(falloff_span, 0.1))), 1)


def _min_threshold_score(value: float, target_min: float, falloff_span: float) -> float:
    """Return 100.0 when value >= target_min, decaying linearly below."""
    if value >= target_min:
        return 100.0
    return round(max(0.0, 100.0 * (1.0 - (target_min - value) / max(falloff_span, 0.1))), 1)


def compute_comfort_score(
    classroom: Classroom,
    temperature_c: float | None,
    humidity_pct: float | None,
    ldr_raw: int | None,
    estimated_lux: float | None,
) -> ComfortBreakdown:
    """Compute weighted comfort score (Temp 45%, Humidity 30%, Light 25%)."""
    weights = {"temperature": 0.45, "humidity": 0.30, "light": 0.25}
    suggestions: list[str] = []

    temp_score: float | None = None
    humidity_score: float | None = None
    light_score: float | None = None

    if temperature_c is not None:
        temp_score = _band_score(
            temperature_c,
            float(classroom.comfort_temp_min),
            float(classroom.comfort_temp_max),
            falloff_span=10.0,
        )
        if temperature_c > float(classroom.comfort_temp_max):
            suggestions.append(
                f"Temperature ({temperature_c:.1f}°C) exceeds {classroom.comfort_temp_max:.1f}°C — increase ventilation or cooling."
            )
        elif temperature_c < float(classroom.comfort_temp_min):
            suggestions.append(
                f"Temperature ({temperature_c:.1f}°C) is below {classroom.comfort_temp_min:.1f}°C — reduce excess cooling or check airflow."
            )

    if humidity_pct is not None:
        humidity_score = _band_score(
            humidity_pct,
            float(classroom.comfort_humidity_min),
            float(classroom.comfort_humidity_max),
            falloff_span=30.0,
        )
        if humidity_pct > float(classroom.comfort_humidity_max):
            suggestions.append(
                f"Humidity ({humidity_pct:.1f}%) is above {classroom.comfort_humidity_max:.1f}% — improve air circulation or dehumidification."
            )
        elif humidity_pct < float(classroom.comfort_humidity_min):
            suggestions.append(
                f"Humidity ({humidity_pct:.1f}%) is below {classroom.comfort_humidity_min:.1f}% — air may feel dry."
            )

    if estimated_lux is not None:
        light_score = _min_threshold_score(
            estimated_lux,
            float(classroom.comfort_lux_min),
            falloff_span=float(classroom.comfort_lux_min),
        )
        if estimated_lux < float(classroom.comfort_lux_min):
            suggestions.append(
                f"Estimated illumination ({estimated_lux:.0f} lux) is below target {classroom.comfort_lux_min:.0f} lux — turn on classroom task lighting or open blinds."
            )
    elif ldr_raw is not None:
        light_score = _min_threshold_score(
            float(ldr_raw),
            float(classroom.ldr_raw_min),
            falloff_span=float(max(classroom.ldr_raw_min, 500)),
        )
        if ldr_raw < int(classroom.ldr_raw_min):
            suggestions.append(
                f"LDR reading ({ldr_raw}) is below minimum threshold ({classroom.ldr_raw_min}) — classroom lighting appears dim."
            )

    available: list[tuple[float, float]] = []
    if temp_score is not None:
        available.append((temp_score, weights["temperature"]))
    if humidity_score is not None:
        available.append((humidity_score, weights["humidity"]))
    if light_score is not None:
        available.append((light_score, weights["light"]))

    if not available:
        return ComfortBreakdown(
            overall_score=None,
            status="UNAVAILABLE",
            temp_score=None,
            humidity_score=None,
            light_score=None,
            weights=weights,
            suggestions=["Waiting for valid temperature, humidity, and light readings."],
        )

    weight_sum = sum(w for _, w in available)
    overall = round(sum(score * (w / weight_sum) for score, w in available), 1)

    if overall >= 85.0:
        status = "OPTIMAL"
    elif overall >= 70.0:
        status = "ACCEPTABLE"
    elif overall >= 50.0:
        status = "SUBOPTIMAL"
    else:
        status = "POOR"

    if not suggestions:
        suggestions.append("Environmental parameters are within configured classroom comfort targets.")

    return ComfortBreakdown(
        overall_score=overall,
        status=status,
        temp_score=temp_score,
        humidity_score=humidity_score,
        light_score=light_score,
        weights=weights,
        suggestions=suggestions,
    )
