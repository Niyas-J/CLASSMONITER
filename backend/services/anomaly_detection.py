"""AI-based energy anomaly detection using Scikit-learn Isolation Forest.

Handles insufficient training data gracefully without emitting fake AI alerts.
"""

from dataclasses import dataclass
from datetime import datetime
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sqlalchemy.orm import Session

from backend.models import Classroom, EnergyConsumption


@dataclass
class AnomalyEvaluation:
    """Result of evaluating an energy sample against the Isolation Forest model."""

    ai_status: str  # NORMAL | ANOMALY | INSUFFICIENT_DATA | SKIPPED_INVALID
    is_anomaly: bool
    anomaly_score: float | None
    reason: str | None
    sample_count: int
    min_samples_required: int


def _build_feature_dataframe(rows: list[EnergyConsumption]) -> pd.DataFrame:
    """Construct feature matrix from chronological EnergyConsumption rows."""
    records = []
    for row in rows:
        if row.power_w is None or row.current_a is None:
            continue
        records.append(
            {
                "id": row.id,
                "power_w": float(row.power_w),
                "current_a": float(row.current_a),
                "is_occupied": 1.0 if row.is_occupied else 0.0,
                "hour_of_day": float(row.recorded_at.hour + row.recorded_at.minute / 60.0),
            }
        )
    df = pd.DataFrame(records)
    if df.empty:
        return df

    df["rolling_mean_power"] = df["power_w"].rolling(window=5, min_periods=1).mean()
    df["power_delta"] = df["power_w"].diff().fillna(0.0)
    return df


def _explain_anomaly(
    classroom: Classroom,
    latest: pd.Series,
    baseline_df: pd.DataFrame,
) -> str:
    """Generate a human-readable explanation grounded in observed statistics."""
    reasons: list[str] = []
    power = float(latest["power_w"])
    occupied = bool(latest["is_occupied"] >= 0.5)

    same_state = baseline_df[baseline_df["is_occupied"] == latest["is_occupied"]]
    ref_df = same_state if len(same_state) >= 5 else baseline_df

    mean_p = float(ref_df["power_w"].mean())
    std_p = float(ref_df["power_w"].std()) if len(ref_df) > 1 else 0.0

    if not occupied and power > float(classroom.standby_power_threshold_w):
        reasons.append(
            f"Unexpected load ({power:.2f} W) while classroom is INACTIVE (threshold {classroom.standby_power_threshold_w:.2f} W)"
        )

    if mean_p > 0.05 and power > mean_p * 1.8:
        ratio = power / mean_p
        reasons.append(f"Power {power:.2f} W is {ratio:.1f}x above historical baseline ({mean_p:.2f} W)")
    elif std_p > 0.05 and abs(power - mean_p) > 2.5 * std_p:
        reasons.append(
            f"Power {power:.2f} W deviates strongly from historical mean {mean_p:.2f} ± {std_p:.2f} W"
        )

    delta = float(latest["power_delta"])
    if abs(delta) > max(mean_p * 0.75, 2.0):
        direction = "spike" if delta > 0 else "drop"
        reasons.append(f"Abrupt power {direction} of {delta:+.2f} W between consecutive readings")

    if not reasons:
        reasons.append(
            f"Multivariate Isolation Forest outlier detected at {power:.2f} W (current {latest['current_a']:.3f} A)"
        )
    return "; ".join(reasons)


