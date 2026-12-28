"""Database connection, session management, and schema initialization."""

from contextlib import contextmanager
import logging
from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.config import get_settings
from backend.models import Base, Classroom, Device, SystemSetting

logger = logging.getLogger(__name__)

_engine = None
_SessionLocal = None


def init_engine(database_url: str | None = None):
    """Initialize SQLAlchemy engine and session factory."""
    global _engine, _SessionLocal
    settings = get_settings()
    url = database_url or settings.resolved_database_url
    connect_args = {}
    is_sqlite = url.startswith("sqlite")
    if is_sqlite:
        connect_args = {"check_same_thread": False, "timeout": 30}
    _engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args=connect_args,
        future=True,
    )
    if is_sqlite:
        @event.listens_for(_engine, "connect")
        def _configure_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=15000;")
            cursor.close()

    _SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False, expire_on_commit=False)
    return _engine


def get_engine():
    """Return existing engine or lazily initialize it."""
    if _engine is None:
        return init_engine()
    return _engine


def get_session_factory():
    """Return sessionmaker factory."""
    if _SessionLocal is None:
        init_engine()
    return _SessionLocal


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """Transactional context manager for database operations."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def ensure_tables_and_seed(engine=None) -> None:
    """Create tables if missing and insert default classroom, device, and settings."""
    eng = engine or get_engine()
    Base.metadata.create_all(bind=eng)
    settings = get_settings()

    with get_db_session() as db:
        classroom = db.query(Classroom).filter(Classroom.code == "CR-101").first()
        if not classroom:
            classroom = Classroom(
                code="CR-101",
                name="Smart Classroom Lab 101",
                building="Engineering Block A",
                floor="1st Floor",
                capacity=60,
                nominal_voltage_v=12.0,
                supply_type="DC",
                power_factor=1.0,
                standby_power_threshold_w=1.5,
                comfort_temp_min=20.0,
                comfort_temp_max=26.0,
                comfort_humidity_min=35.0,
                comfort_humidity_max=65.0,
                comfort_lux_min=300.0,
                ldr_raw_min=1400,
                noise_raw_threshold=2400,
                noise_db_threshold=70.0,
                occupancy_timeout_sec=settings.default_occupancy_timeout_sec,
                current_occupancy_status="UNKNOWN",
            )
            db.add(classroom)
            db.flush()

        device = db.query(Device).filter(Device.device_id == "ESP32-CR101-01").first()
        if not device:
            device = Device(
                device_id="ESP32-CR101-01",
                classroom_id=classroom.id,
                board_type="ESP32-DevKit-V1",
                firmware_version="1.0.0",
                current_sensor_model="ACS712_5A",
                current_zero_offset_mv=1650.0,
                ldr_mode="ANALOG",
                sound_mode="ANALOG",
                connection_status="NEVER_CONNECTED",
                mode="LIVE",
            )
            db.add(device)

        defaults = {
            "app_mode": (settings.app_mode.upper(), "Active dashboard mode: LIVE or DEMO"),
            "device_offline_timeout_sec": (
                str(settings.device_offline_timeout_sec),
                "Seconds without telemetry before marking ESP32 OFFLINE",
            ),
            "ai_min_samples": (
                str(settings.min_samples_for_ai),
                "Minimum valid energy samples before Isolation Forest activates",
            ),
            "ai_contamination": (
                str(settings.ai_contamination),
                "Isolation Forest expected anomaly proportion",
            ),
            "electricity_tariff_per_kwh": (
                "8.0",
                "Electricity unit rate per kWh for cost & savings calculation",
            ),
            "currency_symbol": (
                "₹",
                "Currency symbol displayed in energy waste & executive reports",
            ),
            "telemetry_interval_sec": (
                "5",
                "Expected ESP32 telemetry transmission interval in seconds",
            ),
            "ui_theme": (
                "Apple Light",
                "Dashboard visual theme: Apple Light or Midnight Slate",
            ),
            "teacher_name": (settings.teacher_name, "Recipient teacher/admin name for presence alerts"),
            "teacher_phone": (
                settings.teacher_phone.replace(" ", "").replace("-", ""),
                "Teacher/admin phone number in E.164 format e.g. +916360792775",
            ),
            "notify_channel": (
                settings.notify_channel,
                "Delivery channel: WHATSAPP_CALLMEBOT, NTFY_PUSH, TELEGRAM_BOT, WEBHOOK, WHATSAPP_TWILIO, SMS_TWILIO, or DISABLED",
            ),
            "notify_on_free": ("true", "Notify teacher when classroom becomes FREE / no students"),
            "notify_on_presence": ("true", "Notify teacher when students arrive / presence detected"),
            "notify_on_idle_waste": ("true", "Notify teacher when empty classroom still consumes power"),
            "notify_cooldown_sec": ("300", "Minimum seconds between repeated teacher messages"),
            "dht_model": ("DHT11", "Connected DHT sensor model: DHT11 or DHT22"),
            "lm393_role": ("PIR", "Role assigned to LM393/digital pin: PIR, SOUND, or LDR"),
        }
        for key, (val, desc) in defaults.items():
            existing = db.query(SystemSetting).filter(SystemSetting.setting_key == key).first()
            if not existing:
                db.add(SystemSetting(setting_key=key, setting_value=val, description=desc))


def check_db_health() -> tuple[bool, str]:
    """Verify database connectivity with a lightweight query."""
    try:
        eng = get_engine()
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "Database connected"
    except SQLAlchemyError as exc:
        logger.error("Database health check failed: %s", exc)
        return False, str(exc)
