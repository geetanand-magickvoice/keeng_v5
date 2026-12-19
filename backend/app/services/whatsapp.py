"""WhatsApp for every salon, through AiSensy or the Meta Cloud API.

Transactional messages (confirmation, reminder, reschedule, invoice, feedback,
Google review) go out when a visit changes. Retention covers winback, birthday,
and offer campaigns. A customer who messages the salon gets a reply that can
book or move a visit.

Outside the 24-hour conversation window, WhatsApp only accepts an approved
template. Approve these names (the prefix is AISENSY_TEMPLATE_PREFIX):

- keeng_confirmation  name, salon, service, when
- keeng_reminder      name, salon, service, when
- keeng_reschedule    name, salon, service, when
- keeng_invoice       name, salon, invoice number, amount
- keeng_feedback      name, salon
- keeng_review        name, salon, review link
- keeng_winback       name, salon
- keeng_birthday      name, salon
- keeng_offer         name, salon, message

The webhook (topic message.sender.user, message.status.updated, contact.created)
is documented at
https://aisensy.stoplight.io/docs/project-api/56ea5a8f1cc9a-project-webhook

Transactional messages go through SandeshAI when SANDESH_API_KEY is set.
Offer, winback, and birthday campaigns stay on the log until marketing is connected.
WHATSAPP_BACKEND=console stores the text in whatsapp_messages and does not call a provider.
WHATSAPP_BACKEND=meta sends through graph.facebook.com using the phone number id.
"""

import hashlib
import hmac
import json
import logging
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError, Conflict
from app.models import (
    Appointment,
    AppointmentSource,
    AppointmentStatus,
    Customer,
    CustomerPackage,
    Invoice,
    Membership,
    Package,
    PackageStatus,
    Role,
    Salon,
    SalonMessaging,
    SalonStatus,
    Service,
    StaffService,
    User,
    WebhookEvent,
    WhatsAppMessage,
    WhatsAppThread,
)
from app.services.notices import announce_visit

log = logging.getLogger("app.whatsapp")

KOLKATA = ZoneInfo("Asia/Kolkata")
OPEN = {
    AppointmentStatus.booked,
    AppointmentStatus.confirmed,
    AppointmentStatus.checked_in,
    AppointmentStatus.in_service,
}
DONE = {AppointmentStatus.completed, AppointmentStatus.billed}
TEMPLATE_SUFFIX = {
    "confirmation": "confirmation",
    "reminder": "reminder",
    "reschedule": "reschedule",
    "invoice": "invoice",
    "feedback": "feedback",
    "review": "review",
    "winback": "winback",
    "birthday": "birthday",
    "offer": "offer",
}
MENU_BUTTONS = [("rebook", "Book again"), ("reschedule", "Reschedule"), ("loyalty", "Membership")]
# Body text keeps a word after the last variable. Meta rejects a template that starts or ends on {{n}}.
TEMPLATE_COPY = {
    "confirmation": (
        "UTILITY",
        "Hello {{1}}, thank you for choosing {{2}}. Your appointment for {{3}} is confirmed and will start at {{4}}. Please arrive a few minutes early. Reply to this chat if you need to change the visit.",
        ["Meera Shah", "Glow Salon", "Haircut", "26 Nov 4 PM"],
    ),
    "reminder": (
        "UTILITY",
        "Hello {{1}}, this is a reminder from {{2}}. Your visit for {{3}} is coming up at {{4}}. Please reply on WhatsApp if you need to move the appointment.",
        ["Meera Shah", "Glow Salon", "Haircut", "26 Nov 4 PM"],
    ),
    "reschedule": (
        "UTILITY",
        "Hello {{1}}, {{2}} has moved your visit. Your {{3}} is now booked for {{4}}. Please reply if this new time does not work for you.",
        ["Meera Shah", "Glow Salon", "Haircut", "26 Nov 4 PM"],
    ),
    "invoice": (
        "UTILITY",
        "Hello {{1}}, thank you for visiting {{2}}. Invoice {{3}} has a total of {{4}}. Please keep this message for your records.",
        ["Meera Shah", "Glow Salon", "INV-1", "590"],
    ),
    "feedback": (
        "UTILITY",
        "Hello {{1}}, thank you for visiting {{2}}. We would like to know how your visit went. Please reply to this chat and tell us.",
        ["Meera Shah", "Glow Salon"],
    ),
    "review": (
        "UTILITY",
        "Hello {{1}}, thank you for visiting {{2}}. A short Google review helps the salon. You can leave one here: {{3}}. We appreciate your time.",
        ["Meera Shah", "Glow Salon", "https://g.page/r/keeng"],
    ),
    "winback": (
        "MARKETING",
        "Hello {{1}}, it has been a while since your last visit at {{2}}. We would love to see you again. Reply to this chat and we will book your next visit.",
        ["Meera Shah", "Glow Salon"],
    ),
    "birthday": (
        "MARKETING",
        "Hello {{1}}, the team at {{2}} wishes you a very happy birthday. We would love to see you soon. Reply to this chat if you want to book a visit.",
        ["Meera Shah", "Glow Salon"],
    ),
    "offer": (
        "MARKETING",
        "Hello {{1}}, {{2}} has a new offer for you. {{3}}. Reply to this chat if you want to book a visit.",
        ["Meera Shah", "Glow Salon", "20 percent off colour this week"],
    ),
}
GREETING = {"hi", "hello", "hey", "menu", "start", "help"}
REBOOK = {"1", "rebook", "book", "book again"}
MOVE = {"2", "reschedule", "move"}
LOYALTY = {"3", "loyalty", "membership", "points"}


def signature_ok(secret: str, body: bytes, header: str | None) -> bool:
    """AiSensy signs the raw body with HMAC-SHA256. The header may be hex or sha256=hex."""
    if not header:
        return False
    offered = header.strip()
    if offered.lower().startswith("sha256="):
        offered = offered.split("=", 1)[1].strip()
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, offered)


def local_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    if len(digits) < 10:
        return None
    return digits[-10:]


