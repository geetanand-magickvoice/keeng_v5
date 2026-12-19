"""WhatsApp settings, the message log, and the AiSensy project webhook."""

import json
import uuid

from fastapi import APIRouter, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError, Forbidden, Unauthorized
from app.models import REVENUE_ROLES, Role, SalonMessaging, WhatsAppMessage
from app.schemas import DispatchOut, MessagingIn, MessagingOut, WhatsAppMessageOut
from app.services.access import ensure_salon_access, require_role
from app.services.whatsapp import (
    check_review_url,
    delivery_mode,
    dispatch_due,
    ensure_messaging,
    receive,
    receive_meta,
    signature_ok,
    template_names,
    webhook_url,
)

router = APIRouter(tags=["whatsapp"])

READERS = {*REVENUE_ROLES, Role.manager, Role.employee}
WRITERS = {*REVENUE_ROLES, Role.manager}
TOGGLES = (
    "enabled",
    "reminder_hours",
    "feedback_hours",
    "winback_days",
    "points_per_hundred",
    "point_value",
    "send_confirmation",
    "send_reminder",
    "send_reschedule",
    "send_invoice",
    "send_feedback",
    "send_review",
    "send_winback",
    "send_birthday",
)


def _out(row: SalonMessaging, request: Request) -> MessagingOut:
    return MessagingOut(
        salon_id=row.salon_id,
        enabled=row.enabled,
        google_review_url=row.google_review_url,
        reminder_hours=row.reminder_hours,
        feedback_hours=row.feedback_hours,
        winback_days=row.winback_days,
        points_per_hundred=row.points_per_hundred,
        point_value=float(row.point_value or 0),
        project_id=row.project_id,
        has_api_password=bool(row.api_password),
        send_confirmation=row.send_confirmation,
        send_reminder=row.send_reminder,
        send_reschedule=row.send_reschedule,
        send_invoice=row.send_invoice,
        send_feedback=row.send_feedback,
        send_review=row.send_review,
        send_winback=row.send_winback,
        send_birthday=row.send_birthday,
        mode=delivery_mode(row),
        webhook_url=webhook_url(str(request.base_url)),
        templates=template_names(),
    )


@router.get("/whatsapp/settings", response_model=MessagingOut)
async def get_messaging(user: CurrentUser, db: DB, request: Request, salon_id: uuid.UUID = Query(alias="salonId")) -> MessagingOut:
    require_role(user, *READERS)
    salon = await ensure_salon_access(db, user, salon_id)
    return _out(await ensure_messaging(db, salon.id), request)


@router.put("/whatsapp/settings", response_model=MessagingOut)
async def update_messaging(body: MessagingIn, user: CurrentUser, db: DB, request: Request, salon_id: uuid.UUID = Query(alias="salonId")) -> MessagingOut:
    require_role(user, *WRITERS)
    salon = await ensure_salon_access(db, user, salon_id)
    row = await ensure_messaging(db, salon.id)
    incoming = body.model_dump(exclude_unset=True)
    if {"project_id", "api_password"} & incoming.keys() and user.role not in REVENUE_ROLES:
        raise Forbidden("Only an owner or admin can set the WhatsApp API key")
    if "google_review_url" in incoming:
        row.google_review_url = check_review_url(incoming.pop("google_review_url"))
    if "project_id" in incoming:
        project = (incoming.pop("project_id") or "").strip()
        row.project_id = project or None
    if "api_password" in incoming:
        secret = incoming.pop("api_password") or ""
        row.api_password = secret.strip() or None
    for key in TOGGLES:
        if key in incoming and incoming[key] is not None:
            setattr(row, key, incoming[key])
    await db.flush()
    return _out(row, request)


@router.get("/whatsapp/messages", response_model=list[WhatsAppMessageOut])
async def list_messages(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[WhatsAppMessageOut]:
    require_role(user, *READERS)
    salon = await ensure_salon_access(db, user, salon_id)
    rows = (
        await db.scalars(
            select(WhatsAppMessage)
            .where(WhatsAppMessage.salon_id == salon.id)
            .order_by(WhatsAppMessage.created_at.desc())
            .limit(80)
        )
    ).all()
    return [
        WhatsAppMessageOut(
            id=row.id,
            phone=row.phone,
            direction=row.direction,
            kind=row.kind,
            body=row.body,
            status=row.status,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/whatsapp/dispatch", response_model=DispatchOut)
async def run_due(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> DispatchOut:
    """Send reminders, feedback, reviews, winback, and birthday messages that are due."""
    require_role(user, *WRITERS)
    salon = await ensure_salon_access(db, user, salon_id)
    return DispatchOut(sent=await dispatch_due(db, salon_id=salon.id))


@router.post("/webhooks/aisensy")
async def aisensy_webhook(request: Request, db: DB) -> dict:
    """AiSensy Project Webhook. Topics: message.sender.user, message.status.updated, contact.created."""
    raw = await request.body()
    settings = get_settings()
    header = request.headers.get("x-aisensy-signature") or request.headers.get("x-signature")
    if settings.aisensy_webhook_secret:
        if not signature_ok(settings.aisensy_webhook_secret, raw, header):
            raise Unauthorized("Invalid webhook signature", code="bad_signature")
    elif settings.environment == "production":
        raise Unauthorized("Webhook secret is not configured", code="webhook_secret_missing")
    if not raw:
        return {"ok": True}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise AppError("Webhook body must be JSON", code="bad_webhook") from None
    if not isinstance(payload, dict):
        return {"ok": True}
    # request.json() consumes the body; the signature used the raw bytes already read.
    await receive(db, payload, raw)
    return {"ok": True}


@router.get("/webhooks/whatsapp")
async def meta_webhook_verify(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> PlainTextResponse:
    """Meta calls this once when the webhook URL is saved. The body must be the challenge, as text."""
    settings = get_settings()
    if hub_mode == "subscribe" and settings.meta_verify_token and hub_verify_token == settings.meta_verify_token:
        return PlainTextResponse(hub_challenge)
    raise Forbidden("Webhook verify token does not match")


@router.post("/webhooks/whatsapp")
async def meta_webhook(request: Request, db: DB) -> dict:
    """Cloud API webhook. Incoming messages and delivery statuses."""
    raw = await request.body()
    settings = get_settings()
    header = request.headers.get("x-hub-signature-256")
    if settings.meta_app_secret:
        if not signature_ok(settings.meta_app_secret, raw, header):
            raise Unauthorized("Invalid webhook signature", code="bad_signature")
    elif settings.environment == "production":
        raise Unauthorized("Webhook secret is not configured", code="webhook_secret_missing")
    if not raw:
        return {"ok": True}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise AppError("Webhook body must be JSON", code="bad_webhook") from None
    if not isinstance(payload, dict):
        return {"ok": True}
    await receive_meta(db, payload, raw)
    return {"ok": True}
