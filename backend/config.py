"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
import socket
from pydantic_settings import BaseSettings, SettingsConfigDict


def _is_tcp_port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    """Quickly probe whether a local database port is reachable."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class Settings(BaseSettings):
    """Centralized configuration for the Smart Classroom system."""

    app_mode: str = "DEMO"  # LIVE or DEMO
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_database: str = "smart_classroom"
    mysql_user: str = "classroom_user"
    mysql_password: str = "classroom_pass"
    database_url: str | None = None

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    backend_url: str = "http://127.0.0.1:8000"

    esp32_api_key: str = "change-this-to-a-strong-device-key"

    device_offline_timeout_sec: int = 30
    default_occupancy_timeout_sec: int = 300
    min_samples_for_ai: int = 30
    ai_contamination: float = 0.05

    # Teacher SMS / WhatsApp Notification Credentials (Optional)
    teacher_name: str = "Admin"
    teacher_phone: str = "+916360792775"
    notify_channel: str = "WHATSAPP_CALLMEBOT"
    ntfy_topic: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_from_number: str | None = None
    twilio_whatsapp_from: str = "whatsapp:+14155238886"
    callmebot_api_key: str | None = None
    notification_webhook_url: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def resolved_database_url(self) -> str:
        """Return explicit DATABASE_URL, Vercel /tmp fallback, or MySQL+PyMySQL URL."""
        if os.getenv("VERCEL") == "1":
            if self.database_url and not self.database_url.startswith("sqlite:///./"):
                return self.database_url
            if self.mysql_host not in ("127.0.0.1", "localhost"):
                return (
                    f"mysql+pymysql://{self.mysql_user}:{self.mysql_password}"
                    f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}"
                    "?charset=utf8mb4"
                )
            return "sqlite:////tmp/smart_classroom_vercel.db"
        if self.database_url:
            return self.database_url
        if self.mysql_host in ("127.0.0.1", "localhost") and not _is_tcp_port_open(
            self.mysql_host, self.mysql_port
        ):
            return "sqlite:///./smart_classroom.db"
        return (
            f"mysql+pymysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}"
            "?charset=utf8mb4"
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
