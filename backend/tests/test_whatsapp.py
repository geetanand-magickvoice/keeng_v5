"""WhatsApp settings, AiSensy webhook rebooking, and loyalty redemption."""

import hashlib
import hmac
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.whatsapp import inbound_text, parse_when, signature_ok
from tests.conftest import API, auth, invite_and_accept, register_owner

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _event(event_id: str, phone: str, text: str) -> dict:
    return {
        "id": event_id,
        "created_at": 1764100000,
        "topic": "message.sender.user",
        "delivery_attempt": 1,
        "app_id": "app",
        "webhook_id": "wh",
        "project_id": "proj",
        "data": {
            "message": {
                "type": "message",
                "id": f"msg-{event_id}",
                "project_id": "proj",
                "phone_number": phone,
                "contact_id": "contact",
                "message_content": {"text": text},
                "message_type": "TEXT",
                "is_HSM": False,
                "sender": "USER",
            }
        },
    }


async def _desk(client):
    owner = await register_owner(client, email="wa-owner@example.com", business="WhatsApp Salon")
    salon_id = owner["user"]["salons"][0]["id"]
    desk = await invite_and_accept(
        client, owner["accessToken"], email="wa-desk@example.com", role="employee", salon_ids=[salon_id]
    )
    return owner, salon_id, desk


async def test_signature_and_time_parsing():
    body = b'{"topic":"message.sender.user"}'
    secret = "topsecret"
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert signature_ok(secret, body, digest)
    assert signature_ok(secret, body, f"sha256={digest}")
    assert not signature_ok(secret, body, "nope")
    assert inbound_text({"message_content": {"interactive": {"button_reply": {"id": "rebook", "title": "Book again"}}}}) == "rebook"

    now = datetime(2026, 11, 25, 8, 0, tzinfo=UTC)  # 1:30pm IST
    booked = parse_when("tomorrow 4pm", now)
    assert booked is not None
    local = booked.astimezone(UTC)
    assert local.day == 26
    assert booked.astimezone(ZoneInfo("Asia/Kolkata")).hour == 16
    assert parse_when("yesterday", now) is None


async def test_whatsapp_comes_with_the_salon_and_rebooks(client, monkeypatch):
    owner, salon_id, desk = await _desk(client)
    token = desk["token"]
    settings = await client.get(f"{API}/whatsapp/settings?salonId={salon_id}", headers=auth(owner["accessToken"]))
    assert settings.status_code == 200, settings.text
    body = settings.json()
    assert body["enabled"] is True
    assert body["mode"] == "log"
    assert "webhooks/aisensy" in body["webhookUrl"]
    assert "keeng_confirmation" in body["templates"]

    saved = await client.put(
        f"{API}/whatsapp/settings?salonId={salon_id}",
        headers=auth(owner["accessToken"]),
        json={"googleReviewUrl": "https://g.page/r/keeng", "winbackDays": 30, "pointsPerHundred": 2, "pointValue": 1},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["googleReviewUrl"] == "https://g.page/r/keeng"
    assert saved.json()["pointsPerHundred"] == 2

    bad = await client.put(
        f"{API}/whatsapp/settings?salonId={salon_id}",
        headers=auth(owner["accessToken"]),
        json={"googleReviewUrl": "not a link"},
    )
    assert bad.status_code == 400

    service = await client.post(
        f"{API}/services",
        headers=auth(token),
        json={"salonId": salon_id, "name": "Haircut", "durationMinutes": 30, "price": 500},
    )
    assert service.status_code == 201, service.text
    customer = await client.post(
        f"{API}/customers",
        headers=auth(token),
        json={"salonId": salon_id, "fullName": "Meera Shah", "phone": "9001110091"},
    )
    assert customer.status_code == 201, customer.text
    booked = await client.post(
        f"{API}/appointments",
        headers=auth(token),
        json={
            "salonId": salon_id,
            "serviceId": service.json()["id"],
            "startsAt": "2026-12-20T11:00:00+05:30",
            "staffUserId": desk["user"]["id"],
            "customerId": customer.json()["id"],
        },
    )
    assert booked.status_code == 201, booked.text

    async def post_chat(event_id: str, text: str):
        response = await client.post(f"{API}/webhooks/aisensy", json=_event(event_id, "919001110091", text))
        assert response.status_code == 200, response.text
        return response

    await post_chat("evt-hi", "Hi")
    await post_chat("evt-hi", "Hi")  # AiSensy retry must not send a second menu
    await post_chat("evt-1", "1")
    await post_chat("evt-service", "1")
    await post_chat("evt-when", "tomorrow 4pm")

    listed = await client.get(f"{API}/whatsapp/messages?salonId={salon_id}", headers=auth(token))
    assert listed.status_code == 200, listed.text
    texts = [row["body"] for row in listed.json()]
    assert any("booked for" in item for item in texts)
    assert sum("How do you want to proceed" in item for item in texts) == 1
    assert any(item.startswith("Booked.") and "Haircut" in item for item in texts)

    from app.core.config import Settings

    monkeypatch.setattr(
        "app.api.routes.whatsapp.get_settings",
        lambda: Settings(
            environment="production",
            jwt_secret="production-secret-key-must-be-32-chars-min",
            aisensy_webhook_secret="topsecret",
            refresh_cookie_secure=True,
        ),
    )
    rejected = await client.post(f"{API}/webhooks/aisensy", json=_event("evt-bad", "919001110091", "Hi"))
    assert rejected.status_code == 401


def _meta_message(message_id: str, phone: str, text: str) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "1155627996956577",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "1481476755052550"},
                            "messages": [
                                {
                                    "from": phone,
                                    "id": message_id,
                                    "timestamp": "1764100000",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


async def test_meta_webhook_opens_the_rebook_menu(client):
    owner = await register_owner(client, email="meta-owner@example.com", business="Meta Salon")
    salon_id = owner["user"]["salons"][0]["id"]
    desk = await invite_and_accept(
        client, owner["accessToken"], email="meta-desk@example.com", role="employee", salon_ids=[salon_id]
    )
    token = desk["token"]
    await client.post(
        f"{API}/customers",
        headers=auth(token),
        json={"salonId": salon_id, "fullName": "Asha Rao", "phone": "9001110093"},
    )
    first = await client.post(f"{API}/webhooks/whatsapp", json=_meta_message("wamid-hi", "919001110093", "Hi"))
    assert first.status_code == 200, first.text
    again = await client.post(f"{API}/webhooks/whatsapp", json=_meta_message("wamid-hi", "919001110093", "Hi"))
    assert again.status_code == 200, again.text
    listed = await client.get(f"{API}/whatsapp/messages?salonId={salon_id}", headers=auth(token))
    texts = [row["body"] for row in listed.json()]
    assert sum("How do you want to proceed" in item for item in texts) == 1

    from app.core.config import Settings

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(
        "app.api.routes.whatsapp.get_settings",
        lambda: Settings(
            environment="production",
            jwt_secret="production-secret-key-must-be-32-chars-min",
            meta_app_secret="topsecret",
            meta_verify_token="verify-me",
            refresh_cookie_secure=True,
        ),
    )
    try:
        missing = await client.get(
            f"{API}/webhooks/whatsapp",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "123"},
        )
        assert missing.status_code == 403
        ok = await client.get(
            f"{API}/webhooks/whatsapp",
            params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "123"},
        )
        assert ok.status_code == 200
        assert ok.text == "123"
        rejected = await client.post(f"{API}/webhooks/whatsapp", json=_meta_message("wamid-bad", "919001110093", "Hi"))
        assert rejected.status_code == 401
    finally:
        monkeypatch.undo()


