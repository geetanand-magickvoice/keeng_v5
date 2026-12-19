"""Database models for V1: tenants, users, salons, memberships and auth tokens.

Access model (from the V1 spec, plus the employee role):
- platform_admin: owns a tenant (business) and sees every salon in it.
- super_admin:  one or more salons granted through `memberships`, including revenue.
- admin:        exactly one salon; full desk for that salon, including revenue.
- manager:      exactly one salon via `memberships`; never receives revenue.
- employee:     exactly one salon via `memberships`; front-desk work, never revenue.
- staff:        exactly one salon via `memberships`; own work and commission only.
- customer:     not tied to a tenant; browses every salon, sees own bookings.
"""

import enum
import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPk


class Role(str, enum.Enum):
    platform_admin = "platform_admin"
    super_admin = "super_admin"
    admin = "admin"
    manager = "manager"
    employee = "employee"
    staff = "staff"
    customer = "customer"


# Roles that belong to a business (tenant) and are scoped to salons.
TENANT_ROLES = {Role.platform_admin, Role.super_admin, Role.admin, Role.manager, Role.employee, Role.staff}
# Roles limited to exactly one salon.
SINGLE_SALON_ROLES = {Role.admin, Role.manager, Role.employee, Role.staff}
# People counted on a salon's team (managers, front desk, stylists).
TEAM_ROLES = {Role.manager, Role.employee, Role.staff}
# Roles allowed to see revenue figures. Managers, employees and staff never are.
REVENUE_ROLES = {Role.platform_admin, Role.super_admin, Role.admin}


class SalonStatus(str, enum.Enum):
    active = "active"
    inactive = "inactive"


class TokenPurpose(str, enum.Enum):
    password_reset = "password_reset"
    invite = "invite"


class AppointmentStatus(str, enum.Enum):
    booked = "booked"
    confirmed = "confirmed"
    checked_in = "checked_in"
    in_service = "in_service"
    completed = "completed"
    billed = "billed"
    no_show = "no_show"
    cancelled = "cancelled"


FINISHED = {AppointmentStatus.completed, AppointmentStatus.billed}


class AppointmentSource(str, enum.Enum):
    desk = "desk"
    online = "online"
    walk_in = "walk_in"


class PackageStatus(str, enum.Enum):
    active = "active"
    completed = "completed"
    expired = "expired"


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, values_callable=lambda x: [m.value for m in x], native_enum=True)


DEFAULT_NOTIFICATION_PREFS = {
    "appointmentReminders": True,
    "newBookings": True,
    "cancellations": True,
    "lowStock": True,
    "dailySummary": False,
    "weeklySummary": True,
}


