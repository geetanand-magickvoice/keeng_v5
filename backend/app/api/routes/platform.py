"""Platform Admin billing config and per-client feature flags.

Every endpoint here is restricted to the Keeng Platform Admin.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, client_ip
from app.core.errors import Forbidden, NotFound
from app.models import Feature, Membership, Role, Salon, Tenant, TenantFeatureFlag, User
from app.schemas import (
    BillingConfigIn,
    BillingConfigOut,
    ClientFlagOut,
    ClientFlagsIn,
    ClientFlagsOut,
    PlatformClientOut,
    PlatformClientSalonOut,
)
from app.services.audit import audit
from app.services.entitlements import (
    ensure_defaults,
    ensure_subscription,
    get_config,
    is_master_admin,
    trial_active,
)

router = APIRouter(prefix="/platform", tags=["platform"])


async def _require_master(db: DB, user: CurrentUser) -> None:
    if not await is_master_admin(db, user):
        raise Forbidden("Only the Platform Admin can manage plans and feature flags")


@router.get("/billing-config", response_model=BillingConfigOut)
async def get_billing_config(user: CurrentUser, db: DB) -> BillingConfigOut:
    await _require_master(db, user)
    config = await get_config(db)
    return BillingConfigOut(trial_days_x=config.trial_days_x, pro_plan_amount_y=float(config.pro_plan_amount_y))


@router.put("/billing-config", response_model=BillingConfigOut)
async def update_billing_config(body: BillingConfigIn, user: CurrentUser, request: Request, db: DB) -> BillingConfigOut:
    await _require_master(db, user)
    config = await get_config(db)
    config.trial_days_x = body.trial_days_x
    config.pro_plan_amount_y = body.pro_plan_amount_y
    config.updated_by = user.id
    config.updated_at = datetime.now(UTC)
    audit(
        db,
        actor=user,
        action="platform.billing_config",
        target_type="billing_config",
        target_id="1",
        meta={"trialDaysX": body.trial_days_x, "proPlanAmountY": body.pro_plan_amount_y},
        ip=client_ip(request),
    )
    return BillingConfigOut(trial_days_x=config.trial_days_x, pro_plan_amount_y=float(config.pro_plan_amount_y))


def _salon_out(salon: Salon) -> PlatformClientSalonOut:
    return PlatformClientSalonOut(
        id=salon.id,
        name=salon.name,
        city=salon.city,
        status=salon.status.value if hasattr(salon.status, "value") else str(salon.status),
    )


async def _client_out(
    db: DB,
    tenant: Tenant,
    *,
    client_id: uuid.UUID,
    name: str,
    email: str | None,
    hex_code: str | None,
    salons: list[Salon],
) -> PlatformClientOut:
    sub = await ensure_subscription(db, tenant)
    return PlatformClientOut(
        id=client_id,
        tenant_id=tenant.id,
        name=name,
        email=email,
        hex_code=hex_code,
        plan="pro" if sub.plan == "pro" and sub.prepaid else "free",
        prepaid=bool(sub.prepaid),
        trial_started_at=sub.trial_started_at,
        trial_expires_at=sub.trial_expires_at,
        trial_active=trial_active(sub),
        salons=[_salon_out(salon) for salon in salons],
    )


@router.get("/clients", response_model=list[PlatformClientOut])
async def list_clients(user: CurrentUser, db: DB) -> list[PlatformClientOut]:
    await _require_master(db, user)
    await ensure_defaults(db)
    tenants = {
        tenant.id: tenant
        for tenant in (await db.scalars(select(Tenant).order_by(Tenant.created_at))).all()
        if (tenant.business_type or "").lower() != "platform"
    }
    admins = []
    if tenants:
        admins = list(
            (
                await db.scalars(
                    select(User)
                    .where(
                        User.role == Role.super_admin,
                        User.is_active.is_(True),
                        User.tenant_id.in_(list(tenants)),
                        ~User.email.like("%@removed.invalid"),
                    )
                    .order_by(User.full_name, User.email)
                )
            ).all()
        )
    out = []
    tenants_with_admin = set()
    for admin in admins:
        tenant = tenants.get(admin.tenant_id)
        if tenant is None:
            continue
        salon_ids = list(
            await db.scalars(select(Membership.salon_id).where(Membership.user_id == admin.id))
        )
        salons = []
        if salon_ids:
            salons = list(
                await db.scalars(select(Salon).where(Salon.id.in_(salon_ids)).order_by(Salon.name))
            )
        tenants_with_admin.add(tenant.id)
        out.append(
            await _client_out(
                db,
                tenant,
                client_id=admin.id,
                name=admin.full_name,
                email=admin.email,
                hex_code=admin.hex_code,
                salons=salons,
            )
        )
    for tenant in tenants.values():
        if tenant.id in tenants_with_admin:
            continue
        salons = list(
            await db.scalars(select(Salon).where(Salon.tenant_id == tenant.id).order_by(Salon.created_at))
        )
        out.append(
            await _client_out(
                db,
                tenant,
                client_id=tenant.id,
                name=tenant.name,
                email=tenant.email,
                hex_code=None,
                salons=salons,
            )
        )
    return out


@router.post("/clients/{tenant_id}/activate-pro", response_model=PlatformClientOut)
async def activate_pro(tenant_id: uuid.UUID, user: CurrentUser, request: Request, db: DB) -> PlatformClientOut:
    await _require_master(db, user)
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFound("Client not found")
    config = await get_config(db)
    sub = await ensure_subscription(db, tenant, config=config)
    sub.plan = "pro"
    sub.prepaid = True
    sub.prepaid_at = datetime.now(UTC)
    sub.prepaid_amount = float(config.pro_plan_amount_y)
    tenant.license_plan = "pro"
    audit(
        db,
        actor=user,
        action="platform.activate_pro",
        target_type="tenant",
        target_id=tenant.id,
        meta={"amount": float(config.pro_plan_amount_y)},
        ip=client_ip(request),
    )
    salons = list(await db.scalars(select(Salon).where(Salon.tenant_id == tenant.id).order_by(Salon.created_at)))
    return await _client_out(
        db,
        tenant,
        client_id=tenant.id,
        name=tenant.name,
        email=tenant.email,
        hex_code=None,
        salons=salons,
    )


@router.post("/clients/{tenant_id}/deactivate-pro", response_model=PlatformClientOut)
async def deactivate_pro(tenant_id: uuid.UUID, user: CurrentUser, request: Request, db: DB) -> PlatformClientOut:
    await _require_master(db, user)
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFound("Client not found")
    sub = await ensure_subscription(db, tenant)
    sub.plan = "free"
    sub.prepaid = False
    sub.prepaid_at = None
    tenant.license_plan = "basic"
    audit(db, actor=user, action="platform.deactivate_pro", target_type="tenant", target_id=tenant.id, ip=client_ip(request))
    salons = list(await db.scalars(select(Salon).where(Salon.tenant_id == tenant.id).order_by(Salon.created_at)))
    return await _client_out(
        db,
        tenant,
        client_id=tenant.id,
        name=tenant.name,
        email=tenant.email,
        hex_code=None,
        salons=salons,
    )


async def _flags_out(db: DB, tenant: Tenant) -> ClientFlagsOut:
    await ensure_defaults(db)
    features = (await db.scalars(select(Feature).order_by(Feature.sort_order, Feature.key))).all()
    overrides = {
        row.feature_key: row
        for row in (await db.scalars(select(TenantFeatureFlag).where(TenantFeatureFlag.tenant_id == tenant.id))).all()
    }
    items = []
    for feature in features:
        row = overrides.get(feature.key)
        items.append(
            ClientFlagOut(
                feature_key=feature.key,
                label=feature.label,
                group_key=feature.group_key,
                description=feature.description,
                is_enabled=None if row is None else bool(row.is_enabled),
                override=row is not None,
                updated_by=row.updated_by if row else None,
                updated_at=row.updated_at if row else None,
            )
        )
    sub = await ensure_subscription(db, tenant)
    return ClientFlagsOut(
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        plan="pro" if sub.plan == "pro" and sub.prepaid else "free",
        flags=items,
    )


@router.get("/clients/{tenant_id}/flags", response_model=ClientFlagsOut)
async def get_client_flags(tenant_id: uuid.UUID, user: CurrentUser, db: DB) -> ClientFlagsOut:
    await _require_master(db, user)
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFound("Client not found")
    return await _flags_out(db, tenant)


@router.put("/clients/{tenant_id}/flags", response_model=ClientFlagsOut)
async def update_client_flags(
    tenant_id: uuid.UUID, body: ClientFlagsIn, user: CurrentUser, request: Request, db: DB
) -> ClientFlagsOut:
    await _require_master(db, user)
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFound("Client not found")
    await ensure_defaults(db)
    known = set((await db.scalars(select(Feature.key))).all())
    existing = {
        row.feature_key: row
        for row in (await db.scalars(select(TenantFeatureFlag).where(TenantFeatureFlag.tenant_id == tenant.id))).all()
    }
    now = datetime.now(UTC)
    for item in body.flags:
        if item.feature_key not in known:
            raise NotFound(f"Unknown feature {item.feature_key}")
        row = existing.get(item.feature_key)
        if item.is_enabled is None:
            if row is not None:
                await db.delete(row)
            continue
        if row is None:
            db.add(
                TenantFeatureFlag(
                    tenant_id=tenant.id,
                    feature_key=item.feature_key,
                    is_enabled=item.is_enabled,
                    updated_by=user.id,
                    updated_at=now,
                )
            )
        else:
            row.is_enabled = item.is_enabled
            row.updated_by = user.id
            row.updated_at = now
    audit(
        db,
        actor=user,
        action="platform.feature_flags",
        target_type="tenant",
        target_id=tenant.id,
        ip=client_ip(request),
    )
    await db.flush()
    return await _flags_out(db, tenant)


@router.get("/features", response_model=list[ClientFlagOut])
async def list_features(user: CurrentUser, db: DB) -> list[ClientFlagOut]:
    await _require_master(db, user)
    await ensure_defaults(db)
    features = (await db.scalars(select(Feature).order_by(Feature.sort_order, Feature.key))).all()
    return [
        ClientFlagOut(
            feature_key=f.key,
            label=f.label,
            group_key=f.group_key,
            description=f.description,
            is_enabled=None,
            override=False,
        )
        for f in features
    ]