def e164(phone: str) -> str:
    return "91" + local_phone(phone)


def inbound_text(message: dict) -> str:
    """Pull the words the customer sent, including a button reply id."""
    content = message.get("message_content") or message.get("messageContent") or {}
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, dict):
        content = {}
    interactive = content.get("interactive") or {}
    if isinstance(interactive, dict):
        for key in ("button_reply", "buttonReply", "list_reply", "listReply"):
            choice = interactive.get(key) or {}
            if isinstance(choice, dict) and (choice.get("id") or choice.get("title")):
                return str(choice.get("id") or choice.get("title")).strip()
    text = content.get("text")
    if isinstance(text, dict):
        text = text.get("body")
    if text:
        return str(text).strip()
    alt = message.get("text")
    if isinstance(alt, dict):
        return str(alt.get("body") or "").strip()
    return str(alt or "").strip()


def when_label(moment: datetime) -> str:
    return moment.astimezone(KOLKATA).strftime("%d %b, %I:%M %p")


def parse_when(text: str, now: datetime | None = None) -> datetime | None:
    """Read 'tomorrow 4pm', '26/11 4:30pm', or '4pm' as an IST time in the future."""
    now = now or datetime.now(UTC)
    local_now = now.astimezone(KOLKATA)
    raw = " ".join(text.strip().lower().replace(",", " ").split())
    day: date | None = None
    explicit = False
    if "tomorrow" in raw:
        day = local_now.date() + timedelta(days=1)
        raw = raw.replace("tomorrow", " ")
        explicit = True
    elif "today" in raw:
        day = local_now.date()
        raw = raw.replace("today", " ")
        explicit = True
    found = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", raw)
    if found:
        year = int(found.group(3)) if found.group(3) else local_now.year
        if year < 100:
            year += 2000
        try:
            day = date(year, int(found.group(2)), int(found.group(1)))
        except ValueError:
            return None
        raw = f"{raw[: found.start()]} {raw[found.end() :]}"
        explicit = True
    clock = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b", raw)
    if clock is None:
        return None
    if clock.group(1):
        hour = int(clock.group(1))
        minute = int(clock.group(2) or 0)
        ampm = clock.group(3)
    else:
        hour = int(clock.group(4))
        minute = int(clock.group(5))
        ampm = None
    if ampm == "pm" and hour < 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    elif ampm is None and 1 <= hour <= 8:
        hour += 12
    if hour > 23 or minute > 59:
        return None
    if day is None:
        day = local_now.date()
    try:
        local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=KOLKATA)
    except ValueError:
        return None
    if local <= local_now + timedelta(minutes=5):
        if explicit:
            return None
        local = local + timedelta(days=1)
    return local.astimezone(UTC)


def template_names() -> list[str]:
    prefix = get_settings().aisensy_template_prefix or "keeng_"
    return [f"{prefix}{suffix}" for suffix in TEMPLATE_SUFFIX.values()]


def _template(kind: str) -> str:
    prefix = get_settings().aisensy_template_prefix or "keeng_"
    return f"{prefix}{TEMPLATE_SUFFIX.get(kind, 'offer')}"


def _clean(value: str) -> str:
    return " ".join(str(value).split())[:900] or "-"


async def ensure_messaging(db: AsyncSession, salon_id: uuid.UUID) -> SalonMessaging:
    row = await db.scalar(select(SalonMessaging).where(SalonMessaging.salon_id == salon_id))
    if row is not None:
        return row
    row = SalonMessaging(salon_id=salon_id)
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        row = await db.scalar(select(SalonMessaging).where(SalonMessaging.salon_id == salon_id))
        if row is None:
            raise
    return row


TRANSACTIONAL = frozenset({"confirmation", "reminder", "reschedule", "invoice", "feedback", "review"})


def _sandesh_campaign(kind: str) -> str:
    settings = get_settings()
    named = (settings.sandesh_campaign or "").strip()
    return named or kind


def delivery_mode(messaging: SalonMessaging) -> str:
    settings = get_settings()
    if settings.sandesh_api_key:
        return "sandesh"
    if settings.whatsapp_backend == "meta":
        if settings.meta_access_token and settings.meta_phone_number_id:
            return "meta"
        return "log"
    if settings.whatsapp_backend != "aisensy":
        return "log"
    own = messaging.project_id and messaging.api_password
    shared = settings.aisensy_project_id and settings.aisensy_api_password
    return "aisensy" if own or shared else "log"


def _credentials(messaging: SalonMessaging) -> tuple[str, str] | None:
    if messaging.project_id and messaging.api_password:
        return messaging.project_id, messaging.api_password
    settings = get_settings()
    if settings.aisensy_project_id and settings.aisensy_api_password:
        return settings.aisensy_project_id, settings.aisensy_api_password
    return None


def _graph_base() -> str:
    settings = get_settings()
    version = (settings.meta_graph_version or "v25.0").strip("/")
    return f"https://graph.facebook.com/{version}"


def _meta_error(data: object, fallback: str) -> str:
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            detail = error.get("error_user_msg") or error.get("message")
            if detail:
                return str(detail)[:500]
        if data.get("message"):
            return str(data["message"])[:500]
    return fallback[:500]


def _meta_message(local: str, *, kind: str, body: str, params: list[str], session: bool, buttons: list[tuple[str, str]] | None) -> dict:
    settings = get_settings()
    payload: dict = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": e164(local),
    }
    if session and buttons:
        payload["type"] = "interactive"
        payload["interactive"] = {
            "type": "button",
            "body": {"text": body[:1024]},
            "action": {
                "buttons": [
                    {"type": "reply", "reply": {"id": bid, "title": title[:20]}}
                    for bid, title in buttons[:3]
                ]
            },
        }
    elif session:
        payload["type"] = "text"
        payload["text"] = {"preview_url": False, "body": body[:4096]}
    else:
        payload["type"] = "template"
        payload["template"] = {
            "name": _template(kind),
            "language": {"code": settings.meta_template_language or "en"},
            "components": [
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": _clean(part)} for part in params],
                }
            ],
        }
    return payload