class Tenant(UUIDPk, Timestamps, Base):
    """A business account. One platform_admin owns it; it holds one or more salons."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(160))
    business_type: Mapped[str] = mapped_column(String(60), default="Salon")
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(Text)
    gst_number: Mapped[str | None] = mapped_column(String(15))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    notification_prefs: Mapped[dict] = mapped_column(JSONB, default=lambda: dict(DEFAULT_NOTIFICATION_PREFS))
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Platform license: basic | pro | plus
    license_plan: Mapped[str] = mapped_column(String(20), default="basic")
    # Platform admin switches: homeService, wallet, loyalty, membership, packages.
    feature_flags: Mapped[dict | None] = mapped_column(JSONB)
    # Public random hex id, e.g. T-A3F91C2B
    hex_code: Mapped[str | None] = mapped_column(String(24), unique=True)

    salons: Mapped[list["Salon"]] = relationship(back_populates="tenant")


class User(UUIDPk, Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        # Case-insensitive unique email.
        Index("uq_users_email_lower", func.lower(text("email")), unique=True),
        Index("ix_users_tenant_role", "tenant_id", "role"),
    )

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(254))
    # Unique so a phone number can sign in to exactly one account. NULL is allowed more than once.
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(255))  # null until an invite is accepted
    role: Mapped[Role] = mapped_column(_enum(Role, "user_role"))
    job_title: Mapped[str | None] = mapped_column(String(60))
    # How many branches a super admin may have. Null means no cap.
    branch_limit: Mapped[int | None] = mapped_column(Integer)
    # Public random hex id, e.g. SA-A3F91C2B7E4D0192 (16 hex digits)
    hex_code: Mapped[str | None] = mapped_column(String(32), unique=True)
    # Random salt appended to the public catalogue URL so the desk id alone cannot open it.
    catalogue_salt: Mapped[str | None] = mapped_column(String(16))
    # Super Admin who owns this desk user (admin/manager/employee/staff). Null for SA roots.
    sponsor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Bumped on password change / forced logout; access tokens carrying an older value are rejected.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when a Super Admin accepts invite terms during onboarding.
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    allergies: Mapped[str | None] = mapped_column(Text)
    preferences: Mapped[str | None] = mapped_column(Text)

    tenant: Mapped[Tenant | None] = relationship()
    sponsor: Mapped["User | None"] = relationship(remote_side="User.id", foreign_keys=[sponsor_id])
    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", foreign_keys="Membership.user_id"
    )


class Salon(UUIDPk, Timestamps, Base):
    """A physical branch. Belongs to one tenant."""

    __tablename__ = "salons"
    __table_args__ = (Index("ix_salons_tenant_status", "tenant_id", "status"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(160))
    # Public subdomain, e.g. kingsman in kingsman.keeng.app
    slug: Mapped[str] = mapped_column(String(48), unique=True)
    # Public random hex id, e.g. S-A3F91C2B
    hex_code: Mapped[str | None] = mapped_column(String(24), unique=True)
    # Public URL path for salon brand logo, e.g. /api/v1/uploads/salons/...
    logo_url: Mapped[str | None] = mapped_column(String(500))
    city: Mapped[str | None] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[SalonStatus] = mapped_column(_enum(SalonStatus, "salon_status"), default=SalonStatus.active)

    tenant: Mapped[Tenant] = relationship(back_populates="salons")


class Membership(Base):
    """Links admins, managers, employees and staff to the salon(s) they may access."""

    __tablename__ = "memberships"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"), primary_key=True, index=True)
    granted_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(back_populates="memberships", foreign_keys=[user_id])
    salon: Mapped[Salon] = relationship()


class RefreshToken(UUIDPk, Base):
    """Rotating refresh tokens. Reuse of a rotated token revokes the whole family."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OneTimeToken(UUIDPk, Base):
    """Password-reset and invite tokens. Single use, short-lived; only the hash is stored."""

    __tablename__ = "one_time_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[TokenPurpose] = mapped_column(_enum(TokenPurpose, "token_purpose"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(UUIDPk, Base):
    """Who did what. Every access grant/revoke and user change is recorded."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_tenant_created", "tenant_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str | None] = mapped_column(String(32))
    target_id: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ServiceCategory(UUIDPk, Timestamps, Base):
    """Master service group for one salon (e.g. Haircuts, Facial)."""

    __tablename__ = "service_categories"
    __table_args__ = (
        Index("uq_service_categories_salon_name", "salon_id", "name", unique=True),
        Index("ix_service_categories_salon", "salon_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(60))
    icon: Mapped[str | None] = mapped_column(String(40))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Service(UUIDPk, Timestamps, Base):
    """A bookable sub-service under a salon category."""

    __tablename__ = "services"
    __table_args__ = (Index("ix_services_salon_active", "salon_id", "is_active"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("service_categories.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(60), default="General")
    duration_minutes: Mapped[int] = mapped_column(Integer)
    price: Mapped[float] = mapped_column(Numeric(12, 2))
    gst_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=18)
    gst_included: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_home_service: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    home_charge: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")


class Customer(UUIDPk, Timestamps, Base):
    """One person on the platform. Phone and email identify them across every salon."""

    __tablename__ = "customers"
    __table_args__ = (
        Index("ix_customers_salon", "salon_id"),
        Index("uq_customers_tenant_user", "tenant_id", "user_id", unique=True, postgresql_where=text("user_id IS NOT NULL")),
        Index("uq_customers_phone", "phone", unique=True, postgresql_where=text("phone IS NOT NULL")),
        Index("uq_customers_email", text("lower(email)"), unique=True, postgresql_where=text("email IS NOT NULL")),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(254))
    notes: Mapped[str | None] = mapped_column(Text)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    allergies: Mapped[str | None] = mapped_column(Text)
    preferences: Mapped[str | None] = mapped_column(Text)
    loyalty_points: Mapped[int] = mapped_column(Integer, default=0)
    # Cash the customer paid in. Liability until a bill spends it. Not income at top-up.
    real_wallet: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    # Free credit (pay 5000 get 7000 → bonus 2000). Spent before the real wallet.
    bonus_wallet: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    # real_wallet + bonus_wallet. Kept so older screens still show one balance.
    wallet_balance: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    share_across_branches: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class StaffProfile(UUIDPk, Timestamps, Base):
    """Service and product commission for a staff or front-desk user."""

    __tablename__ = "staff_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    commission_percent: Mapped[float] = mapped_column(Numeric(5, 2), default=10)
    product_commission_percent: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    # percent: one rate. slab: a lower rate up to slab_upto, then a higher rate. fixed: rupees per service.
    commission_kind: Mapped[str] = mapped_column(String(20), default="percent", server_default="percent")
    slab_upto: Mapped[float] = mapped_column(Numeric(12, 2), default=50000, server_default="50000")
    slab_percent: Mapped[float] = mapped_column(Numeric(5, 2), default=10, server_default="10")
    slab_after_percent: Mapped[float] = mapped_column(Numeric(5, 2), default=15, server_default="15")
    fixed_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    base_salary: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    incentive: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    advance: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    available_for_home: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class Shift(UUIDPk, Base):
    """Weekly working hours for a person at one salon. weekday: 0 Monday .. 6 Sunday."""

    __tablename__ = "shifts"
    __table_args__ = (Index("ix_shifts_user_salon", "user_id", "salon_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    weekday: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)


class StaffService(UUIDPk, Base):
    """A service this person is allowed to perform. No rows means every service."""

    __tablename__ = "staff_services"
    __table_args__ = (Index("uq_staff_services_user_service", "user_id", "service_id", unique=True),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"))


class StaffBreak(UUIDPk, Base):
    """A weekly break. weekday: 0 Monday .. 6 Sunday."""

    __tablename__ = "staff_breaks"
    __table_args__ = (Index("ix_staff_breaks_user_salon", "user_id", "salon_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    weekday: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)


class StaffLeave(UUIDPk, Base):
    """A full day off at one salon."""

    __tablename__ = "staff_leave"
    __table_args__ = (Index("uq_staff_leave_day", "user_id", "salon_id", "day", unique=True),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(200))


class StaffPayout(UUIDPk, Timestamps, Base):
    """The month's pay, marked paid by the owner. month is the first day of that month."""

    __tablename__ = "staff_payouts"
    __table_args__ = (Index("uq_staff_payout_month", "user_id", "salon_id", "month", unique=True),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    month: Mapped[date] = mapped_column(Date)
    service_pay: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    product_pay: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    status: Mapped[str] = mapped_column(String(20), default="paid")
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Appointment(UUIDPk, Timestamps, Base):
    __tablename__ = "appointments"
    __table_args__ = (
        Index("ix_appointments_salon_start", "salon_id", "starts_at"),
        Index("ix_appointments_staff_start", "staff_user_id", "starts_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="RESTRICT"))
    staff_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[AppointmentStatus] = mapped_column(
        _enum(AppointmentStatus, "appointment_status"), default=AppointmentStatus.booked
    )
    source: Mapped[AppointmentSource] = mapped_column(
        _enum(AppointmentSource, "appointment_source"), default=AppointmentSource.desk
    )
    notes: Mapped[str | None] = mapped_column(Text)
    # salon or home. Home blocks the stylist for 30 minutes before and after the service.
    place: Mapped[str] = mapped_column(String(10), default="salon", server_default="salon")
    address: Mapped[str | None] = mapped_column(Text)
    home_charge: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    # False until a salon role types the charge. A customer request stays unset.
    home_charge_set: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class Notice(UUIDPk, Timestamps, Base):
    """One bell item for one person. A booking change writes a row for each role that should see it."""

    __tablename__ = "notices"
    __table_args__ = (Index("ix_notices_user_created", "user_id", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)


class Package(UUIDPk, Timestamps, Base):
    """A prepaid bundle of sessions sold by one salon."""

    __tablename__ = "packages"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    sessions: Mapped[int] = mapped_column(Integer)
    price: Mapped[float] = mapped_column(Numeric(12, 2))
    validity_days: Mapped[int] = mapped_column(Integer, default=180)
    service_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("services.id", ondelete="SET NULL"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CustomerPackage(UUIDPk, Timestamps, Base):
    __tablename__ = "customer_packages"

    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    package_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("packages.id", ondelete="CASCADE"))
    sessions_total: Mapped[int] = mapped_column(Integer)
    sessions_used: Mapped[int] = mapped_column(Integer, default=0)
    price_paid: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    per_service_value: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[PackageStatus] = mapped_column(_enum(PackageStatus, "package_status"), default=PackageStatus.active)


class InvoiceStatus(str, enum.Enum):
    unpaid = "unpaid"
    paid = "paid"


class Product(UUIDPk, Timestamps, Base):
    """Retail stock kept at one salon."""

    __tablename__ = "products"
    __table_args__ = (Index("ix_products_salon", "salon_id"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(60), default="General")
    stock: Mapped[int] = mapped_column(Integer, default=0)
    min_stock: Mapped[int] = mapped_column(Integer, default=5)
    price: Mapped[float] = mapped_column(Numeric(12, 2))
    gst_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=18)
    supplier: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Invoice(UUIDPk, Timestamps, Base):
    """A GST bill. Revenue on the dashboard is the sum of paid invoices."""

    __tablename__ = "invoices"
    __table_args__ = (
        Index("ix_invoices_salon_paid", "salon_id", "paid_at"),
        Index("uq_invoices_appointment", "appointment_id", unique=True, postgresql_where=text("appointment_id IS NOT NULL")),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="RESTRICT"))
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("appointments.id", ondelete="SET NULL"))
    number: Mapped[str] = mapped_column(String(20))
    status: Mapped[InvoiceStatus] = mapped_column(_enum(InvoiceStatus, "invoice_status"), default=InvoiceStatus.unpaid)
    pay_method: Mapped[str | None] = mapped_column(String(20))
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2))
    discount: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    gst: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    total: Mapped[float] = mapped_column(Numeric(12, 2))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # package, membershipDiscount, bonus, points, realWallet, tender. Must sum to gross.
    settlement: Mapped[dict | None] = mapped_column(JSONB)


