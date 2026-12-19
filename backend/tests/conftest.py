import os
import uuid
from datetime import UTC, datetime

# Point at the test database before the app reads its settings.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://salon:salon@localhost:5432/salon_test")
os.environ["ENVIRONMENT"] = "test"
os.environ["REFRESH_COOKIE_SECURE"] = "false"  # the test client talks plain http
os.environ["EMAIL_BACKEND"] = "console"
os.environ["WHATSAPP_BACKEND"] = "console"
os.environ["META_ACCESS_TOKEN"] = ""
os.environ["META_APP_SECRET"] = ""
os.environ["META_VERIFY_TOKEN"] = ""

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.api.routes.auth import login_limiter, sensitive_limiter  # noqa: E402
from app.db.session import dispose_engine, get_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.services import email as mailer  # noqa: E402

API = "/api/v1"
PASSWORD = "Str0ng-pass!"
_phone_n = 1000


def _next_phone() -> str:
    global _phone_n
    phone = f"98765{_phone_n:05d}"
    _phone_n += 1
    return phone


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def _schema():
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        for t in (
            "user_role", "salon_status", "token_purpose", "invoice_status",
            "appointment_status", "appointment_source", "package_status",
        ):
            await conn.execute(text(f"DROP TYPE IF EXISTS {t} CASCADE"))
        await conn.run_sync(Base.metadata.create_all)
    yield
    await dispose_engine()


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def _clean():
    yield
    async with get_engine().begin() as conn:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    login_limiter.reset()
    sensitive_limiter.reset()
    mailer.outbox.clear()


@pytest_asyncio.fixture(loop_scope="session")
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def grant_pro(tenant_id: str) -> None:
    """Existing desk tests expect every module to stay available."""
    from app.db.session import get_sessionmaker
    from app.models import Tenant
    from app.services.entitlements import ensure_defaults, ensure_subscription

    async with get_sessionmaker()() as db:
        await ensure_defaults(db)
        tenant = await db.get(Tenant, uuid.UUID(tenant_id))
        sub = await ensure_subscription(db, tenant)
        sub.plan = "pro"
        sub.prepaid = True
        sub.prepaid_at = datetime.now(UTC)
        tenant.license_plan = "pro"
        await db.commit()


async def register_owner(
    client: AsyncClient,
    email="owner@glow.in",
    business="Glow Salon",
    phone: str | None = None,
    *,
    grant_pro_plan: bool = True,
) -> dict:
    r = await client.post(
        f"{API}/auth/register",
        json={
            "name": "Geeta",
            "email": email,
            "phone": phone or _next_phone(),
            "businessName": business,
            "businessType": "Salon",
            "password": PASSWORD,
        },
    )
    assert r.status_code == 201, r.text
    data = r.json()
    if grant_pro_plan:
        await grant_pro(data["user"]["tenant"]["id"])
    return data


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def last_token_from_email() -> str:
    body = mailer.plain_body(mailer.outbox[-1])
    return body.split("token=")[1].split()[0]


async def invite_and_accept(client: AsyncClient, owner_token: str, *, email: str, role: str, salon_ids: list[str]) -> dict:
    r = await client.post(
        f"{API}/users",
        headers=auth(owner_token),
        json={
            "fullName": email.split("@")[0],
            "email": email,
            "role": role,
            "salonIds": salon_ids,
        },
    )
    assert r.status_code == 201, r.text
    token = last_token_from_email()
    body = {"token": token, "password": PASSWORD}
    if role == "super_admin":
        body.update({
            "salonName": "Glow Test Salon",
            "acceptedTerms": True,
        })
    r2 = await client.post(f"{API}/auth/accept-invite", json=body)
    assert r2.status_code == 200, r2.text
    client.cookies.clear()
    return {"user": r.json(), "token": r2.json()["accessToken"]}


@pytest.fixture
def api():
    return API
