"""Trainable Live Camera Student Presence Detection using Pillow, NumPy & Scikit-learn."""

import base64
from datetime import datetime
import io
import json
import pickle
import numpy as np
from PIL import Image
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sqlalchemy.orm import Session

from backend.models import CameraSample, Classroom, OccupancyRecord, SensorReading, SystemSetting
from backend.services.notifications import dispatch_teacher_notification
from backend.services.occupancy import update_occupancy_state


def decode_base64_image(image_b64: str) -> bytes:
    """Decode raw or data-URI base64 image string into raw bytes."""
    if "," in image_b64:
        image_b64 = image_b64.split(",", 1)[1]
    return base64.b64decode(image_b64)


def extract_image_features(image_bytes: bytes) -> list[float]:
    """Extract 52 spatial luminance, texture, edge gradient, and color features."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB").resize((64, 48))
    rgb = np.asarray(img, dtype=np.float32) / 255.0
    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]

    gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    grad = np.sqrt(gx**2 + gy**2)

    features: list[float] = []
    cell_h, cell_w = 12, 16  # 4x4 grid on 48x64
    for r in range(4):
        for c in range(4):
            patch = gray[r * cell_h : (r + 1) * cell_h, c * cell_w : (c + 1) * cell_w]
            g_patch = grad[r * cell_h : (r + 1) * cell_h, c * cell_w : (c + 1) * cell_w]
            features.append(round(float(np.mean(patch)), 5))
            features.append(round(float(np.std(patch)), 5))
            features.append(round(float(np.mean(g_patch)), 5))

    # Global RGB averages + center vs border edge energy ratio
    features.extend(
        [
            round(float(np.mean(rgb[:, :, 0])), 5),
            round(float(np.mean(rgb[:, :, 1])), 5),
            round(float(np.mean(rgb[:, :, 2])), 5),
            round(float(np.mean(grad[12:36, 16:48]) - np.mean(grad)), 5),
        ]
    )
    return features


def add_camera_training_sample(
    db: Session,
    classroom: Classroom,
    label: str,
    image_bytes: bytes,
) -> dict:
    """Extract features from an image frame and save as a labeled training sample."""
    vec = extract_image_features(image_bytes)
    row = CameraSample(
        classroom_id=classroom.id,
        label=label,
        feature_vector_json=vec,
        created_at=datetime.utcnow(),
    )
    db.add(row)
    db.flush()
    return get_camera_model_status(db, classroom)


def train_camera_model(db: Session, classroom: Classroom) -> dict:
    """Train RandomForestClassifier on labeled EMPTY vs STUDENTS_PRESENT samples."""
    samples = (
        db.query(CameraSample)
        .filter(CameraSample.classroom_id == classroom.id)
        .order_by(CameraSample.created_at.asc())
        .all()
    )
    empty_cnt = sum(1 for s in samples if s.label == "EMPTY")
    present_cnt = sum(1 for s in samples if s.label == "STUDENTS_PRESENT")

    if empty_cnt < 2 or present_cnt < 2:
        return {
            "trained": False,
            "empty_samples": empty_cnt,
            "present_samples": present_cnt,
            "message": "Capture at least 2 EMPTY frames and 2 STUDENTS_PRESENT frames to train.",
        }

    X = np.array([s.feature_vector_json for s in samples], dtype=float)
    y = np.array([1 if s.label == "STUDENTS_PRESENT" else 0 for s in samples], dtype=int)

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    clf = RandomForestClassifier(n_estimators=80, random_state=42)
    clf.fit(X_scaled, y)
    train_acc = float(clf.score(X_scaled, y))

    blob = base64.b64encode(pickle.dumps({"scaler": scaler, "model": clf})).decode("ascii")
    meta = json.dumps(
        {
            "trained": True,
            "empty_samples": empty_cnt,
            "present_samples": present_cnt,
            "train_accuracy": round(train_acc, 4),
            "trained_at": datetime.utcnow().isoformat(),
        }
    )

    for key, val in [
        (f"camera_model_{classroom.id}", blob),
        (f"camera_model_meta_{classroom.id}", meta),
    ]:
        row = db.query(SystemSetting).filter(SystemSetting.setting_key == key).first()
        if not row:
            db.add(SystemSetting(setting_key=key, setting_value=val))
        else:
            row.setting_value = val

    return json.loads(meta)


def get_camera_model_status(db: Session, classroom: Classroom) -> dict:
    """Return training sample counts and trained model readiness."""
    samples = db.query(CameraSample).filter(CameraSample.classroom_id == classroom.id).all()
    empty_cnt = sum(1 for s in samples if s.label == "EMPTY")
    present_cnt = sum(1 for s in samples if s.label == "STUDENTS_PRESENT")
    meta_row = (
        db.query(SystemSetting)
        .filter(SystemSetting.setting_key == f"camera_model_meta_{classroom.id}")
        .first()
    )
    meta = json.loads(meta_row.setting_value) if meta_row else {}
    return {
        "classroom_code": classroom.code,
        "trained": bool(meta.get("trained", False)),
        "empty_samples": empty_cnt,
        "present_samples": present_cnt,
        "train_accuracy": meta.get("train_accuracy"),
        "trained_at": meta.get("trained_at"),
    }


def reset_camera_training(db: Session, classroom: Classroom) -> dict:
    """Clear stored camera training samples and model for a classroom."""
    db.query(CameraSample).filter(CameraSample.classroom_id == classroom.id).delete()
    db.query(SystemSetting).filter(
        SystemSetting.setting_key.in_(
            [f"camera_model_{classroom.id}", f"camera_model_meta_{classroom.id}"]
        )
    ).delete(synchronize_session=False)
    return {"status": "reset", "classroom_code": classroom.code}


def evaluate_camera_detection(
    db: Session,
    classroom: Classroom,
    mode: str,
    image_bytes: bytes | None = None,
    persons_detected: int | None = None,
    send_alert: bool = True,
) -> dict:
    """Predict student presence from trained camera model and/or live person count."""
    now = datetime.utcnow()
    model_used = "NONE"
    confidence = None
    students_present = False

    # 1. Run trained Scikit-learn camera classifier if image_bytes provided and model exists
    model_row = (
        db.query(SystemSetting)
        .filter(SystemSetting.setting_key == f"camera_model_{classroom.id}")
        .first()
    )
    if image_bytes is not None and model_row is not None:
        bundle = pickle.loads(base64.b64decode(model_row.setting_value.encode("ascii")))
        vec = np.array([extract_image_features(image_bytes)], dtype=float)
        vec_scaled = bundle["scaler"].transform(vec)
        pred = int(bundle["model"].predict(vec_scaled)[0])
        probs = bundle["model"].predict_proba(vec_scaled)[0]
        confidence = round(float(probs[1]), 3)
        students_present = pred == 1
        model_used = "TRAINED_RANDOM_FOREST"

    # 2. If live COCO-SSD person count is supplied, use live person count directly
    if persons_detected is not None:
        students_present = persons_detected > 0
        model_used = "COCO_SSD+TRAINED" if model_used != "NONE" else "LIVE_PERSON_DETECTOR"
        if confidence is None:
            confidence = 0.95 if students_present else 0.90

    new_occ = update_occupancy_state(
        db,
        classroom=classroom,
        motion_detected=students_present,
        event_time=now,
        mode=mode,
    )

    # When camera explicitly sees 0 students, mark classroom FREE immediately instead of waiting 5 min
    if not students_present and new_occ != "INACTIVE":
        open_rec = (
            db.query(OccupancyRecord)
            .filter(
                OccupancyRecord.classroom_id == classroom.id,
                OccupancyRecord.mode == mode,
                OccupancyRecord.ended_at.is_(None),
            )
            .order_by(OccupancyRecord.started_at.desc(), OccupancyRecord.id.desc())
            .first()
        )
        if open_rec and open_rec.status == "ACTIVE":
            open_rec.ended_at = now
            open_rec.duration_sec = max(0, int((now - open_rec.started_at).total_seconds()))
        db.add(
            OccupancyRecord(
                classroom_id=classroom.id,
                status="INACTIVE",
                started_at=now,
                last_motion_at=open_rec.last_motion_at if open_rec else None,
                trigger_source="CAMERA_EMPTY",
                mode=mode,
            )
        )
        if mode == "LIVE":
            classroom.current_occupancy_status = "INACTIVE"
        new_occ = "INACTIVE"

    # Trigger Teacher alert every cooldown interval (default 5s) with live student count
    notif_result = None
    if send_alert:
        latest = (
            db.query(SensorReading)
            .filter(SensorReading.classroom_id == classroom.id, SensorReading.mode == mode)
            .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
            .first()
        )
        power_w = latest.power_w if latest else None

        ev_type = "STUDENTS_PRESENT" if students_present else "CLASSROOM_FREE"
        s_count = persons_detected if students_present else 0
        entry = dispatch_teacher_notification(
            db,
            classroom=classroom,
            event_type=ev_type,
            now=now,
            mode=mode,
            power_w=power_w,
            allow_external_in_demo=True,
            student_count=s_count,
        )
        if entry:
            notif_result = {
                "event_type": entry.event_type,
                "status": entry.delivery_status,
                "message": entry.message_body,
                "detail": entry.provider_response,
            }

    return {
        "classroom_code": classroom.code,
        "mode": mode,
        "students_present": students_present,
        "persons_detected": persons_detected,
        "occupancy_status": new_occ,
        "model_used": model_used,
        "confidence": confidence,
        "teacher_notification": notif_result,
        "evaluated_at": now.isoformat(),
    }
