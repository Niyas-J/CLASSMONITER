"""SQLAlchemy ORM models matching database/schema.sql."""

from datetime import datetime
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class Classroom(Base):
    """Monitored classroom configuration and live occupancy state."""

    __tablename__ = "classrooms"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(32), nullable=False, unique=True)
    name = Column(String(120), nullable=False)
    building = Column(String(120), nullable=False, default="Main Academic Block")
    floor = Column(String(32), nullable=False, default="1st Floor")
    capacity = Column(Integer, nullable=False, default=60)

    nominal_voltage_v = Column(Float, nullable=False, default=12.0)
    supply_type = Column(Enum("DC", "AC", name="supply_type_enum"), nullable=False, default="DC")
    power_factor = Column(Float, nullable=False, default=1.0)
    standby_power_threshold_w = Column(Float, nullable=False, default=1.5)

    comfort_temp_min = Column(Float, nullable=False, default=20.0)
    comfort_temp_max = Column(Float, nullable=False, default=26.0)
    comfort_humidity_min = Column(Float, nullable=False, default=35.0)
    comfort_humidity_max = Column(Float, nullable=False, default=65.0)
    comfort_lux_min = Column(Float, nullable=False, default=300.0)
    ldr_raw_min = Column(Integer, nullable=False, default=1400)
    noise_raw_threshold = Column(Integer, nullable=False, default=2400)
    noise_db_threshold = Column(Float, nullable=False, default=70.0)

    occupancy_timeout_sec = Column(Integer, nullable=False, default=300)
    current_occupancy_status = Column(
        Enum("ACTIVE", "INACTIVE", "UNKNOWN", name="classroom_occ_enum"),
        nullable=False,
        default="UNKNOWN",
    )
    last_motion_at = Column(DateTime, nullable=True)
    is_monitored = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    devices = relationship("Device", back_populates="classroom", cascade="all, delete-orphan")


