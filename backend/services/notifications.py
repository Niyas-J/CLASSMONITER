"""Teacher SMS & WhatsApp notification service for classroom presence & free-room alerts.

Supports:
- WHATSAPP_TWILIO (Twilio WhatsApp API)
- SMS_TWILIO (Twilio Programmable SMS API)
- WHATSAPP_CALLMEBOT (CallMeBot WhatsApp API)
- WEBHOOK (Generic JSON POST webhook e.g. n8n/Zapier/Make)
- DISABLED

Never fakes a sent message: missing credentials are logged honestly as NOT_CONFIGURED.
"""

from datetime import datetime, timedelta
import logging
import requests
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import Classroom, NotificationLog, SystemSetting

logger = logging.getLogger(__name__)


def _get_setting(db: Session, key: str, default: str = "") -> str:
    row = db.query(SystemSetting).filter(SystemSetting.setting_key == key).first()
    return row.setting_value if row else default


def mask_phone(phone: str) -> str:
    """Mask phone number except country prefix and last 4 digits."""
    clean = phone.strip()
    if len(clean) <= 5:
        return "****" if clean else "NOT SET"
    return f"{clean[:3]}{'*' * max(2, len(clean) - 7)}{clean[-4:]}"


def build_presence_message(
    classroom: Classroom,
    event_type: str,
    teacher_name: str,
    now: datetime,
    power_w: float | None = None,
) -> str:
    """Construct a clear, concise SMS/WhatsApp message for the teacher."""
    ts = now.strftime("%Y-%m-%d %H:%M UTC")
    if event_type == "CLASSROOM_FREE":
        extra = (
            f" Note: {power_w:.1f}W electrical load is still ON."
            if power_w is not None and power_w > float(classroom.standby_power_threshold_w or 1.5)
            else ""
        )
        return (
            f"Hello {teacher_name}, Classroom {classroom.code} ({classroom.name}) is now FREE "
            f"(no student movement detected for {classroom.occupancy_timeout_sec // 60} min).{extra} [{ts}]"
        )
    if event_type == "STUDENTS_PRESENT":
        return (
            f"Hello {teacher_name}, Student presence detected in Classroom {classroom.code} "
            f"({classroom.name}) — class is now ACTIVE. [{ts}]"
        )
    if event_type == "IDLE_ENERGY_WASTE":
        p_txt = f"{power_w:.1f}W" if power_w is not None else "active load"
        return (
            f"Alert {teacher_name}: Classroom {classroom.code} is FREE (no students), "
            f"but electricity ({p_txt}) is still being consumed. Please turn off appliances. [{ts}]"
        )
    return (
        f"Test Alert for {teacher_name}: Smart Classroom {classroom.code} SMS/WhatsApp notification "
        f"is connected and working. [{ts}]"
    )