def evaluate_energy_anomaly(
    db: Session,
    classroom: Classroom,
    current_row: EnergyConsumption,
    mode: str,
    min_samples: int = 30,
    contamination: float = 0.05,
) -> AnomalyEvaluation:
    """Fit Isolation Forest on recent historical samples and evaluate `current_row`."""
    if current_row.power_w is None or current_row.current_a is None:
        current_row.ai_status = "SKIPPED_INVALID"
        current_row.is_anomaly = False
        current_row.anomaly_score = None
        current_row.anomaly_reason = "Skipped: missing valid current or voltage measurement"
        return AnomalyEvaluation(
            ai_status="SKIPPED_INVALID",
            is_anomaly=False,
            anomaly_score=None,
            reason=current_row.anomaly_reason,
            sample_count=0,
            min_samples_required=min_samples,
        )

    history = (
        db.query(EnergyConsumption)
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == mode,
            EnergyConsumption.power_w.isnot(None),
        )
        .order_by(EnergyConsumption.recorded_at.desc(), EnergyConsumption.id.desc())
        .limit(500)
        .all()
    )
    history = list(reversed(history))
    df = _build_feature_dataframe(history)
    sample_count = len(df)

    if sample_count < min_samples:
        current_row.ai_status = "INSUFFICIENT_DATA"
        current_row.is_anomaly = False
        current_row.anomaly_score = None
        current_row.anomaly_reason = (
            f"Collecting baseline data ({sample_count}/{min_samples} valid energy samples needed)"
        )
        return AnomalyEvaluation(
            ai_status="INSUFFICIENT_DATA",
            is_anomaly=False,
            anomaly_score=None,
            reason=current_row.anomaly_reason,
            sample_count=sample_count,
            min_samples_required=min_samples,
        )

    feature_cols = ["power_w", "current_a", "is_occupied", "hour_of_day", "rolling_mean_power", "power_delta"]
    X_all = df[feature_cols].to_numpy(dtype=float)

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_all)

    model = IsolationForest(
        n_estimators=100,
        contamination=min(max(float(contamination), 0.01), 0.25),
        random_state=42,
    )
    preds = model.fit_predict(X_scaled)
    scores = model.decision_function(X_scaled)

    matches = df.index[df["id"] == current_row.id].tolist()
    eval_idx = matches[0] if matches else (len(df) - 1)

    pred = int(preds[eval_idx])  # -1 = anomaly, 1 = normal
    score = float(scores[eval_idx])  # lower = more anomalous
    baseline_df = df.drop(index=eval_idx) if len(df) > 1 else df

    is_anomaly = pred == -1
    if is_anomaly:
        reason = _explain_anomaly(classroom, df.iloc[eval_idx], baseline_df)
        current_row.ai_status = "ANOMALY"
        current_row.is_anomaly = True
        current_row.anomaly_score = round(score, 6)
        current_row.anomaly_reason = reason
    else:
        current_row.ai_status = "NORMAL"
        current_row.is_anomaly = False
        current_row.anomaly_score = round(score, 6)
        current_row.anomaly_reason = None

    return AnomalyEvaluation(
        ai_status=current_row.ai_status,
        is_anomaly=is_anomaly,
        anomaly_score=current_row.anomaly_score,
        reason=current_row.anomaly_reason,
        sample_count=sample_count,
        min_samples_required=min_samples,
    )


def retrain_and_score_history(
    db: Session,
    classroom: Classroom,
    mode: str,
    min_samples: int = 30,
    contamination: float = 0.05,
) -> dict:
    """Re-evaluate historical energy records for a classroom using Isolation Forest."""
    rows = (
        db.query(EnergyConsumption)
        .filter(
            EnergyConsumption.classroom_id == classroom.id,
            EnergyConsumption.mode == mode,
            EnergyConsumption.power_w.isnot(None),
        )
        .order_by(EnergyConsumption.recorded_at.asc(), EnergyConsumption.id.asc())
        .all()
    )
    df = _build_feature_dataframe(rows)
    if len(df) < min_samples:
        return {
            "status": "INSUFFICIENT_DATA",
            "sample_count": len(df),
            "min_samples_required": min_samples,
            "anomalies_found": 0,
            "evaluated_at": datetime.utcnow().isoformat(),
        }

    feature_cols = ["power_w", "current_a", "is_occupied", "hour_of_day", "rolling_mean_power", "power_delta"]
    X = df[feature_cols].to_numpy(dtype=float)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    model = IsolationForest(
        n_estimators=100,
        contamination=min(max(float(contamination), 0.01), 0.25),
        random_state=42,
    )
    preds = model.fit_predict(X_scaled)
    scores = model.decision_function(X_scaled)

    row_map = {r.id: r for r in rows}
    anomalies_found = 0
    for idx, row_id in enumerate(df["id"].tolist()):
        row_obj = row_map[int(row_id)]
        row_obj.anomaly_score = round(float(scores[idx]), 6)
        if int(preds[idx]) == -1:
            row_obj.is_anomaly = True
            row_obj.ai_status = "ANOMALY"
            row_obj.anomaly_reason = _explain_anomaly(classroom, df.iloc[idx], df)
            anomalies_found += 1
        else:
            row_obj.is_anomaly = False
            row_obj.ai_status = "NORMAL"
            row_obj.anomaly_reason = None

    return {
        "status": "TRAINED",
        "sample_count": len(df),
        "min_samples_required": min_samples,
        "anomalies_found": anomalies_found,
        "evaluated_at": datetime.utcnow().isoformat(),
    }