async def test_loyalty_points_redeem_on_the_bill(client):
    owner = await register_owner(client, email="loyalty-owner@example.com", business="Loyalty Salon")
    salon_id = owner["user"]["salons"][0]["id"]
    desk = await invite_and_accept(
        client, owner["accessToken"], email="loyalty-desk@example.com", role="employee", salon_ids=[salon_id]
    )
    token = desk["token"]
    service = await client.post(
        f"{API}/services",
        headers=auth(token),
        json={"salonId": salon_id, "name": "Trim", "durationMinutes": 30, "price": 500},
    )
    assert service.status_code == 201, service.text
    first = await client.post(
        f"{API}/invoices",
        headers=auth(token),
        json={
            "salonId": salon_id,
            "customerName": "Neel Iyer",
            "customerPhone": "9001110092",
            "payNow": True,
            "payMethod": "upi",
            "staffUserId": desk["user"]["id"],
            "lines": [{"kind": "service", "refId": service.json()["id"], "qty": 1}],
        },
    )
    assert first.status_code == 201, first.text
    assert first.json()["total"] == 590
    customers = await client.get(f"{API}/customers?salonId={salon_id}", headers=auth(token))
    person = next(row for row in customers.json() if row["phone"] == "9001110092")
    assert person["loyaltyPoints"] == 5

    second = await client.post(
        f"{API}/invoices",
        headers=auth(token),
        json={
            "salonId": salon_id,
            "customerId": person["id"],
            "payNow": True,
            "payMethod": "cash",
            "redeemPoints": 5,
            "staffUserId": desk["user"]["id"],
            "lines": [{"kind": "service", "refId": service.json()["id"], "qty": 1}],
        },
    )
    assert second.status_code == 201, second.text
    assert second.json()["total"] == 585
    customers = await client.get(f"{API}/customers?salonId={salon_id}", headers=auth(token))
    person = next(row for row in customers.json() if row["phone"] == "9001110092")
    assert person["loyaltyPoints"] == 5

    messages = await client.get(f"{API}/whatsapp/messages?salonId={salon_id}", headers=auth(token))
    assert any(row["kind"] == "invoice" for row in messages.json())