def _send_via_provider(channel: str, phone: str, message: str) -> tuple[str, str]:
    """Send message using configured provider credentials. Returns (status, detail)."""
    settings = get_settings()

    if channel == "DISABLED":
        return "NOT_CONFIGURED", "Notification channel is set to DISABLED"

    if channel in ("WHATSAPP_TWILIO", "SMS_TWILIO"):
        sid = settings.twilio_account_sid
        token = settings.twilio_auth_token
        if not sid or not token:
            return "NOT_CONFIGURED", "Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in .env"
        if not phone:
            return "NOT_CONFIGURED", "Set teacher_phone in System Settings"

        if channel == "WHATSAPP_TWILIO":
            from_num = settings.twilio_whatsapp_from or "whatsapp:+14155238886"
            to_num = phone if phone.startswith("whatsapp:") else f"whatsapp:{phone}"
        else:
            from_num = settings.twilio_from_number or ""
            to_num = phone
            if not from_num:
                return "NOT_CONFIGURED", "Set TWILIO_FROM_NUMBER in .env for SMS"

        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        try:
            resp = requests.post(
                url,
                data={"From": from_num, "To": to_num, "Body": message},
                auth=(sid, token),
                timeout=8,
            )
            if 200 <= resp.status_code < 300:
                sid_val = resp.json().get("sid", "ok")
                return "SENT", f"Twilio SID: {sid_val}"
            return "FAILED", f"Twilio HTTP {resp.status_code}: {resp.text[:200]}"
        except requests.RequestException as exc:
            return "FAILED", f"Twilio request error: {exc}"

    if channel == "WHATSAPP_CALLMEBOT":
        api_key = settings.callmebot_api_key
        if not api_key or not phone:
            return "NOT_CONFIGURED", "Set CALLMEBOT_API_KEY in .env and teacher_phone in Settings"
        clean_phone = phone.replace(" ", "").replace("-", "")
        try:
            resp = requests.get(
                "https://api.callmebot.com/whatsapp.php",
                params={"phone": clean_phone, "text": message, "apikey": api_key},
                timeout=8,
            )
            if 200 <= resp.status_code < 300:
                return "SENT", f"CallMeBot HTTP {resp.status_code}"
            return "FAILED", f"CallMeBot HTTP {resp.status_code}: {resp.text[:200]}"
        except requests.RequestException as exc:
            return "FAILED", f"CallMeBot error: {exc}"

    if channel == "WEBHOOK":
        hook = settings.notification_webhook_url
        if not hook:
            return "NOT_CONFIGURED", "Set NOTIFICATION_WEBHOOK_URL in .env"
        try:
            resp = requests.post(
                hook,
                json={"phone": phone, "message": message, "timestamp": datetime.utcnow().isoformat()},
                timeout=8,
            )
            if 200 <= resp.status_code < 300:
                return "SENT", f"Webhook HTTP {resp.status_code}"
            return "FAILED", f"Webhook HTTP {resp.status_code}: {resp.text[:200]}"
        except requests.RequestException as exc:
            return "FAILED", f"Webhook error: {exc}"

    return "NOT_CONFIGURED", f"Unknown channel '{channel}'"


def dispatch_teacher_notification(
    db: Session,
    classroom: Classroom,
    event_type: str,
    now: datetime,
    mode: str,
    power_w: float | None = None,
    force_send: bool = False,
    allow_external_in_demo: bool = False,
) -> NotificationLog | None:
    """Check preferences/cooldown, send SMS/WhatsApp when appropriate, and log outcome."""
    teacher_name = _get_setting(db, "teacher_name", "Class Teacher")
    teacher_phone = _get_setting(db, "teacher_phone", "")
    channel = _get_setting(db, "notify_channel", "WHATSAPP_TWILIO")
    cooldown_sec = int(_get_setting(db, "notify_cooldown_sec", "300") or "300")

    if not force_send:
        if event_type == "CLASSROOM_FREE" and _get_setting(db, "notify_on_free", "true").lower() != "true":
            return None
        if event_type == "STUDENTS_PRESENT" and _get_setting(db, "notify_on_presence", "false").lower() != "true":
            return None
        if event_type == "IDLE_ENERGY_WASTE" and _get_setting(db, "notify_on_idle_waste", "true").lower() != "true":
            return None

        # Cooldown check to avoid spamming teacher
        cutoff = now - timedelta(seconds=cooldown_sec)
        recent = (
            db.query(NotificationLog)
            .filter(
                NotificationLog.classroom_id == classroom.id,
                NotificationLog.event_type == event_type,
                NotificationLog.mode == mode,
                NotificationLog.created_at >= cutoff,
            )
            .first()
        )
        if recent:
            return None

    msg = build_presence_message(classroom, event_type, teacher_name, now, power_w=power_w)

    # In DEMO mode, only send real external SMS/WhatsApp if explicitly triggered (Test button or Live Camera)
    if mode == "DEMO" and not force_send and not allow_external_in_demo:
        status, detail = "DEMO_LOGGED", "Simulated in DEMO mode (use Test button or LIVE mode to send externally)"
    else:
        status, detail = _send_via_provider(channel, teacher_phone, msg)

    log_entry = NotificationLog(
        classroom_id=classroom.id,
        event_type=event_type,
        channel=channel,
        recipient_masked=mask_phone(teacher_phone),
        message_body=msg,
        delivery_status=status,
        provider_response=detail,
        mode=mode,
        created_at=now,
    )
    db.add(log_entry)
    return log_entry