async def _post_meta(url: str, payload: dict) -> tuple[int, object]:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        response = await client.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {settings.meta_access_token}", "Accept": "application/json"},
        )
    data: object = {}
    if response.content:
        try:
            data = response.json()
        except json.JSONDecodeError:
            data = response.text
    return response.status_code, data


async def _deliver_meta(
    row: WhatsAppMessage,
    *,
    local: str,
    kind: str,
    body: str,
    params: list[str],
    session: bool,
    buttons: list[tuple[str, str]] | None,
) -> WhatsAppMessage:
    """Send on the Cloud API. A missing template falls back to the same text inside the 24-hour window."""
    settings = get_settings()
    url = f"{_graph_base()}/{settings.meta_phone_number_id}/messages"
    payload = _meta_message(local, kind=kind, body=body, params=params, session=session, buttons=buttons)
    try:
        status, data = await _post_meta(url, payload)
        if status >= 400 and payload.get("type") == "template":
            log.warning("meta template %s failed: %s", kind, _meta_error(data, str(data)))
            status, data = await _post_meta(
                url,
                _meta_message(local, kind=kind, body=body, params=params, session=True, buttons=None),
            )
        if status >= 400:
            row.status = "failed"
            row.error = _meta_error(data, str(data))
            log.warning("meta %s failed: %s", kind, row.error)
            return row
        row.provider_message_id = _provider_id(data)
        row.status = "sent"
    except Exception as exc:
        row.status = "failed"
        row.error = str(exc)[:500]
        log.exception("meta %s failed", kind)
    return row


async def ensure_meta_templates() -> None:
    """Create the keeng_* templates on the WhatsApp Business account when they are missing."""
    settings = get_settings()
    if not (settings.meta_access_token and settings.meta_waba_id):
        return
    url = f"{_graph_base()}/{settings.meta_waba_id}/message_templates"
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        listed = await client.get(
            url,
            params={"limit": 100},
            headers={"Authorization": f"Bearer {settings.meta_access_token}"},
        )
    existing: set[str] = set()
    body = listed.json() if listed.content else {}
    if isinstance(body, dict):
        for item in body.get("data") or []:
            if isinstance(item, dict) and item.get("name"):
                existing.add(str(item["name"]))
    language = settings.meta_template_language or "en"
    for kind, (category, text, sample) in TEMPLATE_COPY.items():
        name = _template(kind)
        if name in existing:
            continue
        status, data = await _post_meta(
            url,
            {
                "name": name,
                "language": language,
                "category": category,
                "components": [
                    {"type": "BODY", "text": text, "example": {"body_text": [sample]}},
                ],
            },
        )
        if status >= 400:
            log.warning("meta template %s was not created: %s", name, _meta_error(data, str(data)))
        else:
            log.info("meta template %s submitted", name)


def _provider_id(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    messages = payload.get("messages")
    if isinstance(messages, list) and messages and isinstance(messages[0], dict):
        found = messages[0].get("id")
        if found:
            return str(found)[:120]
    for key in ("messageId", "message_id", "id"):
        if payload.get(key):
            return str(payload[key])[:120]
    return None


async def _deliver_sandesh(
    row: WhatsAppMessage,
    *,
    local: str,
    kind: str,
    params: list[str],
    contact_name: str,
) -> WhatsAppMessage:
    """Send one transactional template through a SandeshAI API campaign. Marketing is not sent here."""
    settings = get_settings()
    campaign = _sandesh_campaign(kind)
    number = e164(local)
    payload = {
        "apiKey": settings.sandesh_api_key,
        "campaignName": campaign,
        "whatsappNumber": number,
        "contactName": (contact_name or "Customer")[:80],
        "templateVariables": [_clean(part) for part in params] or [_clean(row.body)],
    }
    url = f"{settings.sandesh_base_url.rstrip('/')}/whatsapp/campaign/api/"
    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            response = await client.post(url, json=payload, headers={"Accept": "application/json"})
        data: object = {}
        if response.content:
            try:
                data = response.json()
            except json.JSONDecodeError:
                data = response.text
        if response.status_code >= 400:
            detail = data.get("msg") if isinstance(data, dict) else None
            row.status = "failed"
            row.error = str(detail or data)[:500]
            log.warning("sandesh %s failed: %s", kind, row.error)
            return row
        row.provider_message_id = _provider_id(data)
        row.status = "sent"
    except Exception as exc:
        row.status = "failed"
        row.error = str(exc)[:500]
        log.exception("sandesh %s failed", kind)
    return row


async def deliver(
    db: AsyncSession,
    *,
    salon: Salon,
    messaging: SalonMessaging,
    phone: str,
    kind: str,
    body: str,
    params: list[str],
    customer: Customer | None = None,
    appointment_id: uuid.UUID | None = None,
    invoice_id: uuid.UUID | None = None,
    session: bool = False,
    buttons: list[tuple[str, str]] | None = None,
) -> WhatsAppMessage:
    """Store the message, then hand it to AiSensy or Meta when that backend is on."""
    local = local_phone(phone) or phone
    row = WhatsAppMessage(
        salon_id=salon.id,
        customer_id=customer.id if customer else None,
        appointment_id=appointment_id,
        invoice_id=invoice_id,
        phone=local,
        direction="out",
        kind=kind,
        body=body,
        status="logged",
    )
    db.add(row)
    await db.flush()
    if not messaging.enabled:
        row.status = "skipped"
        return row
    settings = get_settings()
    if settings.sandesh_api_key and kind in TRANSACTIONAL and not session:
        return await _deliver_sandesh(
            row,
            local=local,
            kind=kind,
            params=params,
            contact_name=customer.full_name if customer else "Customer",
        )
    mode = delivery_mode(messaging)
    if mode == "sandesh" or mode == "log":
        log.info("whatsapp %s to %s: %s", kind, local, body.replace("\n", " | "))
        return row
    if mode == "meta":
        return await _deliver_meta(row, local=local, kind=kind, body=body, params=params, session=session, buttons=buttons)
    creds = _credentials(messaging)
    if creds is None:
        return row
    project_id, password = creds
    settings = get_settings()
    if session and buttons:
        payload: dict = {
            "to": e164(local),
            "type": "interactive",
            "recipient_type": "individual",
            "interactive": {
                "type": "button",
                "body": {"text": body[:1024]},
                "action": {
                    "buttons": [
                        {"type": "reply", "reply": {"id": bid, "title": title[:20]}}
                        for bid, title in buttons[:3]
                    ]
                },
            },
        }
    elif session:
        payload = {
            "to": e164(local),
            "type": "text",
            "recipient_type": "individual",
            "text": {"body": body[:4096]},
        }
    else:
        payload = {
            "to": e164(local),
            "type": "template",
            "recipient_type": "individual",
            "template": {
                "name": _template(kind),
                "language": {"policy": "deterministic", "code": settings.aisensy_template_language or "en"},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": _clean(part)} for part in params],
                    }
                ],
            },
        }
    url = f"{settings.aisensy_base_url.rstrip('/')}/project/{project_id}/messages"
    try:
        async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
            response = await client.post(
                url,
                json=payload,
                headers={"X-AiSensy-Project-API-Pwd": password, "Accept": "application/json"},
            )
        data = response.json() if response.content else {}
        if response.status_code >= 400:
            detail = data.get("message") if isinstance(data, dict) else None
            row.status = "failed"
            row.error = str(detail or response.text)[:500]
            log.warning("aisensy %s failed: %s", kind, row.error)
            return row
        row.provider_message_id = _provider_id(data)
        row.status = "sent"
    except Exception as exc:
        row.status = "failed"
        row.error = str(exc)[:500]
        log.exception("aisensy %s failed", kind)
    return row