class Device(Base):
    """ESP32 hardware node and individual sensor connection state."""

    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(String(64), nullable=False, unique=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    board_type = Column(String(64), nullable=False, default="ESP32-DevKit-V1")
    firmware_version = Column(String(32), nullable=False, default="1.0.0")
    current_sensor_model = Column(
        Enum(
            "ACS712_5A",
            "ACS712_20A",
            "ACS712_30A",
            "SCT013_30A",
            "INA219_DC",
            "UNCONFIGURED",
            name="current_sensor_model_enum",
        ),
        nullable=False,
        default="ACS712_5A",
    )
    current_zero_offset_mv = Column(Float, nullable=False, default=1650.0)
    ldr_mode = Column(Enum("ANALOG", "DIGITAL", name="ldr_mode_enum"), nullable=False, default="ANALOG")
    sound_mode = Column(Enum("ANALOG", "DIGITAL", name="sound_mode_enum"), nullable=False, default="ANALOG")

    wifi_ssid = Column(String(64), nullable=True)
    wifi_rssi = Column(Integer, nullable=True)
    ip_address = Column(String(45), nullable=True)
    uptime_sec = Column(BigInteger, nullable=False, default=0)
    last_seen_at = Column(DateTime, nullable=True)
    last_telemetry_at = Column(DateTime, nullable=True)
    connection_status = Column(
        Enum("ONLINE", "OFFLINE", "NEVER_CONNECTED", name="conn_status_enum"),
        nullable=False,
        default="NEVER_CONNECTED",
    )

    dht_status = Column(
        Enum("OK", "DISCONNECTED_OR_NAN", "OUT_OF_RANGE", "UNKNOWN", name="dht_status_enum"),
        nullable=False,
        default="UNKNOWN",
    )
    ldr_status = Column(
        Enum(
            "SIGNAL_ACTIVE",
            "RAIL_LOW_OR_OPEN",
            "RAIL_HIGH_SATURATED",
            "DIGITAL_TRIGGER",
            "UNKNOWN",
            name="ldr_status_enum",
        ),
        nullable=False,
        default="UNKNOWN",
    )
    pir_status = Column(Enum("SIGNAL_ACTIVE", "UNKNOWN", name="pir_status_enum"), nullable=False, default="UNKNOWN")
    sound_status = Column(
        Enum(
            "SIGNAL_ACTIVE",
            "RAIL_LOW_OR_OPEN",
            "RAIL_HIGH_SATURATED",
            "DIGITAL_TRIGGER",
            "UNKNOWN",
            name="sound_status_enum",
        ),
        nullable=False,
        default="UNKNOWN",
    )
    current_sensor_status = Column(
        Enum(
            "OK",
            "CALIBRATION_NEEDED",
            "OUT_OF_RANGE",
            "NOT_CONNECTED",
            "UNKNOWN",
            name="curr_status_enum",
        ),
        nullable=False,
        default="UNKNOWN",
    )

    pin_config_json = Column(JSON, nullable=True)
    diagnostics_json = Column(JSON, nullable=True)
    mode = Column(Enum("LIVE", "DEMO", name="device_mode_enum"), nullable=False, default="LIVE")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    classroom = relationship("Classroom", back_populates="devices")


class SensorReading(Base):
    """Timestamped environmental, occupancy, and electrical telemetry."""

    __tablename__ = "sensor_readings"
    __table_args__ = (
        Index("idx_readings_lookup", "classroom_id", "mode", "recorded_at"),
        Index("idx_readings_device", "device_id", "recorded_at"),
    )

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    device_id = Column(String(64), nullable=False)
    recorded_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    mode = Column(Enum("LIVE", "DEMO", name="reading_mode_enum"), nullable=False, default="LIVE")

    temperature_c = Column(Float, nullable=True)
    humidity_pct = Column(Float, nullable=True)
    ldr_raw = Column(Integer, nullable=True)
    ldr_mode = Column(Enum("ANALOG", "DIGITAL", name="reading_ldr_mode_enum"), nullable=False, default="ANALOG")
    ldr_digital_state = Column(Boolean, nullable=True)
    estimated_lux = Column(Float, nullable=True)
    sound_raw = Column(Integer, nullable=True)
    sound_mode = Column(Enum("ANALOG", "DIGITAL", name="reading_sound_mode_enum"), nullable=False, default="ANALOG")
    sound_digital_state = Column(Boolean, nullable=True)
    estimated_db = Column(Float, nullable=True)

    motion_detected = Column(Boolean, nullable=False, default=False)
    occupancy_status = Column(Enum("ACTIVE", "INACTIVE", name="reading_occ_enum"), nullable=False, default="INACTIVE")

    current_raw = Column(Integer, nullable=True)
    current_a = Column(Float, nullable=True)
    voltage_v = Column(Float, nullable=True)
    power_w = Column(Float, nullable=True)
    energy_wh_delta = Column(Float, nullable=True)

    comfort_score = Column(Float, nullable=True)

    dht_valid = Column(Boolean, nullable=False, default=True)
    ldr_valid = Column(Boolean, nullable=False, default=True)
    sound_valid = Column(Boolean, nullable=False, default=True)
    current_valid = Column(Boolean, nullable=False, default=True)
    data_quality_status = Column(
        Enum("VALID", "PARTIAL", "INVALID", name="quality_status_enum"),
        nullable=False,
        default="VALID",
    )
    validation_notes = Column(String(500), nullable=True)
    raw_payload_json = Column(JSON, nullable=True)


class OccupancyRecord(Base):
    """Occupancy state transition intervals derived from PIR motion + timeout."""

    __tablename__ = "occupancy_records"
    __table_args__ = (Index("idx_occ_lookup", "classroom_id", "mode", "started_at"),)

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    status = Column(Enum("ACTIVE", "INACTIVE", name="occ_record_status_enum"), nullable=False)
    started_at = Column(DateTime, nullable=False)
    ended_at = Column(DateTime, nullable=True)
    last_motion_at = Column(DateTime, nullable=True)
    duration_sec = Column(Integer, nullable=True)
    trigger_source = Column(String(64), nullable=False, default="PIR_SENSOR")
    mode = Column(Enum("LIVE", "DEMO", name="occ_mode_enum"), nullable=False, default="LIVE")


class EnergyConsumption(Base):
    """Electrical consumption intervals and Isolation Forest anomaly assessments."""

    __tablename__ = "energy_consumption"
    __table_args__ = (
        Index("idx_energy_lookup", "classroom_id", "mode", "recorded_at"),
        Index("idx_energy_anomaly", "classroom_id", "mode", "is_anomaly", "recorded_at"),
    )

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    reading_id = Column(BigInteger().with_variant(Integer, "sqlite"), ForeignKey("sensor_readings.id", ondelete="SET NULL"), nullable=True)
    recorded_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    mode = Column(Enum("LIVE", "DEMO", name="energy_mode_enum"), nullable=False, default="LIVE")

    current_a = Column(Float, nullable=True)
    voltage_v = Column(Float, nullable=True)
    power_w = Column(Float, nullable=True)
    energy_kwh_interval = Column(Float, nullable=False, default=0.0)
    cumulative_kwh = Column(Float, nullable=False, default=0.0)
    is_occupied = Column(Boolean, nullable=False, default=False)

    anomaly_score = Column(Float, nullable=True)
    is_anomaly = Column(Boolean, nullable=False, default=False)
    ai_status = Column(
        Enum("NORMAL", "ANOMALY", "INSUFFICIENT_DATA", "SKIPPED_INVALID", name="ai_status_enum"),
        nullable=False,
        default="INSUFFICIENT_DATA",
    )
    anomaly_reason = Column(String(500), nullable=True)


class Alert(Base):
    """Notification center alerts across environmental, occupancy, energy, hardware, and AI."""

    __tablename__ = "alerts"
    __table_args__ = (
        Index("idx_alerts_lookup", "mode", "is_resolved", "is_read", "created_at"),
        Index("idx_alerts_dedup", "classroom_id", "rule_code", "mode", "is_resolved"),
    )

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    device_id = Column(String(64), nullable=True)
    category = Column(
        Enum("ENVIRONMENTAL", "OCCUPANCY", "ENERGY", "HARDWARE", "AI_ANOMALY", name="alert_cat_enum"),
        nullable=False,
    )
    severity = Column(Enum("INFO", "WARNING", "CRITICAL", name="alert_sev_enum"), nullable=False, default="WARNING")
    rule_code = Column(String(64), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    suggested_action = Column(Text, nullable=False)
    is_read = Column(Boolean, nullable=False, default=False)
    is_resolved = Column(Boolean, nullable=False, default=False)
    mode = Column(Enum("LIVE", "DEMO", name="alert_mode_enum"), nullable=False, default="LIVE")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)


class Recommendation(Base):
    """Rule- and sensor-backed actionable energy & comfort recommendations."""

    __tablename__ = "recommendations"
    __table_args__ = (Index("idx_rec_lookup", "classroom_id", "mode", "is_dismissed", "created_at"),)

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    rule_code = Column(String(64), nullable=False)
    category = Column(
        Enum("ENERGY_SAVING", "THERMAL_COMFORT", "LIGHTING", "ACOUSTIC", "AI_INSIGHT", name="rec_cat_enum"),
        nullable=False,
    )
    priority = Column(Enum("LOW", "MEDIUM", "HIGH", name="rec_prio_enum"), nullable=False, default="MEDIUM")
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    evidence_summary = Column(String(500), nullable=False)
    estimated_impact = Column(String(200), nullable=True)
    is_dismissed = Column(Boolean, nullable=False, default=False)
    mode = Column(Enum("LIVE", "DEMO", name="rec_mode_enum"), nullable=False, default="LIVE")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class AnomalyRecord(Base):
    """Dedicated log of AI-detected energy anomalies from Isolation Forest."""

    __tablename__ = "anomaly_records"
    __table_args__ = (Index("idx_anom_lookup", "classroom_id", "mode", "detected_at"),)

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    energy_id = Column(BigInteger().with_variant(Integer, "sqlite"), nullable=True)
    detected_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    power_w = Column(Float, nullable=True)
    current_a = Column(Float, nullable=True)
    is_occupied = Column(Boolean, nullable=False, default=False)
    anomaly_score = Column(Float, nullable=True)
    reason = Column(String(500), nullable=False)
    mode = Column(Enum("LIVE", "DEMO", name="anom_mode_enum"), nullable=False, default="LIVE")


class NotificationLog(Base):
    """Audit log of teacher SMS / WhatsApp presence and free-classroom notifications."""

    __tablename__ = "notification_logs"
    __table_args__ = (Index("idx_notif_lookup", "classroom_id", "mode", "created_at"),)

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    event_type = Column(String(48), nullable=False)  # CLASSROOM_FREE | STUDENTS_PRESENT | IDLE_ENERGY_WASTE | MANUAL_TEST
    channel = Column(String(32), nullable=False)
    recipient_masked = Column(String(64), nullable=False)
    message_body = Column(Text, nullable=False)
    delivery_status = Column(String(32), nullable=False)  # SENT | FAILED | NOT_CONFIGURED | DEMO_LOGGED
    provider_response = Column(String(500), nullable=True)
    mode = Column(Enum("LIVE", "DEMO", name="notif_mode_enum"), nullable=False, default="LIVE")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class CameraSample(Base):
    """Labeled camera feature vectors used to train student presence detection."""

    __tablename__ = "camera_samples"
    __table_args__ = (Index("idx_cam_lookup", "classroom_id", "label", "created_at"),)

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    label = Column(Enum("EMPTY", "STUDENTS_PRESENT", name="cam_label_enum"), nullable=False)
    feature_vector_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class SystemSetting(Base):
    """Persistent system-wide settings such as active mode (LIVE vs DEMO)."""

    __tablename__ = "system_settings"

    setting_key = Column(String(64), primary_key=True)
    setting_value = Column(String(512), nullable=False)
    description = Column(String(255), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