class MembershipPlan(UUIDPk, Timestamps, Base):
    """A status, not a balance. Silver ₹99/yr = 10% off services. The fee is income."""

    __tablename__ = "membership_plans"
    __table_args__ = (Index("ix_membership_plans_salon", "salon_id"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    annual_fee: Mapped[float] = mapped_column(Numeric(12, 2))
    discount_percent: Mapped[float] = mapped_column(Numeric(5, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class CustomerMembership(UUIDPk, Timestamps, Base):
    __tablename__ = "customer_memberships"
    __table_args__ = (Index("ix_customer_memberships_customer", "customer_id", "expires_at"),)

    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("membership_plans.id", ondelete="CASCADE"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fee: Mapped[float] = mapped_column(Numeric(12, 2))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")


class InvoiceLine(UUIDPk, Base):
    __tablename__ = "invoice_lines"

    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(160))
    qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2))
    gst_rate: Mapped[float] = mapped_column(Numeric(5, 2))
    line_total: Mapped[float] = mapped_column(Numeric(12, 2))
    service_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("services.id", ondelete="SET NULL"))
    product_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    staff_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # [{"staffUserId": "...", "percent": 60}] when more than one stylist shares the line.
    splits: Mapped[list | None] = mapped_column(JSONB)


class LoginChallenge(UUIDPk, Base):
    """Email code for a platform admin sign-in. The code itself is stored only as a hash."""

    __tablename__ = "login_challenges"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Campaign(UUIDPk, Timestamps, Base):
    """A saved reminder. WhatsApp campaigns are handed to AiSensy; SMS and email are recorded only."""

    __tablename__ = "campaigns"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    channel: Mapped[str] = mapped_column(String(20))
    audience: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    recipient_count: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SalonMessaging(UUIDPk, Timestamps, Base):
    """WhatsApp and loyalty setup for one salon. Every salon gets a row, turned on."""

    __tablename__ = "salon_messaging"

    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"), unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    google_review_url: Mapped[str | None] = mapped_column(Text)
    reminder_hours: Mapped[int] = mapped_column(Integer, default=24, server_default="24")
    feedback_hours: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    winback_days: Mapped[int] = mapped_column(Integer, default=21, server_default="21")
    points_per_hundred: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    point_value: Mapped[float] = mapped_column(Numeric(8, 2), default=1, server_default="1")
    # Optional AiSensy project for this salon. Blank uses the platform account.
    project_id: Mapped[str | None] = mapped_column(String(80))
    api_password: Mapped[str | None] = mapped_column(String(200))
    send_confirmation: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_reminder: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_reschedule: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_invoice: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_feedback: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_review: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_winback: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_birthday: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class WhatsAppMessage(UUIDPk, Timestamps, Base):
    """One inbound or outbound WhatsApp message for the salon log."""

    __tablename__ = "whatsapp_messages"
    __table_args__ = (
        Index("ix_whatsapp_messages_salon_created", "salon_id", "created_at"),
        Index("ix_whatsapp_messages_appointment_kind", "appointment_id", "kind"),
        Index("ix_whatsapp_messages_provider", "provider_message_id"),
    )

    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("appointments.id", ondelete="SET NULL"))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"))
    phone: Mapped[str] = mapped_column(String(20))
    direction: Mapped[str] = mapped_column(String(3))
    kind: Mapped[str] = mapped_column(String(30))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="logged")
    provider_message_id: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(Text)