async def _already(db: AsyncSession, *, kind: str, appointment_id: uuid.UUID | None = None, invoice_id: uuid.UUID | None = None) -> bool:
    q = select(WhatsAppMessage.id).where(
        WhatsAppMessage.kind == kind,
        WhatsAppMessage.direction == "out",
        WhatsAppMessage.status != "failed",
    )
    if appointment_id is not None:
        q = q.where(WhatsAppMessage.appointment_id == appointment_id)
    if invoice_id is not None:
        q = q.where(WhatsAppMessage.invoice_id == invoice_id)
    return (await db.scalar(q)) is not None


def _toggle(messaging: SalonMessaging, kind: str) -> bool:
    return bool(getattr(messaging, f"send_{kind}", True))


async def _send_kind(
    db: AsyncSession,
    *,
    salon: Salon,
    customer: Customer,
    kind: str,
    body: str,
    params: list[str],
    appointment: Appointment | None = None,
    invoice: Invoice | None = None,
) -> None:
    if not customer.phone:
        return
    messaging = await ensure_messaging(db, salon.id)
    if not _toggle(messaging, kind):
        return
    if appointment is not None and kind != "reschedule" and await _already(db, kind=kind, appointment_id=appointment.id):
        return
    if invoice is not None and await _already(db, kind=kind, invoice_id=invoice.id):
        return
    await deliver(
        db,
        salon=salon,
        messaging=messaging,
        phone=customer.phone,
        kind=kind,
        body=body,
        params=params,
        customer=customer,
        appointment_id=appointment.id if appointment else None,
        invoice_id=invoice.id if invoice else None,
    )


async def notify_booked(db: AsyncSession, *, appointment: Appointment, customer: Customer, service: Service, salon: Salon) -> None:
    try:
        when = when_label(appointment.starts_at)
        await _send_kind(
            db,
            salon=salon,
            customer=customer,
            kind="confirmation",
            appointment=appointment,
            body=f"Hi {customer.full_name}, your {service.name} at {salon.name} is booked for {when}.",
            params=[customer.full_name, salon.name, service.name, when],
        )
    except Exception:
        log.exception("whatsapp confirmation failed")


async def notify_moved(db: AsyncSession, *, appointment: Appointment, customer: Customer, service: Service, salon: Salon) -> None:
    try:
        when = when_label(appointment.starts_at)
        await _send_kind(
            db,
            salon=salon,
            customer=customer,
            kind="reschedule",
            appointment=appointment,
            body=f"Hi {customer.full_name}, your {service.name} at {salon.name} is now {when}.",
            params=[customer.full_name, salon.name, service.name, when],
        )
    except Exception:
        log.exception("whatsapp reschedule failed")


async def notify_invoice(db: AsyncSession, *, invoice: Invoice, customer: Customer, salon: Salon) -> None:
    try:
        amount = f"₹{float(invoice.total):,.0f}"
        await _send_kind(
            db,
            salon=salon,
            customer=customer,
            kind="invoice",
            invoice=invoice,
            appointment=None,
            body=f"Hi {customer.full_name}, invoice {invoice.number} from {salon.name} is {amount}. Thank you.",
            params=[customer.full_name, salon.name, invoice.number, amount],
        )
    except Exception:
        log.exception("whatsapp invoice failed")


async def send_offer(db: AsyncSession, *, salon: Salon, customer: Customer, message: str) -> None:
    text = message.replace("{name}", customer.full_name).replace("{salon}", salon.name)
    await _send_kind(
        db,
        salon=salon,
        customer=customer,
        kind="offer",
        body=text,
        params=[customer.full_name, salon.name, text],
    )


