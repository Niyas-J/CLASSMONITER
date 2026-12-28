"""Teacher SMS, WhatsApp, Push & Agent Webhook notification service.

Supports:
- NTFY_PUSH (Zero-signup instant phone notifications via ntfy.sh)
- WHATSAPP_CALLMEBOT (Free WhatsApp messages via CallMeBot API key)
- TELEGRAM_BOT (Free instant Telegram bot text)
- WEBHOOK (JSON POST to Zapier / Make / n8n / IFTTT / SMS Gateway agents)
- WHATSAPP_TWILIO (Twilio WhatsApp API)
- SMS_TWILIO (Twilio Programmable SMS API)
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
    student_count: int | None = None,
) -> str:
    """Construct a clear, concise SMS/WhatsApp/Telegram message with student count."""
    ts = now.strftime("%Y-%m-%d %H:%M:%S UTC")
    if event_type == "CLASSROOM_FREE":
        extra = (
            f" Note: {power_w:.1f}W electrical load is still ON."
            if power_w is not None and power_w > float(classroom.standby_power_threshold_w or 1.5)
            else ""
        )
        return (
            f"Hello {teacher_name}, NO students in Classroom {classroom.code} ({classroom.name}) "
            f"— Count: 0 students (Classroom FREE).{extra} [{ts}]"
        )
    if event_type == "STUDENTS_PRESENT":
        if student_count is not None:
            noun = "student" if student_count == 1 else "students"
            return (
                f"Hello {teacher_name}, {student_count} {noun} PRESENT in Classroom {classroom.code} "
                f"({classroom.name}) — Count: {student_count}. [{ts}]"
            )
        return (
            f"Hello {teacher_name}, Student presence detected in Classroom {classroom.code} "
            f"({classroom.name}) — class is ACTIVE. [{ts}]"
        )
    if event_type == "IDLE_ENERGY_WASTE":
        p_txt = f"{power_w:.1f}W" if power_w is not None else "active load"
        return (
            f"Alert {teacher_name}: Classroom {classroom.code} is FREE (0 students), "
            f"but electricity ({p_txt}) is still being consumed. Please turn off appliances. [{ts}]"
        )
    return (
        f"Test Alert for {teacher_name}: Smart Classroom {classroom.code} notification "
        f"is connected and working. [{ts}]"
    )


def _send_via_provider(
    db: Session,
    channel: str,
    phone: str,
    message: str,
    classroom_code: str = "CR-101",
    event_type: str = "MANUAL_TEST",
    teacher_name: str = "Class Teacher",
    power_w: float | None = None,
) -> tuple[str, str]:
    """Send message using DB-configured or .env provider credentials. Returns (status, detail)."""
    settings = get_settings()

    if channel == "DISABLED":
        return "NOT_CONFIGURED", "Notification channel is set to DISABLED"

    if channel == "NTFY_PUSH":
        topic = _get_setting(db, "ntfy_topic", "").strip() or (settings.ntfy_topic or "").strip()
        if not topic:
            return "NOT_CONFIGURED", "Enter your ntfy topic name in Settings (e.g. smartclass-cr101)"
        url = topic if topic.startswith("http") else f"https://ntfy.sh/{topic.lstrip('/')}"
        try:
            resp = requests.post(
                url,
                data=message.encode("utf-8"),
                headers={
                    "Title": f"Smart Classroom {classroom_code} ({event_type})",
                    "Priority": "high" if event_type in ("IDLE_ENERGY_WASTE", "CLASSROOM_FREE") else "default",
                    "Tags": "school,bell",
                },
                timeout=8,
            )
            if 200 <= resp.status_code < 300:
                return "SENT", f"ntfy.sh HTTP {resp.status_code} -> {topic}"
            return "FAILED", f"ntfy.sh HTTP {resp.status_code}: {resp.text[:200]}"
        except requests.RequestException as exc:
            return "FAILED", f"ntfy.sh request error: {exc}"

    if channel == "TELEGRAM_BOT":
        bot_token = _get_setting(db, "telegram_bot_token", "").strip() or (settings.telegram_bot_token or "").strip()
        chat_id = _get_setting(db, "telegram_chat_id", "").strip() or (settings.telegram_chat_id or "").strip()
        if not bot_token or not chat_id:
            return "NOT_CONFIGURED", "Enter Telegram Bot Token and Chat ID in Settings"
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        try:
            resp = requests.post(
                url,
                json={"chat_id": chat_id, "text": message},
                timeout=8,
            )
            if 200 <= resp.status_code < 300:
                return "SENT", f"Telegram sent to chat {chat_id}"
            return "FAILED", f"Telegram HTTP {resp.status_code}: {resp.text[:200]}"
        except requests.RequestException as exc:
            return "FAILED", f"Telegram request error: {exc}"

    if channel in ("WHATSAPP_TWILIO", "SMS_TWILIO"):
        sid = settings.twilio_account_sid
        token = settings.twilio_auth_token
        if not sid or not token:
            return "NOT_CONFIGURED", "Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in .env / Vercel Env"
        if not phone:
            return "NOT_CONFIGURED", "Set teacher phone number in Settings"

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
        api_key = _get_setting(db, "callmebot_api_key", "").strip() or (settings.callmebot_api_key or "").strip()
        if not api_key or not phone:
            return "NOT_CONFIGURED", "Enter your CallMeBot API key and WhatsApp phone number in Settings"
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
        hook = _get_setting(db, "notification_webhook_url", "").strip() or (settings.notification_webhook_url or "").strip()
        if not hook:
            return "NOT_CONFIGURED", "Enter your Webhook URL (n8n/Zapier/Make/IFTTT) in Settings"
        try:
            resp = requests.post(
                hook,
                json={
                    "classroom_code": classroom_code,
                    "event_type": event_type,
                    "teacher_name": teacher_name,
                    "phone": phone,
                    "message": message,
                    "power_w": power_w,
                    "timestamp": datetime.utcnow().isoformat(),
                },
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
    student_count: int | None = None,
) -> NotificationLog | None:
    """Check preferences/cooldown, send alert when appropriate, and log outcome."""
    settings = get_settings()
    teacher_name = _get_setting(db, "teacher_name", settings.teacher_name)
    teacher_phone = (_get_setting(db, "teacher_phone", settings.teacher_phone) or settings.teacher_phone).replace(" ", "").replace("-", "")
    channel = _get_setting(db, "notify_channel", settings.notify_channel)
    cooldown_sec = int(_get_setting(db, "notify_cooldown_sec", "5") or "5")

    if not force_send:
        if event_type == "CLASSROOM_FREE" and _get_setting(db, "notify_on_free", "true").lower() != "true":
            return None
        if event_type == "STUDENTS_PRESENT" and _get_setting(db, "notify_on_presence", "true").lower() != "true":
            return None
        if event_type == "IDLE_ENERGY_WASTE" and _get_setting(db, "notify_on_idle_waste", "true").lower() != "true":
            return None

        # Cooldown check (small 400ms tolerance so a 5s timer never skips a tick due to jitter)
        jitter_ms = max(500, cooldown_sec * 1000 - 400)
        cutoff = now - timedelta(milliseconds=jitter_ms)
        recent = (
            db.query(NotificationLog)
            .filter(
                NotificationLog.classroom_id == classroom.id,
                NotificationLog.event_type == event_type,
                NotificationLog.mode == mode,
                NotificationLog.created_at > cutoff,
            )
            .first()
        )
        if recent:
            return None

    msg = build_presence_message(
        classroom, event_type, teacher_name, now, power_w=power_w, student_count=student_count
    )

    # In DEMO mode, only send externally if explicitly triggered (Test button or Live Camera)
    if mode == "DEMO" and not force_send and not allow_external_in_demo:
        status, detail = "DEMO_LOGGED", "Simulated in DEMO mode (use Test button or LIVE mode to send externally)"
    else:
        status, detail = _send_via_provider(
            db,
            channel,
            teacher_phone,
            msg,
            classroom_code=classroom.code,
            event_type=event_type,
            teacher_name=teacher_name,
            power_w=power_w,
        )

    if channel == "NTFY_PUSH":
        recipient = f"ntfy:{_get_setting(db, 'ntfy_topic', '').strip() or 'NOT SET'}"
    elif channel == "TELEGRAM_BOT":
        recipient = f"tg:{_get_setting(db, 'telegram_chat_id', '').strip() or 'NOT SET'}"
    elif channel == "WEBHOOK":
        recipient = "Webhook Agent"
    else:
        recipient = mask_phone(teacher_phone)

    log_entry = NotificationLog(
        classroom_id=classroom.id,
        event_type=event_type,
        channel=channel,
        recipient_masked=recipient,
        message_body=msg,
        delivery_status=status,
        provider_response=detail,
        mode=mode,
        created_at=now,
    )
    db.add(log_entry)
    return log_entry
