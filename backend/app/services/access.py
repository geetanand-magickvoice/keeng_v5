"""Who can reach which salons, and which modules each role sees.

Every endpoint that returns salon data goes through `accessible_salon_ids` /
`ensure_salon_access`, so the rules live in one place and are enforced in the
API rather than in the UI.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Forbidden, NotFound
from app.models import REVENUE_ROLES, Membership, Role, Salon, SalonStatus, Tenant, User

# Module key -> (label, path, description, release)
MODULES: dict[str, tuple[str, str, str, str]] = {
    "dashboard": ("Dashboard", "/dashboard", "Today at a glance", "V1"),
    "appointments": ("Appointments", "/dashboard/appointments", "Bookings and live calendar", "V2"),
    "customers": ("Customers", "/dashboard/customers", "Profiles, history and notes", "V2"),
    "billing": ("Bills", "/dashboard/billing", "GST invoices and payments", "V3"),
    "staff": ("Staff", "/dashboard/staff", "Profiles, shifts and commission", "V2"),
    "services": ("Catalogue", "/dashboard/catalogue", "Service catalogue and pricing", "V2"),
    "inventory": ("Inventory", "/dashboard/inventory", "Products and stock", "V3"),
    "membership": ("Membership", "/dashboard/membership", "Memberships, packages, loyalty", "V2"),
    "marketing": ("Reminders", "/dashboard/marketing", "Payment and appointment reminders", "V3"),
    "reports": ("Reports", "/dashboard/reports", "Sales, staff and customer reports", "V3"),
    "branches": ("Salons", "/dashboard/branches", "Salons and Super Admin access", "V1"),
    "settings": ("Settings", "/dashboard/settings", "Team access, login invites, and password resets", "V1"),
}

# Modules live in the current release.
RELEASED = {
    "dashboard", "branches", "settings", "appointments", "customers", "staff", "services", "membership",
    "billing", "inventory", "marketing", "reports",
}

# The website owner and a super admin grant access. The salon desk runs the floor.
_FLOOR = ["billing", "staff", "services", "inventory"]
_OWNER_MODULES = [key for key in MODULES if key not in _FLOOR]

ROLE_MODULES: dict[Role, list[str]] = {
    # Platform admin: invite Super Admins, dashboard, payment/appointment reminders,
    # and enable login / password reset for their people.
    Role.platform_admin: ["dashboard", "branches", "marketing", "settings"],
    Role.super_admin: [*_OWNER_MODULES, "services", "staff", "billing", "inventory"],
    # One salon, full desk. Creating salons stays with the platform admin.
    Role.admin: [key for key in MODULES if key != "branches"],
    Role.manager: ["dashboard", "appointments", "customers", "staff", "services", "membership", "inventory", "billing", "settings"],
    Role.employee: ["dashboard", "appointments", "customers", "billing", "staff", "services", "inventory", "membership", "settings"],
    Role.staff: ["dashboard", "appointments", "services", "settings"],
    Role.customer: ["dashboard", "appointments", "settings"],
}


def modules_for(role: Role) -> list[str]:
    return ROLE_MODULES[role]


def can_view_revenue(user: User) -> bool:
    return user.role in REVENUE_ROLES


async def is_website_owner(db: AsyncSession, user: User) -> bool:
    """Keeng Platform Admin, not a salon business owner."""
    if user.role != Role.platform_admin or user.tenant_id is None:
        return False
    tenant = await db.get(Tenant, user.tenant_id)
    return bool(tenant and (tenant.business_type or "").lower() == "platform")


async def accessible_salon_ids(db: AsyncSession, user: User, *, include_inactive: bool = True) -> list[uuid.UUID]:
    """Salon ids this user may read. Customers get none here (they use the public listing)."""
    if user.role == Role.customer or user.tenant_id is None:
        return []
    if await is_website_owner(db, user):
        q = (
            select(Salon.id)
            .join(Tenant, Tenant.id == Salon.tenant_id)
            .where(func.lower(Tenant.business_type) != "platform")
        )
    else:
        q = select(Salon.id).where(Salon.tenant_id == user.tenant_id)
        if user.role != Role.platform_admin:
            q = q.join(Membership, Membership.salon_id == Salon.id).where(Membership.user_id == user.id)
    if not include_inactive:
        q = q.where(Salon.status == SalonStatus.active)
    return list((await db.scalars(q.order_by(Salon.created_at))).all())


async def ensure_salon_access(db: AsyncSession, user: User, salon_id: uuid.UUID) -> Salon:
    """Return the salon if the user may access it. Unknown and forbidden look the same (404)."""
    salon = await db.get(Salon, salon_id)
    if salon is None:
        raise NotFound("Salon not found")
    if await is_website_owner(db, user):
        tenant = await db.get(Tenant, salon.tenant_id)
        if tenant is None or (tenant.business_type or "").lower() == "platform":
            raise NotFound("Salon not found")
        return salon
    if salon.tenant_id != user.tenant_id:
        raise NotFound("Salon not found")
    if user.role == Role.platform_admin:
        return salon
    member = await db.get(Membership, (user.id, salon_id))
    if member is None:
        raise NotFound("Salon not found")
    return salon


def require_role(user: User, *roles: Role) -> None:
    if user.role not in roles:
        raise Forbidden("You do not have permission to do this")


async def ensure_phone_available(
    db: AsyncSession, phone: str | None, *, except_user_id: uuid.UUID | None = None
) -> None:
    """A phone number identifies one account, so login by phone is unambiguous."""
    if not phone:
        return
    q = select(User.id).where(User.phone == phone)
    if except_user_id is not None:
        q = q.where(User.id != except_user_id)
    if await db.scalar(q):
        raise Conflict("An account with this phone number already exists", code="phone_taken")