async def apply_loyalty(db: AsyncSession, invoice: Invoice, customer: Customer, redeem_points: int = 0) -> None:
    """Take points off the bill, then earn points on what was actually paid."""
    messaging = await ensure_messaging(db, invoice.salon_id)
    if redeem_points:
        balance = customer.loyalty_points or 0
        if redeem_points > balance:
            raise Conflict(f"{customer.full_name} has {balance} points", code="not_enough_points")
        each = round(float(messaging.point_value or 0), 2)
        if each <= 0:
            raise Conflict("Set a rupee value for a point before redeeming", code="loyalty_off")
        room = round(float(invoice.total or 0), 2)
        value = round(redeem_points * each, 2)
        if value - room > 0.001:
            cap = int(room // each) if each else 0
            raise Conflict(f"This bill can use at most {cap} points", code="too_many_points")
        customer.loyalty_points = balance - redeem_points
        invoice.discount = round(float(invoice.discount or 0) + value, 2)
        invoice.total = round(room - value, 2)
    rate = messaging.points_per_hundred or 0
    earned = int(float(invoice.total or 0) // 100) * rate
    if earned:
        customer.loyalty_points = (customer.loyalty_points or 0) + earned


def _money(value) -> str:
    return f"₹{float(value):,.0f}"


async def _services(db: AsyncSession, salon_id: uuid.UUID) -> list[Service]:
    rows = (
        await db.scalars(
            select(Service).where(Service.salon_id == salon_id, Service.is_active.is_(True)).order_by(Service.name).limit(9)
        )
    ).all()
    return list(rows)


async def _free_staff(db: AsyncSession, salon: Salon, service: Service, starts: datetime, ends: datetime) -> User | None:
    people = (
        await db.scalars(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.salon_id == salon.id,
                User.is_active.is_(True),
                User.role.in_([Role.staff, Role.employee]),
            )
            .order_by(User.full_name)
        )
    ).all()
    for person in people:
        skills = set((await db.scalars(select(StaffService.service_id).where(StaffService.user_id == person.id))).all())
        if skills and service.id not in skills:
            continue
        clash = await db.scalar(
            select(Appointment.id).where(
                Appointment.staff_user_id == person.id,
                Appointment.status.notin_([AppointmentStatus.cancelled, AppointmentStatus.no_show]),
                Appointment.starts_at < ends,
                Appointment.ends_at > starts,
            )
        )
        if clash is None:
            return person
    return None


async def _thread(db: AsyncSession, salon: Salon, customer: Customer, phone: str) -> WhatsAppThread:
    row = await db.scalar(
        select(WhatsAppThread).where(WhatsAppThread.salon_id == salon.id, WhatsAppThread.phone == phone)
    )
    if row is not None:
        row.customer_id = customer.id
        return row
    row = WhatsAppThread(salon_id=salon.id, customer_id=customer.id, phone=phone, step="menu")
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        row = await db.scalar(
            select(WhatsAppThread).where(WhatsAppThread.salon_id == salon.id, WhatsAppThread.phone == phone)
        )
        if row is None:
            raise
    return row


async def _reply(
    db: AsyncSession,
    *,
    salon: Salon,
    messaging: SalonMessaging,
    customer: Customer,
    phone: str,
    body: str,
    buttons: list[tuple[str, str]] | None = None,
    kind: str = "rebook_reply",
    appointment_id: uuid.UUID | None = None,
) -> None:
    await deliver(
        db,
        salon=salon,
        messaging=messaging,
        phone=phone,
        kind=kind,
        body=body,
        params=[],
        customer=customer,
        appointment_id=appointment_id,
        session=True,
        buttons=buttons,
    )


def _menu(customer: Customer, salon: Salon) -> str:
    return (
        f"Hi {customer.full_name}, this is {salon.name}. How do you want to proceed?\n"
        "1. Book again\n2. Reschedule\n3. Membership and loyalty\n"
        "Reply with 1, 2, or 3."
    )


async def _reply_menu(db, salon, messaging, customer, phone, thread: WhatsAppThread) -> None:
    thread.step = "menu"
    thread.service_id = None
    thread.appointment_id = None
    await _reply(db, salon=salon, messaging=messaging, customer=customer, phone=phone, body=_menu(customer, salon), buttons=MENU_BUTTONS)


async def _reply_services(db, salon, messaging, customer, phone, thread: WhatsAppThread) -> None:
    services = await _services(db, salon.id)
    if not services:
        await _reply(db, salon=salon, messaging=messaging, customer=customer, phone=phone, body=f"{salon.name} has no services listed yet. Please call the salon.")
        thread.step = "menu"
        return
    lines = [f"{i}. {row.name} ({row.duration_minutes} min, {_money(row.price)})" for i, row in enumerate(services, start=1)]
    thread.step = "service"
    thread.appointment_id = None
    await _reply(
        db,
        salon=salon,
        messaging=messaging,
        customer=customer,
        phone=phone,
        body="Which service should we book?\n" + "\n".join(lines) + "\nReply with the number.",
    )


async def _reply_loyalty(db, salon, messaging, customer, phone, thread: WhatsAppThread) -> None:
    held = (
        await db.execute(
            select(CustomerPackage, Package)
            .join(Package, Package.id == CustomerPackage.package_id)
            .where(CustomerPackage.customer_id == customer.id, CustomerPackage.status == PackageStatus.active)
            .order_by(CustomerPackage.expires_at)
        )
    ).all()
    points = customer.loyalty_points or 0
    worth = _money(points * float(messaging.point_value or 0))
    wallet = _money(customer.wallet_balance or 0)
    lines = [
        f"{customer.full_name}, you have {points} loyalty points ({worth} off a bill).",
        f"Membership wallet: {wallet}.",
    ]
    if held:
        lines.append("Memberships:")
        for pack, package in held:
            until = pack.expires_at.astimezone(KOLKATA).strftime("%d %b %Y")
            lines.append(f"- {package.name}: {pack.sessions_used} of {pack.sessions_total} used, until {until}")
    else:
        lines.append("You don't have an active membership. Ask the salon to set one up.")
    lines.append("Reply 1 to book, or 2 to reschedule.")
    thread.step = "menu"
    await _reply(db, salon=salon, messaging=messaging, customer=customer, phone=phone, body="\n".join(lines))


async def _upcoming(db: AsyncSession, customer: Customer) -> Appointment | None:
    now = datetime.now(UTC)
    return await db.scalar(
        select(Appointment)
        .where(
            Appointment.customer_id == customer.id,
            Appointment.status.in_(OPEN),
            Appointment.starts_at >= now,
        )
        .order_by(Appointment.starts_at)
    )


async def _book_or_move(
    db: AsyncSession,
    *,
    salon: Salon,
    messaging: SalonMessaging,
    customer: Customer,
    phone: str,
    thread: WhatsAppThread,
    text: str,
) -> None:
    starts = parse_when(text)
    if starts is None:
        await _reply(
            db,
            salon=salon,
            messaging=messaging,
            customer=customer,
            phone=phone,
            body='Send a time like "tomorrow 4pm" or "26/11 4:30pm".',
        )
        return
    service = await db.get(Service, thread.service_id) if thread.service_id else None
    if service is None or service.salon_id != salon.id or not service.is_active:
        await _reply_services(db, salon, messaging, customer, phone, thread)
        return
    ends = starts + timedelta(minutes=service.duration_minutes)
    if thread.appointment_id:
        appt = await db.get(Appointment, thread.appointment_id)
        if appt is None or appt.customer_id != customer.id or appt.status not in OPEN:
            thread.appointment_id = None
            thread.step = "menu"
            await _reply_menu(db, salon, messaging, customer, phone, thread)
            return
        staff = await db.get(User, appt.staff_user_id) if appt.staff_user_id else None
        clash = None
        if staff is not None:
            clash = await db.scalar(
                select(Appointment.id).where(
                    Appointment.staff_user_id == staff.id,
                    Appointment.id != appt.id,
                    Appointment.status.notin_([AppointmentStatus.cancelled, AppointmentStatus.no_show]),
                    Appointment.starts_at < ends,
                    Appointment.ends_at > starts,
                )
            )
        if staff is None or clash is not None:
            staff = await _free_staff(db, salon, service, starts, ends)
        if staff is None:
            await _reply(db, salon=salon, messaging=messaging, customer=customer, phone=phone, body="Nobody is free then. Reply with another time.")
            return
        appt.starts_at = starts
        appt.ends_at = ends
        appt.staff_user_id = staff.id
        await db.flush()
        await announce_visit(db, salon=salon, customer=customer, service=service, staff=staff, event="rescheduled", when=starts)
        thread.step = "menu"
        thread.appointment_id = None
        when = when_label(starts)
        await _reply(
            db,
            salon=salon,
            messaging=messaging,
            customer=customer,
            phone=phone,
            kind="reschedule",
            appointment_id=appt.id,
            body=f"Moved. Your {service.name} at {salon.name} is now {when} with {staff.full_name}.",
        )
        return

    staff = await _free_staff(db, salon, service, starts, ends)
    if staff is None:
        await _reply(
            db,
            salon=salon,
            messaging=messaging,
            customer=customer,
            phone=phone,
            body="Nobody is free then. Reply with another time, or call the salon.",
        )
        return
    appt = Appointment(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        customer_id=customer.id,
        service_id=service.id,
        staff_user_id=staff.id,
        starts_at=starts,
        ends_at=ends,
        status=AppointmentStatus.booked,
        source=AppointmentSource.online,
        notes="Booked on WhatsApp",
    )
    db.add(appt)
    await db.flush()
    await announce_visit(db, salon=salon, customer=customer, service=service, staff=staff, event="booked", when=starts)
    thread.step = "menu"
    thread.service_id = None
    when = when_label(starts)
    await _reply(
        db,
        salon=salon,
        messaging=messaging,
        customer=customer,
        phone=phone,
        kind="confirmation",
        appointment_id=appt.id,
        body=f"Booked. {service.name} at {salon.name} on {when} with {staff.full_name}. We'll remind you before you come.",
    )


async def handle_inbound(db: AsyncSession, message: dict, project_id: str | None) -> None:
    phone = local_phone(str(message.get("phone_number") or message.get("phoneNumber") or ""))
    text = inbound_text(message)
    sender = message.get("sender")
    if isinstance(sender, str) and sender.upper() not in {"USER", "CUSTOMER"}:
        return
    if message.get("is_HSM") is True or message.get("isHSM") is True:
        return
    if phone is None:
        return
    customer = await db.scalar(select(Customer).where(Customer.phone == phone))
    salon: Salon | None = None
    if customer is not None:
        salon = await db.get(Salon, customer.salon_id)
    elif project_id:
        owned = await db.scalar(select(SalonMessaging).where(SalonMessaging.project_id == project_id))
        if owned is not None:
            salon = await db.get(Salon, owned.salon_id)
    if salon is None or salon.status != SalonStatus.active:
        log.info("whatsapp inbound from %s has no salon", phone)
        return
    messaging = await ensure_messaging(db, salon.id)
    db.add(
        WhatsAppMessage(
            salon_id=salon.id,
            customer_id=customer.id if customer else None,
            phone=phone,
            direction="in",
            kind="inbound",
            body=text or "[unsupported message]",
            status="received",
            provider_message_id=(str(message.get("id"))[:120] if message.get("id") else None),
        )
    )
    await db.flush()
    if customer is None or not messaging.enabled:
        if customer is None and messaging.enabled:
            log.info("whatsapp inbound %s is not a customer of %s", phone, salon.name)
        return
    thread = await _thread(db, salon, customer, phone)
    token = text.strip().lower()
    if token in GREETING or (thread.step == "menu" and token not in REBOOK | MOVE | LOYALTY):
        await _reply_menu(db, salon, messaging, customer, phone, thread)
        return
    if thread.step == "menu" and token in REBOOK:
        await _reply_services(db, salon, messaging, customer, phone, thread)
        return
    if thread.step == "menu" and token in MOVE:
        appt = await _upcoming(db, customer)
        if appt is None:
            await _reply(db, salon=salon, messaging=messaging, customer=customer, phone=phone, body="You don't have an upcoming visit. Reply 1 to book one.")
            return
        service = await db.get(Service, appt.service_id)
        thread.step = "when"
        thread.appointment_id = appt.id
        thread.service_id = appt.service_id
        name = service.name if service else "your visit"
        await _reply(
            db,
            salon=salon,
            messaging=messaging,
            customer=customer,
            phone=phone,
            body=f"Your {name} is {when_label(appt.starts_at)}. Reply with the new time, for example \"tomorrow 4pm\".",
        )
        return
    if thread.step == "menu" and token in LOYALTY:
        await _reply_loyalty(db, salon, messaging, customer, phone, thread)
        return
    if thread.step == "service":
        services = await _services(db, salon.id)
        number = re.search(r"\d+", token)
        pick = int(number.group()) if number else 0
        if not 1 <= pick <= len(services):
            await _reply_services(db, salon, messaging, customer, phone, thread)
            return
        service = services[pick - 1]
        thread.service_id = service.id
        thread.step = "when"
        thread.appointment_id = None
        await _reply(
            db,
            salon=salon,
            messaging=messaging,
            customer=customer,
            phone=phone,
            body=f"{service.name}. Reply with a time, for example \"tomorrow 4pm\" or \"26/11 4:30pm\".",
        )
        return
    if thread.step == "when":
        await _book_or_move(db, salon=salon, messaging=messaging, customer=customer, phone=phone, thread=thread, text=text)


def _status_name(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return {
        "sent": "sent",
        "delivered": "delivered",
        "read": "read",
        "failed": "failed",
        "enqueued": "sent",
    }.get(value.lower())


async def handle_status(db: AsyncSession, message: dict) -> None:
    provider_id = message.get("id")
    status = _status_name(message.get("status"))
    if not provider_id or status is None:
        return
    row = await db.scalar(select(WhatsAppMessage).where(WhatsAppMessage.provider_message_id == str(provider_id)[:120]))
    if row is None:
        return
    row.status = status
    if status == "failed":
        row.error = str(message.get("failure_reason") or message.get("error") or "failed")[:500]


async def claim_event(db: AsyncSession, event_id: str) -> bool:
    try:
        async with db.begin_nested():
            db.add(WebhookEvent(id=event_id[:80]))
            await db.flush()
    except IntegrityError:
        return False
    return True


def meta_inbound(message: dict) -> dict:
    """Shape a Cloud API message the same way the AiSensy inbound handler reads it."""
    kind = message.get("type")
    content: dict = {}
    if kind == "text":
        content = {"text": (message.get("text") or {}).get("body", "")}
    elif kind == "interactive":
        content = {"interactive": message.get("interactive") or {}}
    elif kind == "button":
        button = message.get("button") or {}
        content = {
            "interactive": {
                "button_reply": {"id": button.get("payload") or button.get("text"), "title": button.get("text")},
            }
        }
    return {"phone_number": message.get("from"), "sender": "USER", "message_content": content}


async def receive_meta(db: AsyncSession, payload: dict, raw: bytes) -> None:
    entries = payload.get("entry")
    if not isinstance(entries, list) or not entries:
        event_id = hashlib.sha256(raw).hexdigest()[:40]
        await claim_event(db, event_id)
        return
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            value = change.get("value") or {}
            if not isinstance(value, dict):
                continue
            for status in value.get("statuses") or []:
                if not isinstance(status, dict):
                    continue
                marker = f"status:{status.get('id')}:{status.get('status')}"
                if not await claim_event(db, marker):
                    continue
                reason = None
                errors = status.get("errors") or []
                if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                    reason = errors[0].get("title") or errors[0].get("message")
                await handle_status(db, {"id": status.get("id"), "status": status.get("status"), "failure_reason": reason})
            for message in value.get("messages") or []:
                if not isinstance(message, dict):
                    continue
                marker = str(message.get("id") or "") or hashlib.sha256(raw).hexdigest()[:40]
                if not await claim_event(db, marker):
                    continue
                await handle_inbound(db, meta_inbound(message), None)


async def receive(db: AsyncSession, payload: dict, raw: bytes) -> None:
    event_id = str(payload.get("id") or "") or hashlib.sha256(raw).hexdigest()[:40]
    if not await claim_event(db, event_id):
        return
    topic = str(payload.get("topic") or "")
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        return
    project_id = payload.get("project_id") or payload.get("projectId")
    if topic == "message.sender.user":
        message = data.get("message") or {}
        if isinstance(message, dict):
            await handle_inbound(db, message, str(project_id) if project_id else None)
    elif topic == "message.status.updated":
        message = data.get("message") or {}
        if isinstance(message, dict):
            await handle_status(db, message)
    # contact.created is accepted so AiSensy stops retrying; the salon book stays the source of customers.


async def _sent_since(db: AsyncSession, *, customer_id: uuid.UUID, kind: str, since: datetime) -> bool:
    row = await db.scalar(
        select(WhatsAppMessage.id).where(
            WhatsAppMessage.customer_id == customer_id,
            WhatsAppMessage.kind == kind,
            WhatsAppMessage.direction == "out",
            WhatsAppMessage.status != "failed",
            WhatsAppMessage.created_at >= since,
        )
    )
    return row is not None


async def dispatch_due(db: AsyncSession, *, salon_id: uuid.UUID | None = None) -> int:
    """Send reminders, feedback, review asks, winback, and birthday notes that are due."""
    q = select(Salon).where(Salon.status == SalonStatus.active)
    if salon_id is not None:
        q = q.where(Salon.id == salon_id)
    salons = (await db.scalars(q)).all()
    sent = 0
    now = datetime.now(UTC)
    today = now.astimezone(KOLKATA).date()
    for salon in salons:
        messaging = await ensure_messaging(db, salon.id)
        if not messaging.enabled:
            continue
        sent += await _due_reminders(db, salon, messaging, now)
        sent += await _due_after_visit(db, salon, messaging, now)
        sent += await _due_winback(db, salon, messaging, today)
        sent += await _due_birthdays(db, salon, messaging, today)
    return sent


async def _due_reminders(db: AsyncSession, salon: Salon, messaging: SalonMessaging, now: datetime) -> int:
    if not messaging.send_reminder:
        return 0
    until = now + timedelta(hours=messaging.reminder_hours or 24)
    rows = (
        await db.execute(
            select(Appointment, Customer, Service)
            .join(Customer, Customer.id == Appointment.customer_id)
            .join(Service, Service.id == Appointment.service_id)
            .where(
                Appointment.salon_id == salon.id,
                Appointment.status.in_([AppointmentStatus.booked, AppointmentStatus.confirmed]),
                Appointment.starts_at > now,
                Appointment.starts_at <= until,
            )
        )
    ).all()
    count = 0
    for appt, customer, service in rows:
        if await _already(db, kind="reminder", appointment_id=appt.id):
            continue
        before = await _send_count(db, customer)
        when = when_label(appt.starts_at)
        await _send_kind(
            db,
            salon=salon,
            customer=customer,
            kind="reminder",
            appointment=appt,
            body=f"Reminder: {service.name} at {salon.name} is {when}. Reply on WhatsApp if you need to move it.",
            params=[customer.full_name, salon.name, service.name, when],
        )
        if await _send_count(db, customer) > before:
            count += 1
    return count


async def _send_count(db: AsyncSession, customer: Customer) -> int:
    rows = (
        await db.scalars(select(WhatsAppMessage.id).where(WhatsAppMessage.customer_id == customer.id))
    ).all()
    return len(rows)


async def _due_after_visit(db: AsyncSession, salon: Salon, messaging: SalonMessaging, now: datetime) -> int:
    cutoff = now - timedelta(hours=messaging.feedback_hours or 3)
    rows = (
        await db.execute(
            select(Appointment, Customer)
            .join(Customer, Customer.id == Appointment.customer_id)
            .where(
                Appointment.salon_id == salon.id,
                Appointment.status.in_(DONE),
                Appointment.ends_at <= cutoff,
                Appointment.ends_at >= now - timedelta(days=7),
            )
        )
    ).all()
    count = 0
    for appt, customer in rows:
        feedback_sent = await _already(db, kind="feedback", appointment_id=appt.id)
        if messaging.send_feedback and not feedback_sent:
            await _send_kind(
                db,
                salon=salon,
                customer=customer,
                kind="feedback",
                appointment=appt,
                body=f"Hi {customer.full_name}, how was your visit at {salon.name}? Reply here and tell us.",
                params=[customer.full_name, salon.name],
            )
            count += 1
            continue
        if not messaging.send_review or not messaging.google_review_url:
            continue
        if messaging.send_feedback and not feedback_sent:
            continue
        if await _already(db, kind="review", appointment_id=appt.id):
            continue
        await _send_kind(
            db,
            salon=salon,
            customer=customer,
            kind="review",
            appointment=appt,
            body=f"Hi {customer.full_name}, a Google review helps {salon.name}. {messaging.google_review_url}",
            params=[customer.full_name, salon.name, messaging.google_review_url],
        )
        count += 1
    return count


async def _due_winback(db: AsyncSession, salon: Salon, messaging: SalonMessaging, today: date) -> int:
    if not messaging.send_winback:
        return 0
    customers = (
        await db.scalars(select(Customer).where(Customer.salon_id == salon.id, Customer.phone.is_not(None)))
    ).all()
    if not customers:
        return 0
    history = (
        await db.scalars(select(Appointment).where(Appointment.customer_id.in_([row.id for row in customers])))
    ).all()
    grouped: dict[uuid.UUID, list[Appointment]] = {}
    for appt in history:
        grouped.setdefault(appt.customer_id, []).append(appt)
    now = datetime.now(UTC)
    count = 0
    for customer in customers:
        visits = grouped.get(customer.id, [])
        done = [appt for appt in visits if appt.status in DONE and appt.starts_at <= now]
        upcoming = [appt for appt in visits if appt.status in OPEN and appt.starts_at >= now]
        if not done or upcoming:
            continue
        last = max(done, key=lambda appt: appt.starts_at)
        days = (today - last.starts_at.astimezone(KOLKATA).date()).days
        if days < (messaging.winback_days or 21):
            continue
        if await _sent_since(db, customer_id=customer.id, kind="winback", since=last.starts_at):
            continue
        await _send_kind(
            db,
            salon=salon,
            customer=customer,
            kind="winback",
            body=f"Hi {customer.full_name}, it's been a while since {salon.name}. Reply 1 and we'll book your next visit.",
            params=[customer.full_name, salon.name],
        )
        count += 1
    return count


def _birthday_today(dob: date | None, today: date) -> bool:
    if dob is None:
        return False
    if dob.month == 2 and dob.day == 29 and today.month == 2 and today.day == 28:
        try:
            date(today.year, 2, 29)
        except ValueError:
            return True
    return dob.month == today.month and dob.day == today.day


async def _due_birthdays(db: AsyncSession, salon: Salon, messaging: SalonMessaging, today: date) -> int:
    if not messaging.send_birthday:
        return 0
    customers = (
        await db.scalars(
            select(Customer).where(
                Customer.salon_id == salon.id,
                Customer.phone.is_not(None),
                Customer.date_of_birth.is_not(None),
            )
        )
    ).all()
    year_start = datetime(today.year, 1, 1, tzinfo=KOLKATA)
    count = 0
    for customer in customers:
        if not _birthday_today(customer.date_of_birth, today):
            continue
        if await _sent_since(db, customer_id=customer.id, kind="birthday", since=year_start):
            continue
        await _send_kind(
            db,
            salon=salon,
            customer=customer,
            kind="birthday",
            body=f"Happy birthday, {customer.full_name}. {salon.name} would love to see you.",
            params=[customer.full_name, salon.name],
        )
        count += 1
    return count


def webhook_url(request_base: str) -> str:
    settings = get_settings()
    base = (settings.public_api_url or request_base).rstrip("/")
    path = "whatsapp" if settings.whatsapp_backend == "meta" else "aisensy"
    return f"{base}{settings.api_prefix}/webhooks/{path}"


def check_review_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not cleaned.startswith(("http://", "https://")):
        raise AppError("The Google review link must start with https://", code="bad_url")
    if len(cleaned) > 400:
        raise AppError("The Google review link is too long", code="bad_url")
    return cleaned
