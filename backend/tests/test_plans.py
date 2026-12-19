"""Subscription plans and platform-admin feature flags."""

from datetime import UTC, datetime, timedelta

import pytest

from app.db.session import get_sessionmaker
from app.models import TenantSubscription
from app.services.entitlements import ensure_defaults
from tests.conftest import API, auth, invite_and_accept, register_owner

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _master(client) -> dict:
    created = await client.post(
        f"{API}/auth/register",
        json={
            "name": "Keeng Owner",
            "email": "master@keeng.example.com",
            "phone": "9000001111",
            "businessName": "Keeng",
            "businessType": "Platform",
            "password": "Str0ng-pass!",
        },
    )
    assert created.status_code == 201, created.text
    return created.json()


async def _expire_trial(tenant_id: str) -> None:
    async with get_sessionmaker()() as db:
        await ensure_defaults(db)
        sub = await db.get(TenantSubscription, tenant_id)
        sub.trial_started_at = datetime.now(UTC) - timedelta(days=30)
        sub.trial_expires_at = datetime.now(UTC) - timedelta(days=1)
        sub.plan = "free"
        sub.prepaid = False
        await db.commit()


async def test_catalogue_stays_open_and_business_is_locked_on_day_one(client):
    owner = await register_owner(client, email="free@glow.in", phone="9000002222", grant_pro_plan=False)
    token = owner["accessToken"]
    salon = owner["user"]["salons"][0]["id"]
    catalogue = await client.get(f"{API}/services", params={"salonId": salon}, headers=auth(token))
    assert catalogue.status_code == 200
    locked = await client.get(f"{API}/settings/business", headers=auth(token))
    assert locked.status_code == 403
    assert "Pro Plan" in locked.json()["error"]["message"]
    me = (await client.get(f"{API}/auth/me", headers=auth(token))).json()
    assert me["subscription"]["plan"] == "free"
    assert me["featureAccess"]["catalogue"]["allowed"] is True
    assert me["featureAccess"]["operations"]["allowed"] is True
    assert me["featureAccess"]["business"]["allowed"] is False


async def test_operations_lock_after_trial(client):
    owner = await register_owner(client, email="expired@glow.in", phone="9000003333", grant_pro_plan=False)
    token = owner["accessToken"]
    salon = owner["user"]["salons"][0]["id"]
    await _expire_trial(owner["user"]["tenant"]["id"])
    locked = await client.get(f"{API}/appointments", params={"salonId": salon}, headers=auth(token))
    assert locked.status_code == 403
    assert "Operations" in locked.json()["error"]["message"]
    catalogue = await client.get(f"{API}/services", params={"salonId": salon}, headers=auth(token))
    assert catalogue.status_code == 200


async def test_feature_flags_are_master_admin_only(client):
    salon = await register_owner(client, email="salon@glow.in", phone="9000004444", grant_pro_plan=False)
    master = await _master(client)
    tenant_id = salon["user"]["tenant"]["id"]
    denied = await client.get(f"{API}/platform/clients", headers=auth(salon["accessToken"]))
    assert denied.status_code == 403
    denied_flags = await client.get(f"{API}/platform/clients/{tenant_id}/flags", headers=auth(salon["accessToken"]))
    assert denied_flags.status_code == 403
    denied_settings = await client.get(f"{API}/settings/features", headers=auth(salon["accessToken"]))
    assert denied_settings.status_code == 403

    listed = await client.get(f"{API}/platform/clients", headers=auth(master["accessToken"]))
    assert listed.status_code == 200
    glow = next(row for row in listed.json() if row["tenantId"] == tenant_id)
    assert glow["salons"]
    master_salons = await client.get(f"{API}/salons", headers=auth(master["accessToken"]))
    assert master_salons.status_code == 200
    assert {row["id"] for row in master_salons.json()} >= {salon["user"]["salons"][0]["id"]}

    saved = await client.put(
        f"{API}/platform/clients/{tenant_id}/flags",
        headers=auth(master["accessToken"]),
        json={"flags": [{"featureKey": "catalogue", "isEnabled": False}]},
    )
    assert saved.status_code == 200, saved.text
    blocked = await client.get(
        f"{API}/services",
        params={"salonId": salon["user"]["salons"][0]["id"]},
        headers=auth(salon["accessToken"]),
    )
    assert blocked.status_code == 403
    assert "turned off" in blocked.json()["error"]["message"].lower()

    config = await client.put(
        f"{API}/platform/billing-config",
        headers=auth(master["accessToken"]),
        json={"trialDaysX": 21, "proPlanAmountY": 2499},
    )
    assert config.status_code == 200
    assert config.json()["trialDaysX"] == 21
    assert config.json()["proPlanAmountY"] == 2499
    outsider = await client.put(
        f"{API}/platform/billing-config",
        headers=auth(salon["accessToken"]),
        json={"trialDaysX": 1, "proPlanAmountY": 1},
    )
    assert outsider.status_code == 403


