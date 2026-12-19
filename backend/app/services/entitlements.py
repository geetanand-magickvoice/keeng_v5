"""Plan rules, trial expiry, and per-client feature-flag overrides.

Access is decided in one place:
1. A Platform Admin OFF override blocks the feature.
2. A Platform Admin ON override unlocks the feature even when the plan would lock it.
3. Otherwise Free/Pro + trial rules apply.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Forbidden
from app.models import (
    BillingConfig,
    Feature,
    Role,
    Tenant,
    TenantFeatureFlag,
    TenantSubscription,
    User,
)

DEFAULT_TRIAL_DAYS = 14
DEFAULT_PRO_AMOUNT = 4999.0

FEATURE_DEFS: list[tuple[str, str, str, str, int]] = [
    ("catalogue", "Catalogue", "catalogue", "Service catalogue and pricing", 10),
    ("operations", "Operations", "operations", "Appointments, customers, staff, bills, and stock", 20),
    ("business", "Business", "business", "Membership, marketing, reports, branches, and settings", 30),
    ("dashboard", "Dashboard", "dashboard", "Today at a glance", 40),
    ("services", "Catalogue desk", "catalogue", "Desk catalogue editor", 50),
    ("appointments", "Appointments", "operations", "Bookings and live calendar", 60),
    ("calendar", "Calendar", "operations", "Chair calendar", 70),
    ("customers", "Customers", "operations", "Profiles, history and notes", 80),
    ("billing", "Bills", "operations", "GST invoices and payments", 90),
    ("staff", "Staff", "operations", "Profiles, shifts and commission", 100),
    ("inventory", "Inventory", "operations", "Products and stock", 110),
    ("membership", "Membership", "business", "Memberships, packages, loyalty", 120),
    ("marketing", "Marketing", "business", "Reminders and campaigns", 130),
    ("reports", "Reports", "business", "Sales, staff and customer reports", 140),
    ("branches", "Branches", "business", "Salons and Super Admin access", 150),
    ("settings", "Settings", "business", "Team access, login invites, and password resets", 160),
    ("homeService", "Home service", "operations", "Customer home-visit requests", 170),
    ("wallet", "Wallet", "business", "Customer wallet and bonus credit", 180),
    ("loyalty", "Loyalty", "business", "Loyalty points", 190),
    ("packages", "Packages", "business", "Prepaid visit packages", 200),
]

FEATURE_GROUP = {key: group for key, _label, group, _desc, _order in FEATURE_DEFS}

# Paths that stay open for every signed-in role.
_SKIP_PREFIXES = (
    "/health",
    "/ready",
    "/api/v1/auth",
    "/api/v1/public",
    "/api/v1/platform",
    "/api/v1/webhooks",
    "/api/v1/uploads",
    "/api/v1/me/",
    "/api/v1/notifications",
)

_PATH_FEATURES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^/api/v1/service-categories"), "catalogue"),
    (re.compile(r"^/api/v1/services"), "catalogue"),
    (re.compile(r"^/api/v1/catalogue-report"), "catalogue"),
    (re.compile(r"^/api/v1/appointments"), "operations"),
    (re.compile(r"^/api/v1/customers/.+/wallet"), "business"),
    (re.compile(r"^/api/v1/customers"), "operations"),
    (re.compile(r"^/api/v1/staff"), "operations"),
    (re.compile(r"^/api/v1/invoices"), "operations"),
    (re.compile(r"^/api/v1/products"), "operations"),
    (re.compile(r"^/api/v1/packages"), "business"),
    (re.compile(r"^/api/v1/customer-packages"), "business"),
    (re.compile(r"^/api/v1/membership-plans"), "business"),
    (re.compile(r"^/api/v1/customer-memberships"), "business"),
    (re.compile(r"^/api/v1/campaigns"), "business"),
    (re.compile(r"^/api/v1/reports"), "business"),
    (re.compile(r"^/api/v1/whatsapp"), "business"),
    (re.compile(r"^/api/v1/settings"), "business"),
    (re.compile(r"^/api/v1/users"), "business"),
    (re.compile(r"^/api/v1/dashboard"), "dashboard"),
]


@dataclass
class AccessDecision:
    allowed: bool
    feature: str
    group: str
    reason: str
    message: str
    trial_days: int
    pro_amount: float
    plan: str
    prepaid: bool
    trial_active: bool


def _now() -> datetime:
    return datetime.now(UTC)


async def ensure_master_admin(db: AsyncSession) -> None:
    """Create the Keeng website owner when the bootstrap credentials are set and unused."""
    from sqlalchemy import func

    from app.core.config import get_settings
    from app.core.security import hash_password

    settings = get_settings()
    email = (settings.platform_admin_email or "").strip().lower()
    password = settings.platform_admin_password or ""
    if not email or not password or len(password) < 8:
        return
    existing = await db.scalar(select(User).where(func.lower(User.email) == email))
    if existing is not None:
        return
    phone = (settings.platform_admin_phone or "").strip() or None
    if phone and await db.scalar(select(User.id).where(User.phone == phone)):
        phone = None
    tenant = Tenant(
        name=settings.platform_admin_business_name or "Keeng",
        business_type="Platform",
        email=email,
        phone=phone,
        license_plan="pro",
    )
    db.add(tenant)
    await db.flush()
    owner = User(
        tenant_id=tenant.id,
        email=email,
        phone=phone,
        full_name=settings.platform_admin_name or "Platform Admin",
        password_hash=hash_password(password),
        role=Role.platform_admin,
        job_title="Website owner",
    )
    db.add(owner)
    await db.flush()
    await start_trial(db, tenant)
    sub = await db.get(TenantSubscription, tenant.id)
    if sub is not None:
        sub.plan = "pro"
        sub.prepaid = True
        sub.prepaid_at = _now()
        sub.prepaid_amount = _money((await get_config(db)).pro_plan_amount_y)


async def ensure_defaults(db: AsyncSession) -> BillingConfig:
    config = await db.get(BillingConfig, 1)
    if config is None:
        config = BillingConfig(id=1, trial_days_x=DEFAULT_TRIAL_DAYS, pro_plan_amount_y=DEFAULT_PRO_AMOUNT)
        db.add(config)
        await db.flush()
    existing = set((await db.scalars(select(Feature.key))).all())
    for key, label, group, desc, order in FEATURE_DEFS:
        if key not in existing:
            db.add(Feature(key=key, label=label, group_key=group, description=desc, sort_order=order))
    await db.flush()
    tenants = (await db.scalars(select(Tenant))).all()
    for tenant in tenants:
        await ensure_subscription(db, tenant, config=config)
    await ensure_master_admin(db)
    return config


async def get_config(db: AsyncSession) -> BillingConfig:
    config = await db.get(BillingConfig, 1)
    if config is None:
        config = await ensure_defaults(db)
    return config


async def ensure_subscription(
    db: AsyncSession, tenant: Tenant, *, config: BillingConfig | None = None
) -> TenantSubscription:
    row = await db.get(TenantSubscription, tenant.id)
    if row is not None:
        return row
    config = config or await get_config(db)
    start = tenant.created_at or _now()
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    expires = tenant.trial_ends_at or (start + timedelta(days=int(config.trial_days_x)))
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    prepaid = (tenant.license_plan or "").lower() in {"pro", "plus"}
    row = TenantSubscription(
        tenant_id=tenant.id,
        plan="pro" if prepaid else "free",
        trial_started_at=start,
        trial_expires_at=expires,
        prepaid=prepaid,
        prepaid_at=_now() if prepaid else None,
        prepaid_amount=float(config.pro_plan_amount_y) if prepaid else None,
    )
    db.add(row)
    await db.flush()
    return row


async def start_trial(db: AsyncSession, tenant: Tenant) -> TenantSubscription:
    config = await get_config(db)
    start = _now()
    expires = start + timedelta(days=int(config.trial_days_x))
    tenant.trial_ends_at = expires
    tenant.license_plan = "basic"
    row = await db.get(TenantSubscription, tenant.id)
    if row is None:
        row = TenantSubscription(
            tenant_id=tenant.id,
            plan="free",
            trial_started_at=start,
            trial_expires_at=expires,
            prepaid=False,
        )
        db.add(row)
    else:
        row.plan = "free"
        row.trial_started_at = start
        row.trial_expires_at = expires
        row.prepaid = False
        row.prepaid_at = None
        row.prepaid_amount = None
    await db.flush()
    return row


async def is_master_admin(db: AsyncSession, user: User) -> bool:
    if user.role != Role.platform_admin or user.tenant_id is None:
        return False
    tenant = await db.get(Tenant, user.tenant_id)
    return bool(tenant and (tenant.business_type or "").lower() == "platform")


def trial_active(sub: TenantSubscription, now: datetime | None = None) -> bool:
    now = now or _now()
    expires = sub.trial_expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    return now < expires


def plan_allows(group: str, sub: TenantSubscription) -> bool:
    if group in {"catalogue", "dashboard"}:
        return True
    pro = sub.plan == "pro" and sub.prepaid
    if group == "operations":
        return pro or trial_active(sub)
    if group == "business":
        return pro
    return True


async def _overrides(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, bool]:
    rows = (
        await db.scalars(select(TenantFeatureFlag).where(TenantFeatureFlag.tenant_id == tenant_id))
    ).all()
    return {row.feature_key: bool(row.is_enabled) for row in rows}


def _money(value) -> float:
    return float(value or 0)


async def decide(db: AsyncSession, user: User, feature: str) -> AccessDecision:
    config = await get_config(db)
    group = FEATURE_GROUP.get(feature, feature)
    amount = _money(config.pro_plan_amount_y)
    days = int(config.trial_days_x)
    if user.role == Role.customer or user.tenant_id is None:
        return AccessDecision(True, feature, group, "customer", "", days, amount, "free", False, False)
    if await is_master_admin(db, user):
        return AccessDecision(True, feature, group, "master_admin", "", days, amount, "pro", True, False)

    tenant = await db.get(Tenant, user.tenant_id)
    if tenant is None:
        return AccessDecision(True, feature, group, "no_tenant", "", days, amount, "free", False, False)
    sub = await ensure_subscription(db, tenant, config=config)
    flags = await _overrides(db, tenant.id)
    trial_on = trial_active(sub)
    plan = "pro" if sub.plan == "pro" and sub.prepaid else "free"

    def blocked(reason: str, message: str) -> AccessDecision:
        return AccessDecision(False, feature, group, reason, message, days, amount, plan, sub.prepaid, trial_on)

    def allowed(reason: str) -> AccessDecision:
        return AccessDecision(True, feature, group, reason, "", days, amount, plan, sub.prepaid, trial_on)

    if flags.get(feature) is False or flags.get(group) is False:
        label = feature if flags.get(feature) is False else group
        return blocked("flag_off", f"{label.replace('_', ' ').title()} is turned off for this salon.")
    if flags.get(feature) is True or flags.get(group) is True:
        return allowed("flag_on")
    if plan_allows(group, sub):
        return allowed("plan")
    if group == "operations":
        return blocked(
            "trial_expired",
            f"Operations is locked after the {days}-day trial. Prepay ₹{amount:.0f} to activate the Pro Plan.",
        )
    if group == "business":
        return blocked(
            "pro_required",
            f"Business is available on the Pro Plan. Prepay ₹{amount:.0f} to unlock it.",
        )
    return blocked("locked", "This feature is locked for this salon.")


async def ensure_feature(db: AsyncSession, user: User, feature: str) -> AccessDecision:
    decision = await decide(db, user, feature)
    if not decision.allowed:
        raise Forbidden(
            decision.message,
            code=decision.reason,
            details={
                "feature": decision.feature,
                "group": decision.group,
                "reason": decision.reason,
                "trialDays": decision.trial_days,
                "proPlanAmount": decision.pro_amount,
                "plan": decision.plan,
            },
        )
    return decision


def feature_for_request(method: str, path: str) -> str | None:
    if any(path == prefix or path.startswith(prefix) for prefix in _SKIP_PREFIXES):
        return None
    if path.startswith("/api/v1/salons"):
        if method.upper() == "GET":
            return None
        return "business"
    for pattern, feature in _PATH_FEATURES:
        if pattern.search(path):
            return feature
    return None


async def enforce_request(db: AsyncSession, user: User, method: str, path: str) -> None:
    feature = feature_for_request(method, path)
    if feature:
        await ensure_feature(db, user, feature)


async def access_map(db: AsyncSession, user: User) -> dict[str, dict]:
    out = {}
    for key, _label, group, _desc, _order in FEATURE_DEFS:
        decision = await decide(db, user, key)
        out[key] = {
            "allowed": decision.allowed,
            "group": group,
            "reason": decision.reason,
            "message": decision.message,
        }
    return out


async def subscription_payload(db: AsyncSession, user: User) -> dict | None:
    if user.tenant_id is None:
        return None
    tenant = await db.get(Tenant, user.tenant_id)
    if tenant is None:
        return None
    config = await get_config(db)
    sub = await ensure_subscription(db, tenant, config=config)
    return {
        "plan": "pro" if sub.plan == "pro" and sub.prepaid else "free",
        "prepaid": bool(sub.prepaid),
        "trialDays": int(config.trial_days_x),
        "proPlanAmount": _money(config.pro_plan_amount_y),
        "trialStartedAt": sub.trial_started_at,
        "trialExpiresAt": sub.trial_expires_at,
        "trialActive": trial_active(sub),
    }


async def tenant_allows(db: AsyncSession, tenant: Tenant | None, feature: str) -> bool:
    if tenant is None:
        return True
    config = await get_config(db)
    sub = await ensure_subscription(db, tenant, config=config)
    flags = await _overrides(db, tenant.id)
    group = FEATURE_GROUP.get(feature, feature)
    if flags.get(feature) is False or flags.get(group) is False:
        return False
    if flags.get(feature) is True or flags.get(group) is True:
        return True
    return plan_allows(group, sub)


async def resolved_legacy_flags(db: AsyncSession, user: User) -> dict[str, bool]:
    """Keep the existing homeService/wallet/... keys in /auth/me."""
    keys = ("homeService", "wallet", "loyalty", "membership", "packages")
    out = {}
    for key in keys:
        out[key] = (await decide(db, user, key)).allowed
    return out