class WhatsAppThread(UUIDPk, Timestamps, Base):
    """Where a customer is in the rebooking reply: menu, picking a service, or giving a time."""

    __tablename__ = "whatsapp_threads"
    __table_args__ = (Index("uq_whatsapp_threads_salon_phone", "salon_id", "phone", unique=True),)

    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    phone: Mapped[str] = mapped_column(String(20))
    step: Mapped[str] = mapped_column(String(20), default="menu")
    service_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("services.id", ondelete="SET NULL"))
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("appointments.id", ondelete="SET NULL"))


class CatalogueEvent(UUIDPk, Base):
    """A guest opening the public catalogue. Scans, service views, and bookings."""

    __tablename__ = "catalogue_events"
    __table_args__ = (Index("ix_catalogue_events_salon_created", "salon_id", "created_at"),)

    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    service_name: Mapped[str | None] = mapped_column(String(120))
    visitor: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookEvent(Base):
    """AiSensy retries a delivery. The event id is stored so a retry does not book twice."""

    __tablename__ = "webhook_events"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BillingConfig(Base):
    """Singleton plan prices. Platform admin edits X (trial days) and Y (Pro amount)."""

    __tablename__ = "billing_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    trial_days_x: Mapped[int] = mapped_column(Integer, default=14, server_default="14")
    pro_plan_amount_y: Mapped[float] = mapped_column(Numeric(12, 2), default=4999, server_default="4999")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class TenantSubscription(Timestamps, Base):
    """Current plan for one client/tenant."""

    __tablename__ = "tenant_subscriptions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    plan: Mapped[str] = mapped_column(String(20), default="free", server_default="free")
    trial_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    trial_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    prepaid: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    prepaid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prepaid_amount: Mapped[float | None] = mapped_column(Numeric(12, 2))


class Feature(Base):
    """Registry of toggleable product features."""

    __tablename__ = "features"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    label: Mapped[str] = mapped_column(String(80))
    group_key: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(240), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class TenantFeatureFlag(Base):
    """Per-client override. Missing row means follow the plan rules."""

    __tablename__ = "tenant_feature_flags"
    __table_args__ = (Index("uq_tenant_feature_flags_tenant_key", "tenant_id", "feature_key", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    feature_key: Mapped[str] = mapped_column(ForeignKey("features.key", ondelete="CASCADE"))
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


__all__ = [
    "AuditLog",
    "BillingConfig",
    "CatalogueEvent",
    "Base",
    "Feature",
    "Membership",
    "OneTimeToken",
    "RefreshToken",
    "REVENUE_ROLES",
    "Role",
    "SINGLE_SALON_ROLES",
    "TEAM_ROLES",
    "Salon",
    "SalonStatus",
    "TENANT_ROLES",
    "Tenant",
    "TenantFeatureFlag",
    "TenantSubscription",
    "TokenPurpose",
    "User",
]