async def test_master_admin_team_lists_client_super_admins(client):
    salon = await register_owner(client, email="team-salon@glow.in", phone="9000005555")
    master = await _master(client)
    salon_id = salon["user"]["salons"][0]["id"]
    sa = await invite_and_accept(
        client,
        salon["accessToken"],
        email="sa-team@glow.in",
        role="super_admin",
        salon_ids=[salon_id],
    )
    listed = await client.get(f"{API}/users?pageSize=100", headers=auth(master["accessToken"]))
    assert listed.status_code == 200, listed.text
    emails = {row["email"] for row in listed.json()["items"]}
    assert sa["user"]["email"] in emails
    assert "team-salon@glow.in" not in emails

    salon_listed = await client.get(f"{API}/users?pageSize=100", headers=auth(salon["accessToken"]))
    assert salon_listed.status_code == 200
    salon_emails = {row["email"] for row in salon_listed.json()["items"]}
    assert sa["user"]["email"] in salon_emails
    assert "master@keeng.example.com" not in salon_emails

    renamed = await client.patch(
        f"{API}/users/{sa['user']['id']}",
        headers=auth(master["accessToken"]),
        json={"fullName": "Glow Super Admin"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["fullName"] == "Glow Super Admin"

    invited = await client.post(
        f"{API}/users",
        headers=auth(master["accessToken"]),
        json={
            "fullName": "Second SA",
            "email": "sa-two@glow.in",
            "role": "super_admin",
            "salonIds": [salon_id],
        },
    )
    assert invited.status_code == 409
    assert invited.json()["error"]["code"] == "salon_super_admin_taken"


async def test_master_admin_adds_salon_to_client_business(client):
    salon = await register_owner(client, email="branch-salon@glow.in", phone="9000006666")
    master = await _master(client)
    tenant_id = salon["user"]["tenant"]["id"]
    missing = await client.post(
        f"{API}/salons",
        headers=auth(master["accessToken"]),
        json={"name": "Glow West", "city": "Mumbai", "address": "West", "phone": "9876500777"},
    )
    assert missing.status_code == 400
    created = await client.post(
        f"{API}/salons",
        headers=auth(master["accessToken"]),
        json={
            "name": "Glow West",
            "city": "Mumbai",
            "address": "West",
            "phone": "9876500777",
            "tenantId": tenant_id,
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["tenantId"] == tenant_id
    listed = await client.get(f"{API}/salons", headers=auth(master["accessToken"]))
    assert "Glow West" in {row["name"] for row in listed.json()}

    activated = await client.post(
        f"{API}/platform/clients/{tenant_id}/activate-pro",
        headers=auth(master["accessToken"]),
    )
    assert activated.status_code == 200
    deactivated = await client.post(
        f"{API}/platform/clients/{tenant_id}/deactivate-pro",
        headers=auth(master["accessToken"]),
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["plan"] == "free"
