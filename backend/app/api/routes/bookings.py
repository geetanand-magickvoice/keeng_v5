"""Services, customers, staff shifts, appointments, and packages.

Line prices are shown to whoever can open the appointment. Salon revenue
totals stay on the dashboard, and only for roles that already see revenue.
"""

import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import aliased

from app.api.deps import DB, CurrentUser
from app.core.errors import Conflict, Forbidden, NotFound
from app.data.service_catalogue import SAMPLE_CATALOGUE
from app.models import (
    FINISHED,
    Appointment,
    AppointmentSource,
    CatalogueEvent,
    AppointmentStatus,
    Customer,
    CustomerPackage,
    Membership,
    Notice,
    Package,
    PackageStatus,
    Role,
    Salon,
    SalonStatus,
    Tenant,
    Service,
    ServiceCategory,
    Shift,
    StaffBreak,
    StaffLeave,
    StaffPayout,
    StaffProfile,
    StaffService,
    User,
)
from app.schemas import (
    AppointmentIn,
    AppointmentOut,
    AppointmentPatch,
    CatalogueActivity,
    CatalogueDay,
    CatalogueEventIn,
    CatalogueInstallOut,
    CatalogueReportOut,
    CatalogueServiceStat,
    CustomerIn,
    CustomerOut,
    CustomerPackageOut,
    CustomerPatch,
    MyProfileIn,
    MyProfileOut,
    NoticeOut,
    PublicBookingIn,
    PublicBookingOut,
    PublicStaffOut,
    VisitBrief,
    BreaksPut,
    LeaveIn,
    LeaveOut,
    PackageIn,
    PackageOut,
    PayoutIn,
    SellPackageIn,
    MembershipPlanIn,
    MembershipPlanOut,
    CustomerMembershipOut,
    SellMembershipIn,
    WalletTopUpIn,
    ServiceCategoryIn,
    ServiceCategoryOut,
    ServiceCategoryPatch,
    HomeServiceFlag,
    ServiceIn,
    ServiceOut,
    ServicePatch,
    ShiftIn,
    ShiftOut,
    ShiftsPut,
    SkillsPut,
    SlotOut,
    StaffOut,
    StaffPatch,
)
from app.services.access import accessible_salon_ids, ensure_salon_access, require_role
from app.services.ids import catalogue_salt_ok, parse_catalogue_token
from app.services.customers import (
    attach_login,
    claim_account,
    duplicate_message,
    ensure_customer_access,
    find_customer,
    reuse_or_create,
    visible_to_salon,
)
from app.services.notices import announce_visit, visit_event

router = APIRouter(tags=["bookings"])
public_router = APIRouter(prefix="/public", tags=["public"])

KOLKATA = ZoneInfo("Asia/Kolkata")
DESK = {Role.platform_admin, Role.super_admin, Role.admin, Role.manager, Role.employee}
# These roles type the home charge. A customer can only request the visit.
HOME_PRICE_ROLES = {Role.super_admin, Role.admin, Role.manager, Role.staff}
HOME_MENU_ROLES = {Role.super_admin, Role.admin, Role.manager, Role.staff}
HOME_ACCEPTED = {
    AppointmentStatus.confirmed,
    AppointmentStatus.checked_in,
    AppointmentStatus.in_service,
    AppointmentStatus.completed,
    AppointmentStatus.billed,
}
# Services catalogue: salon owners + desk. Platform admin may also seed for support.
CATALOGUE = {Role.platform_admin, Role.super_admin, Role.admin, Role.manager, Role.employee}


def _money(value) -> float:
    return float(value or 0)


def _month_bounds(month: str | None = None) -> tuple[datetime, datetime]:
    if month:
        year, mon = (int(part) for part in month.split("-"))
        start_day = date(year, mon, 1)
    else:
        start_day = datetime.now(KOLKATA).date().replace(day=1)
    if start_day.month == 12:
        end_day = date(start_day.year + 1, 1, 1)
    else:
        end_day = date(start_day.year, start_day.month + 1, 1)
    return datetime.combine(start_day, time.min, tzinfo=KOLKATA), datetime.combine(end_day, time.min, tzinfo=KOLKATA)


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=KOLKATA)
    return value


def _clock(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def _clock_out(value: time) -> str:
    return value.strftime("%H:%M")


async def _salon_for_read(db: DB, user: User, salon_id: uuid.UUID) -> Salon:
    if user.role == Role.customer:
        salon = await db.get(Salon, salon_id)
        if salon is None or salon.status != SalonStatus.active:
            raise NotFound("Salon not found")
        return salon
    return await ensure_salon_access(db, user, salon_id)


async def _category_out(row: ServiceCategory) -> ServiceCategoryOut:
    return ServiceCategoryOut(
        id=row.id,
        salon_id=row.salon_id,
        name=row.name,
        icon=row.icon,
        sort_order=row.sort_order,
        is_active=row.is_active,
    )


async def _resolve_category(
    db: DB,
    salon: Salon,
    *,
    category_id: uuid.UUID | None,
    category_name: str | None,
) -> tuple[uuid.UUID | None, str]:
    """Attach a service to a master category; create the master row when only a name is given."""
    if category_id is not None:
        cat = await db.get(ServiceCategory, category_id)
        if cat is None or cat.salon_id != salon.id:
            raise NotFound("Service category not found")
        return cat.id, cat.name
    label = (category_name or "General").strip() or "General"
    existing = await db.scalar(
        select(ServiceCategory).where(
            ServiceCategory.salon_id == salon.id,
            func.lower(ServiceCategory.name) == label.lower(),
        )
    )
    if existing:
        return existing.id, existing.name
    created = ServiceCategory(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        name=label,
        sort_order=0,
        is_active=True,
    )
    db.add(created)
    await db.flush()
    return created.id, created.name


async def _service_out(row: Service, *, for_customer: bool = False) -> ServiceOut:
    return ServiceOut(
        id=row.id,
        salon_id=row.salon_id,
        category_id=row.category_id,
        name=row.name,
        category=row.category,
        duration_minutes=row.duration_minutes,
        price=_money(row.price),
        gst_rate=_money(row.gst_rate),
        gst_included=bool(row.gst_included),
        is_active=row.is_active,
        allow_home_service=bool(row.allow_home_service),
        home_charge=None if for_customer else _money(row.home_charge or 0),
    )


def _appt_out(
    appt: Appointment,
    customer: Customer,
    service: Service,
    salon: Salon,
    staff: User | None,
    viewer: User | None = None,
) -> AppointmentOut:
    priced = bool(appt.home_charge_set)
    amount = _money(appt.home_charge or 0)
    is_home = (appt.place or "salon") == "home"
    hide = False
    if viewer is not None and viewer.role == Role.customer and is_home:
        accepted = appt.status in HOME_ACCEPTED
        # A customer request stays hidden until a salon role accepts it and enters the charge.
        # A visit the salon booked is visible once that role has entered the charge.
        hide = not (priced and (accepted or appt.source != AppointmentSource.online))
    return AppointmentOut(
        id=appt.id,
        salon_id=appt.salon_id,
        salon_name=salon.name,
        customer_id=customer.id,
        customer_name=customer.full_name,
        customer_phone=customer.phone,
        service_id=service.id,
        service_name=service.name,
        duration_minutes=service.duration_minutes,
        price=_money(service.price),
        staff_user_id=appt.staff_user_id,
        staff_name=staff.full_name if staff else None,
        starts_at=appt.starts_at,
        ends_at=appt.ends_at,
        status=appt.status.value,
        source=appt.source.value,
        place=appt.place or "salon",
        address=appt.address,
        home_charge=None if hide else amount,
        home_charge_set=False if hide else priced,
        home_charge_pending=is_home and (hide or not priced),
        notes=appt.notes,
    )


async def _load_appt(db: DB, appt_id: uuid.UUID):
    staff = aliased(User)
    row = (
        await db.execute(
            select(Appointment, Customer, Service, Salon, staff)
            .join(Customer, Customer.id == Appointment.customer_id)
            .join(Service, Service.id == Appointment.service_id)
            .join(Salon, Salon.id == Appointment.salon_id)
            .outerjoin(staff, staff.id == Appointment.staff_user_id)
            .where(Appointment.id == appt_id)
        )
    ).one_or_none()
    if row is None:
        raise NotFound("Appointment not found")
    return row


async def _assert_staff(db: DB, salon: Salon, staff_id: uuid.UUID) -> User:
    person = await db.get(User, staff_id)
    member = await db.get(Membership, (staff_id, salon.id))
    if person is None or not person.is_active or person.role not in {Role.staff, Role.employee} or member is None:
        raise NotFound("Staff member not found")
    return person


def _blocked(starts: datetime, ends: datetime, place: str) -> tuple[datetime, datetime]:
    """Home visits keep the stylist for 30 minutes of travel on each side."""
    if place == "home":
        pad = timedelta(minutes=30)
        return starts - pad, ends + pad
    return starts, ends


async def _overlap(
    db: DB,
    staff_id: uuid.UUID,
    starts: datetime,
    ends: datetime,
    *,
    place: str = "salon",
    ignore: uuid.UUID | None = None,
) -> None:
    pad = timedelta(minutes=30)
    q = select(Appointment).where(
        Appointment.staff_user_id == staff_id,
        Appointment.status.notin_([AppointmentStatus.cancelled, AppointmentStatus.no_show]),
        Appointment.starts_at < ends + pad,
        Appointment.ends_at > starts - pad,
    )
    if ignore is not None:
        q = q.where(Appointment.id != ignore)
    new_start, new_end = _blocked(starts, ends, place)
    for row in (await db.scalars(q.limit(50))).all():
        old_start, old_end = _blocked(row.starts_at, row.ends_at, row.place or "salon")
        if new_start < old_end and new_end > old_start:
            raise Conflict(
                "That person is already booked, including the 30 minute travel buffer around a home visit",
                code="staff_busy",
            )


def _times_overlap(start: time, end: time, other_start: time, other_end: time) -> bool:
    return start < other_end and end > other_start


async def _assert_can_do(db: DB, staff_id: uuid.UUID, service_id: uuid.UUID) -> None:
    # Skills on Staff are informational only — desk can assign any stylist to any service.
    return


async def _assert_available(db: DB, staff_id: uuid.UUID, salon_id: uuid.UUID, starts: datetime, ends: datetime) -> None:
    local_start = starts.astimezone(KOLKATA)
    local_end = ends.astimezone(KOLKATA)
    days = {local_start.date()}
    if local_end.date() != local_start.date() and local_end.time() != time.min:
        days.add(local_end.date())
    away = await db.scalar(
        select(StaffLeave.id).where(
            StaffLeave.user_id == staff_id,
            StaffLeave.salon_id == salon_id,
            StaffLeave.day.in_(days),
        )
    )
    if away:
        raise Conflict("This stylist is on leave that day", code="staff_leave")
    breaks = (
        await db.scalars(select(StaffBreak).where(StaffBreak.user_id == staff_id, StaffBreak.salon_id == salon_id))
    ).all()
    for row in breaks:
        if local_start.weekday() == row.weekday and local_start.date() == local_end.date():
            if _times_overlap(local_start.time(), local_end.time(), row.start_time, row.end_time):
                raise Conflict("This stylist is on a break then", code="staff_break")
    shifts = (
        await db.scalars(
            select(Shift).where(
                Shift.user_id == staff_id,
                Shift.salon_id == salon_id,
                Shift.weekday == local_start.weekday(),
            )
        )
    ).all()
    if shifts and local_start.date() == local_end.date():
        if not any(row.start_time <= local_start.time() and local_end.time() <= row.end_time for row in shifts):
            raise Conflict("That time is outside this stylist's shift", code="staff_shift")


def _copy_profile(target, source) -> None:
    target.date_of_birth = source.date_of_birth
    target.allergies = source.allergies
    target.preferences = source.preferences


async def _customer_for_login(db: DB, user: User, salon: Salon) -> Customer:
    linked = await db.scalar(select(Customer).where(Customer.user_id == user.id).order_by(Customer.created_at))
    if linked:
        _copy_profile(linked, user)
        return linked
    row = await reuse_or_create(
        db,
        salon,
        name=user.full_name,
        phone=user.phone,
        email=user.email,
        date_of_birth=user.date_of_birth,
        allergies=user.allergies,
        preferences=user.preferences,
        user_id=user.id,
    )
    if row.user_id == user.id:
        if row.date_of_birth is None:
            row.date_of_birth = user.date_of_birth
        if not row.allergies:
            row.allergies = user.allergies
        if not row.preferences:
            row.preferences = user.preferences
    return row


async def _apply_complete(db: DB, appt: Appointment) -> None:
    # Package sessions are deducted at billing when pay method is Package.
    customer = await db.get(Customer, appt.customer_id)
    if customer is None:
        return
    customer.loyalty_points = (customer.loyalty_points or 0) + 1


# ---------- Service categories (master) + services (sub) ----------


@router.get("/service-categories", response_model=list[ServiceCategoryOut])
async def list_service_categories(
    user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")
) -> list[ServiceCategoryOut]:
    salon = await _salon_for_read(db, user, salon_id)
    q = (
        select(ServiceCategory)
        .where(ServiceCategory.salon_id == salon.id)
        .order_by(ServiceCategory.sort_order, ServiceCategory.name)
    )
    if user.role == Role.customer:
        q = q.where(ServiceCategory.is_active.is_(True))
    rows = (await db.scalars(q)).all()
    return [await _category_out(row) for row in rows]


@router.post("/service-categories", response_model=ServiceCategoryOut, status_code=201)
async def create_service_category(body: ServiceCategoryIn, user: CurrentUser, db: DB) -> ServiceCategoryOut:
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    existing = await db.scalar(
        select(ServiceCategory).where(
            ServiceCategory.salon_id == salon.id,
            func.lower(ServiceCategory.name) == body.name.lower(),
        )
    )
    if existing:
        raise Conflict("A category with this name already exists")
    row = ServiceCategory(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        name=body.name,
        icon=body.icon,
        sort_order=body.sort_order,
        is_active=body.is_active,
    )
    db.add(row)
    await db.flush()
    return await _category_out(row)


@router.patch("/service-categories/{category_id}", response_model=ServiceCategoryOut)
async def update_service_category(
    category_id: uuid.UUID, body: ServiceCategoryPatch, user: CurrentUser, db: DB
) -> ServiceCategoryOut:
    require_role(user, *CATALOGUE)
    row = await db.get(ServiceCategory, category_id)
    if row is None:
        raise NotFound("Service category not found")
    await ensure_salon_access(db, user, row.salon_id)
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        clash = await db.scalar(
            select(ServiceCategory).where(
                ServiceCategory.salon_id == row.salon_id,
                func.lower(ServiceCategory.name) == data["name"].lower(),
                ServiceCategory.id != row.id,
            )
        )
        if clash:
            raise Conflict("A category with this name already exists")
        row.name = data["name"]
        # Keep denormalized service.category labels in sync.
        services = (
            await db.scalars(select(Service).where(Service.category_id == row.id))
        ).all()
        for service in services:
            service.category = row.name
    for field in ("icon", "sort_order", "is_active"):
        if field in data:
            setattr(row, field, data[field])
    await db.flush()
    return await _category_out(row)


async def _remove_service(db: DB, service: Service) -> None:
    """Hard-delete unused services; hide ones tied to past appointments."""
    used = await db.scalar(
        select(func.count()).select_from(Appointment).where(Appointment.service_id == service.id)
    )
    if used:
        service.is_active = False
        service.category_id = None
        return
    await db.delete(service)


@router.delete("/service-categories/{category_id}", status_code=204)
async def delete_service_category(category_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Remove a master category and its sub-services from the catalogue."""
    require_role(user, *CATALOGUE)
    row = await db.get(ServiceCategory, category_id)
    if row is None:
        raise NotFound("Service category not found")
    await ensure_salon_access(db, user, row.salon_id)
    services = (await db.scalars(select(Service).where(Service.category_id == row.id))).all()
    for service in services:
        await _remove_service(db, service)
    await db.delete(row)
    await db.flush()


@router.delete("/services/sample", status_code=204)
async def remove_sample_catalogue(
    user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")
) -> None:
    """Remove the demo catalogue. Services outside those categories stay."""
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, salon_id)
    sample_names = {pack["name"].casefold() for pack in SAMPLE_CATALOGUE}
    categories = (
        await db.scalars(select(ServiceCategory).where(ServiceCategory.salon_id == salon.id))
    ).all()
    for category in categories:
        if category.name.casefold() not in sample_names:
            continue
        services = (await db.scalars(select(Service).where(Service.category_id == category.id))).all()
        for service in services:
            await _remove_service(db, service)
        await db.delete(category)
    await db.flush()


@router.delete("/services/{service_id}", status_code=204)
async def delete_service(service_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Remove a sub-service. Services used on appointments are hidden instead."""
    require_role(user, *CATALOGUE)
    row = await db.get(Service, service_id)
    if row is None:
        raise NotFound("Service not found")
    await ensure_salon_access(db, user, row.salon_id)
    await _remove_service(db, row)
    await db.flush()


@router.get("/services", response_model=list[ServiceOut])
async def list_services(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[ServiceOut]:
    salon = await _salon_for_read(db, user, salon_id)
    q = select(Service).where(Service.salon_id == salon.id).order_by(Service.category, Service.name)
    if user.role == Role.customer:
        q = q.where(Service.is_active.is_(True))
    rows = (await db.scalars(q)).all()
    for_customer = user.role == Role.customer
    return [await _service_out(row, for_customer=for_customer) for row in rows]


@router.post("/services", response_model=ServiceOut, status_code=201)
async def create_service(body: ServiceIn, user: CurrentUser, db: DB) -> ServiceOut:
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    category_id, category_name = await _resolve_category(
        db, salon, category_id=body.category_id, category_name=body.category
    )
    row = Service(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        category_id=category_id,
        name=body.name,
        category=category_name,
        duration_minutes=body.duration_minutes,
        price=body.price,
        gst_rate=5 if body.gst_included else body.gst_rate,
        gst_included=body.gst_included,
        is_active=body.is_active,
        allow_home_service=body.allow_home_service,
        home_charge=body.home_charge,
    )
    db.add(row)
    await db.flush()
    return await _service_out(row)


@router.patch("/services/{service_id}/home", response_model=ServiceOut)
async def set_service_home(service_id: uuid.UUID, body: HomeServiceFlag, user: CurrentUser, db: DB) -> ServiceOut:
    """Super admin, admin, manager, and staff choose which services a home visit can include."""
    require_role(user, *HOME_MENU_ROLES)
    row = await db.get(Service, service_id)
    if row is None:
        raise NotFound("Service not found")
    await ensure_salon_access(db, user, row.salon_id)
    row.allow_home_service = body.allow_home_service
    await db.flush()
    return await _service_out(row)


@router.patch("/services/{service_id}", response_model=ServiceOut)
async def update_service(service_id: uuid.UUID, body: ServicePatch, user: CurrentUser, db: DB) -> ServiceOut:
    require_role(user, *CATALOGUE)
    row = await db.get(Service, service_id)
    if row is None:
        raise NotFound("Service not found")
    salon = await ensure_salon_access(db, user, row.salon_id)
    data = body.model_dump(exclude_unset=True)
    if "category_id" in data or "category" in data:
        category_id, category_name = await _resolve_category(
            db,
            salon,
            category_id=data.get("category_id", row.category_id),
            category_name=data.get("category", row.category),
        )
        row.category_id = category_id
        row.category = category_name
        data.pop("category_id", None)
        data.pop("category", None)
    if data.get("gst_included") is True or (data.get("gst_included") is None and row.gst_included):
        data["gst_rate"] = 5
    for field in ("name", "duration_minutes", "price", "gst_rate", "gst_included", "is_active", "allow_home_service", "home_charge"):
        if field in data and data[field] is not None:
            setattr(row, field, data[field])
    await db.flush()
    return await _service_out(row)


@router.post("/services/install-sample", response_model=CatalogueInstallOut)
async def install_sample_catalogue(
    user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")
) -> CatalogueInstallOut:
    """Add the sample master categories + priced sub-services. Skips names that already exist."""
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, salon_id)
    categories_created = 0
    services_created = 0
    for pack in SAMPLE_CATALOGUE:
        cat = await db.scalar(
            select(ServiceCategory).where(
                ServiceCategory.salon_id == salon.id,
                func.lower(ServiceCategory.name) == pack["name"].lower(),
            )
        )
        if cat is None:
            cat = ServiceCategory(
                tenant_id=salon.tenant_id,
                salon_id=salon.id,
                name=pack["name"],
                icon=pack.get("icon"),
                sort_order=pack.get("sort_order", 0),
                is_active=True,
            )
            db.add(cat)
            await db.flush()
            categories_created += 1
        else:
            if not cat.icon and pack.get("icon"):
                cat.icon = pack["icon"]
            if cat.sort_order == 0 and pack.get("sort_order"):
                cat.sort_order = pack["sort_order"]

        existing_names = {
            name.lower()
            for name in (
                await db.scalars(
                    select(Service.name).where(Service.salon_id == salon.id, Service.category_id == cat.id)
                )
            ).all()
        }
        # Also skip if the same service name already exists under any category in this salon.
        salon_names = {
            name.lower()
            for name in (await db.scalars(select(Service.name).where(Service.salon_id == salon.id))).all()
        }
        for name, duration, price in pack["services"]:
            key = name.lower()
            if key in existing_names or key in salon_names:
                continue
            db.add(
                Service(
                    tenant_id=salon.tenant_id,
                    salon_id=salon.id,
                    category_id=cat.id,
                    name=name,
                    category=cat.name,
                    duration_minutes=duration,
                    price=price,
                    gst_rate=18,
                    is_active=True,
                )
            )
            services_created += 1
            salon_names.add(key)
    await db.flush()
    return CatalogueInstallOut(categories_created=categories_created, services_created=services_created)


# ---------- Customers ----------


def _days_until_birthday(dob: date | None, today: date) -> int | None:
    if dob is None:
        return None

    def on(year: int) -> date:
        try:
            return dob.replace(year=year)
        except ValueError:
            return date(year, 2, 28)

    nxt = on(today.year)
    if nxt < today:
        nxt = on(today.year + 1)
    return (nxt - today).days


async def _customer_outs(db: DB, rows: list[Customer]) -> list[CustomerOut]:
    if not rows:
        return []
    from app.models import CustomerMembership, MembershipPlan

    member_rows = (
        await db.execute(
            select(CustomerMembership.customer_id, MembershipPlan.name, MembershipPlan.discount_percent)
            .join(MembershipPlan, MembershipPlan.id == CustomerMembership.plan_id)
            .where(
                CustomerMembership.customer_id.in_([row.id for row in rows]),
                CustomerMembership.status == "active",
                CustomerMembership.expires_at > datetime.now(UTC),
            )
        )
    ).all()
    member_names = {cid: name for cid, name, _percent in member_rows}
    member_percents = {cid: _money(percent) for cid, _name, percent in member_rows}
    staff = aliased(User)
    found = (
        await db.execute(
            select(Appointment, Service.name, Service.price, staff.full_name, Salon.name)
            .join(Service, Service.id == Appointment.service_id)
            .join(Salon, Salon.id == Appointment.salon_id)
            .outerjoin(staff, staff.id == Appointment.staff_user_id)
            .where(Appointment.customer_id.in_([row.id for row in rows]))
            .order_by(Appointment.starts_at)
        )
    ).all()
    grouped: dict[uuid.UUID, list] = defaultdict(list)
    for appt, service_name, price, staff_name, salon_name in found:
        grouped[appt.customer_id].append((appt, service_name, price, staff_name, salon_name))

    today = datetime.now(KOLKATA).date()
    now = datetime.now(UTC)
    open_status = {
        AppointmentStatus.booked,
        AppointmentStatus.confirmed,
        AppointmentStatus.checked_in,
        AppointmentStatus.in_service,
    }
    outs = []
    for row in rows:
        history = grouped.get(row.id, [])
        completed = [item for item in history if item[0].status in FINISHED]
        upcoming = [item for item in history if item[0].status in open_status and item[0].starts_at >= now]
        kept = [item for item in history if item[0].status != AppointmentStatus.cancelled]
        happened = [item for item in completed if item[0].starts_at.astimezone(UTC) <= now]
        last = happened[-1][0] if happened else None
        if last is None:
            days_since = None
        else:
            days_since = max(0, (today - last.starts_at.astimezone(KOLKATA).date()).days)
        staff_names = [name for _, _, _, name, _ in completed if name]
        usual = Counter(staff_names).most_common(1)[0][0] if staff_names else None
        until = _days_until_birthday(row.date_of_birth, today)
        recent = list(reversed(kept))[:3]
        outs.append(
            CustomerOut(
                id=row.id,
                salon_id=row.salon_id,
                full_name=row.full_name,
                phone=row.phone,
                email=row.email,
                notes=row.notes,
                date_of_birth=row.date_of_birth,
                allergies=row.allergies,
                preferences=row.preferences,
                loyalty_points=row.loyalty_points,
                wallet_balance=_money(row.wallet_balance or 0),
                real_wallet=_money(row.real_wallet or 0),
                bonus_wallet=_money(row.bonus_wallet or 0),
                membership_name=member_names.get(row.id),
                membership_discount_percent=member_percents.get(row.id, 0),
                visits=len(completed),
                first_visit_at=kept[0][0].starts_at if kept else None,
                last_visit_at=last.starts_at if last else None,
                next_visit_at=upcoming[0][0].starts_at if upcoming else None,
                days_since_visit=days_since,
                days_until_birthday=until,
                birthday_soon=until is not None and until <= 14,
                usual_staff=usual,
                due_back=days_since is not None and days_since >= 21 and not upcoming,
                share_across_branches=row.share_across_branches,
                recent_visits=[
                    VisitBrief(
                        id=appt.id,
                        starts_at=appt.starts_at,
                        service_name=service_name,
                        staff_name=staff_name,
                        status=appt.status.value,
                        price=_money(price),
                        notes=appt.notes,
                        salon_name=salon_name,
                    )
                    for appt, service_name, price, staff_name, salon_name in recent
                ],
            )
        )
    return outs


@router.get("/customers", response_model=list[CustomerOut])
async def list_customers(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[CustomerOut]:
    require_role(user, *DESK, Role.staff)
    salon = await ensure_salon_access(db, user, salon_id)
    rows = (
        await db.scalars(
            select(Customer).where(visible_to_salon(salon)).order_by(Customer.full_name)
        )
    ).all()
    return await _customer_outs(db, list(rows))


@router.post("/customers", response_model=CustomerOut, status_code=201)
async def create_customer(body: CustomerIn, user: CurrentUser, db: DB) -> CustomerOut:
    require_role(user, *DESK)
    salon = await ensure_salon_access(db, user, body.salon_id)
    if not body.phone and not body.email:
        raise Conflict("Add a phone number or an email", code="contact_required")
    email = str(body.email).strip().lower() if body.email else None
    found = await find_customer(db, name=body.full_name, phone=body.phone, email=email)
    if found:
        raise Conflict(duplicate_message(found, phone=body.phone, email=email), code="customer_exists")
    row = await reuse_or_create(
        db,
        salon,
        name=body.full_name,
        phone=body.phone,
        email=email,
        notes=body.notes,
        date_of_birth=body.date_of_birth,
        allergies=body.allergies,
        preferences=body.preferences,
    )
    return (await _customer_outs(db, [row]))[0]


@router.patch("/customers/{customer_id}", response_model=CustomerOut)
async def update_customer(customer_id: uuid.UUID, body: CustomerPatch, user: CurrentUser, db: DB) -> CustomerOut:
    require_role(user, *DESK)
    row = await db.get(Customer, customer_id)
    if row is None:
        raise NotFound("Customer not found")
    await ensure_customer_access(db, user, row)
    data = body.model_dump(exclude_unset=True)
    next_phone = data["phone"] if "phone" in data else row.phone
    next_email = str(data["email"]).strip().lower() if data.get("email") else (None if "email" in data else row.email)
    next_name = data["full_name"] if "full_name" in data else row.full_name
    if "phone" in data and next_phone:
        taken = await db.scalar(select(Customer).where(Customer.phone == next_phone, Customer.id != row.id))
        if taken:
            raise Conflict(f"This phone already belongs to {taken.full_name}", code="customer_exists")
    if "email" in data and next_email:
        taken = await db.scalar(select(Customer).where(func.lower(Customer.email) == next_email, Customer.id != row.id))
        if taken:
            raise Conflict(f"This email already belongs to {taken.full_name}", code="customer_exists")
    if "full_name" in data and next_name:
        same_name = (
            await db.scalars(
                select(Customer).where(func.lower(Customer.full_name) == next_name.strip().lower(), Customer.id != row.id)
            )
        ).all()
        for other in same_name:
            if not next_phone or not other.phone or other.phone == next_phone:
                raise Conflict(f"{other.full_name} is already a customer. A second profile was not saved.", code="customer_exists")
    for field in ("full_name", "phone", "notes", "date_of_birth", "allergies", "preferences"):
        if field in data:
            setattr(row, field, data[field])
    if "email" in data and data["email"] is not None:
        row.email = next_email
    if "share_across_branches" in data and data["share_across_branches"] is not None:
        if user.role not in {Role.admin, Role.manager, Role.platform_admin}:
            raise Forbidden("Only an admin can change whether this customer is shared")
        row.share_across_branches = data["share_across_branches"]
    if row.user_id and any(field in data for field in ("date_of_birth", "allergies", "preferences")):
        account = await db.get(User, row.user_id)
        if account is not None:
            _copy_profile(account, row)
    await claim_account(db, row)
    await db.flush()
    return (await _customer_outs(db, [row]))[0]


@router.get("/customers/{customer_id}/visits", response_model=list[AppointmentOut])
async def customer_visits(customer_id: uuid.UUID, user: CurrentUser, db: DB) -> list[AppointmentOut]:
    require_role(user, *DESK)
    row = await db.get(Customer, customer_id)
    if row is None:
        raise NotFound("Customer not found")
    await ensure_customer_access(db, user, row)
    staff = aliased(User)
    found = (
        await db.execute(
            select(Appointment, Customer, Service, Salon, staff)
            .join(Customer, Customer.id == Appointment.customer_id)
            .join(Service, Service.id == Appointment.service_id)
            .join(Salon, Salon.id == Appointment.salon_id)
            .outerjoin(staff, staff.id == Appointment.staff_user_id)
            .where(Appointment.customer_id == row.id)
            .order_by(Appointment.starts_at)
            .limit(200)
        )
    ).all()
    return [_appt_out(*item, viewer=user) for item in found]


@router.get("/me/profile", response_model=MyProfileOut)
async def my_profile(user: CurrentUser, db: DB) -> MyProfileOut:
    require_role(user, Role.customer)
    await attach_login(db, user)
    staff = aliased(User)
    found = (
        await db.execute(
            select(Appointment, Customer, Service, Salon, staff)
            .join(Customer, Customer.id == Appointment.customer_id)
            .join(Service, Service.id == Appointment.service_id)
            .join(Salon, Salon.id == Appointment.salon_id)
            .outerjoin(staff, staff.id == Appointment.staff_user_id)
            .where(Customer.user_id == user.id)
            .order_by(Appointment.starts_at)
            .limit(200)
        )
    ).all()
    return MyProfileOut(
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        date_of_birth=user.date_of_birth,
        allergies=user.allergies,
        preferences=user.preferences,
        visits=[_appt_out(*item, viewer=user) for item in found],
    )


@router.patch("/me/profile", response_model=MyProfileOut)
async def update_my_profile(body: MyProfileIn, user: CurrentUser, db: DB) -> MyProfileOut:
    require_role(user, Role.customer)
    data = body.model_dump(exclude_unset=True)
    for field in ("date_of_birth", "allergies", "preferences"):
        if field in data:
            setattr(user, field, data[field])
    linked = (await db.scalars(select(Customer).where(Customer.user_id == user.id))).all()
    for row in linked:
        _copy_profile(row, user)
    await db.flush()
    return await my_profile(user, db)


# ---------- Staff ----------


@router.get("/staff", response_model=list[StaffOut])
async def list_staff(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[StaffOut]:
    salon = await _salon_for_read(db, user, salon_id)
    q = (
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(
            Membership.salon_id == salon.id,
            User.is_active.is_(True),
            User.role.in_([Role.staff, Role.employee]),
        )
        .order_by(User.full_name)
    )
    if user.role == Role.staff:
        q = q.where(User.id == user.id)
    people = (await db.scalars(q)).all()
    show_pay = user.role in CATALOGUE or user.role == Role.staff
    ids = [person.id for person in people]
    skills = (
        await db.execute(
            select(StaffService.user_id, StaffService.service_id)
            .join(Service, Service.id == StaffService.service_id)
            .where(StaffService.user_id.in_(ids or [uuid.uuid4()]), Service.salon_id == salon.id)
        )
    ).all() if ids else []
    skill_map: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for user_id, service_id in skills:
        skill_map[user_id].append(service_id)
    breaks = (
        await db.scalars(select(StaffBreak).where(StaffBreak.salon_id == salon.id, StaffBreak.user_id.in_(ids or [uuid.uuid4()])))
    ).all() if ids else []
    break_map: dict[uuid.UUID, list[StaffBreak]] = defaultdict(list)
    for row in breaks:
        break_map[row.user_id].append(row)
    today = datetime.now(KOLKATA).date()
    leaves = (
        await db.scalars(
            select(StaffLeave).where(
                StaffLeave.salon_id == salon.id,
                StaffLeave.user_id.in_(ids or [uuid.uuid4()]),
                StaffLeave.day >= today - timedelta(days=1),
            )
        )
    ).all() if ids else []
    leave_map: dict[uuid.UUID, list[StaffLeave]] = defaultdict(list)
    for row in leaves:
        leave_map[row.user_id].append(row)
    month_start, month_end = _month_bounds()
    out = []
    for person in people:
        profile = await db.scalar(select(StaffProfile).where(StaffProfile.user_id == person.id))
        percent = _money(profile.commission_percent) if profile else 10.0
        product_percent = _money(profile.product_commission_percent) if profile else 0.0
        shifts = (
            await db.scalars(select(Shift).where(Shift.user_id == person.id, Shift.salon_id == salon.id).order_by(Shift.weekday, Shift.start_time))
        ).all()
        month_pay = None
        payout_status = None
        payroll = None
        if show_pay and user.role != Role.customer:
            from app.services.money import month_payroll

            payroll = await month_payroll(db, person.id, salon.id, month_start, month_end)
            month_pay = payroll["total"]
            payout = await db.scalar(
                select(StaffPayout).where(
                    StaffPayout.user_id == person.id,
                    StaffPayout.salon_id == salon.id,
                    StaffPayout.month == month_start.date(),
                )
            )
            payout_status = payout.status if payout else "unpaid"
        out.append(
            StaffOut(
                user_id=person.id,
                full_name=person.full_name,
                job_title=person.job_title,
                salon_id=salon.id,
                commission_percent=percent if show_pay and user.role != Role.customer else None,
                product_commission_percent=product_percent if show_pay and user.role != Role.customer else None,
                service_ids=skill_map.get(person.id, []),
                shifts=[ShiftOut(weekday=s.weekday, start_time=_clock_out(s.start_time), end_time=_clock_out(s.end_time)) for s in shifts]
                if user.role != Role.customer
                else [],
                breaks=[
                    ShiftOut(weekday=row.weekday, start_time=_clock_out(row.start_time), end_time=_clock_out(row.end_time))
                    for row in sorted(break_map.get(person.id, []), key=lambda item: (item.weekday, item.start_time))
                ]
                if user.role != Role.customer
                else [],
                leave=[LeaveOut(id=row.id, day=row.day, note=row.note) for row in sorted(leave_map.get(person.id, []), key=lambda item: item.day)]
                if user.role != Role.customer
                else [],
                month_pay=month_pay,
                payout_status=payout_status,
                commission_kind=(profile.commission_kind if profile else "percent") if show_pay and user.role != Role.customer else None,
                slab_upto=_money(profile.slab_upto) if profile and show_pay else None,
                slab_percent=_money(profile.slab_percent) if profile and show_pay else None,
                slab_after_percent=_money(profile.slab_after_percent) if profile and show_pay else None,
                fixed_amount=_money(profile.fixed_amount) if profile and show_pay else None,
                base_salary=_money(profile.base_salary) if profile and show_pay else None,
                incentive=_money(profile.incentive) if profile and show_pay else None,
                advance=_money(profile.advance) if profile and show_pay else None,
                service_pay=payroll["service_pay"] if payroll else None,
                product_pay=payroll["product_pay"] if payroll else None,
                salary_pay=payroll["salary"] if payroll else None,
                available_for_home=bool(profile.available_for_home) if profile else False,
            )
        )
    return out


@router.patch("/staff/{user_id}", response_model=StaffOut)
async def update_staff(user_id: uuid.UUID, body: StaffPatch, user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> StaffOut:
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, salon_id)
    await _assert_staff(db, salon, user_id)
    data = body.model_dump(exclude_unset=True)
    if not data:
        raise Conflict("Enter a service or product percent", code="percent_required")
    profile = await db.scalar(select(StaffProfile).where(StaffProfile.user_id == user_id))
    if profile is None:
        profile = StaffProfile(user_id=user_id)
        db.add(profile)
    for field, value in data.items():
        if value is not None:
            setattr(profile, field, value)
    await db.flush()
    rows = await list_staff(user, db, salon.id)
    match = next((row for row in rows if row.user_id == user_id), None)
    if match is None:
        raise NotFound("Staff member not found")
    return match


@router.put("/staff/{user_id}/shifts", response_model=list[ShiftOut])
async def replace_shifts(user_id: uuid.UUID, body: ShiftsPut, user: CurrentUser, db: DB) -> list[ShiftOut]:
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    await _assert_staff(db, salon, user_id)
    existing = (await db.scalars(select(Shift).where(Shift.user_id == user_id, Shift.salon_id == salon.id))).all()
    for row in existing:
        await db.delete(row)
    saved = []
    for item in body.shifts:
        start, end = _clock(item.start_time), _clock(item.end_time)
        if end <= start:
            raise Conflict("Shift end must be after the start", code="bad_shift")
        row = Shift(user_id=user_id, salon_id=salon.id, weekday=item.weekday, start_time=start, end_time=end)
        db.add(row)
        saved.append(ShiftOut(weekday=item.weekday, start_time=item.start_time, end_time=item.end_time))
    await db.flush()
    return saved


@router.put("/staff/{user_id}/skills", response_model=StaffOut)
async def replace_skills(user_id: uuid.UUID, body: SkillsPut, user: CurrentUser, db: DB) -> StaffOut:
    """Empty means this person can do every service at the salon."""
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    await _assert_staff(db, salon, user_id)
    chosen = list(dict.fromkeys(body.service_ids))
    if chosen:
        found = (
            await db.scalars(select(Service.id).where(Service.salon_id == salon.id, Service.id.in_(chosen)))
        ).all()
        if set(found) != set(chosen):
            raise NotFound("Service not found")
    existing = (
        await db.scalars(
            select(StaffService)
            .join(Service, Service.id == StaffService.service_id)
            .where(StaffService.user_id == user_id, Service.salon_id == salon.id)
        )
    ).all()
    for row in existing:
        await db.delete(row)
    for service_id in chosen:
        db.add(StaffService(user_id=user_id, service_id=service_id))
    await db.flush()
    rows = await list_staff(user, db, salon.id)
    return next(row for row in rows if row.user_id == user_id)


@router.put("/staff/{user_id}/breaks", response_model=list[ShiftOut])
async def replace_breaks(user_id: uuid.UUID, body: BreaksPut, user: CurrentUser, db: DB) -> list[ShiftOut]:
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    await _assert_staff(db, salon, user_id)
    existing = (await db.scalars(select(StaffBreak).where(StaffBreak.user_id == user_id, StaffBreak.salon_id == salon.id))).all()
    for row in existing:
        await db.delete(row)
    saved = []
    for item in body.breaks:
        start, end = _clock(item.start_time), _clock(item.end_time)
        if end <= start:
            raise Conflict("Break end must be after the start", code="bad_break")
        db.add(StaffBreak(user_id=user_id, salon_id=salon.id, weekday=item.weekday, start_time=start, end_time=end))
        saved.append(ShiftOut(weekday=item.weekday, start_time=item.start_time, end_time=item.end_time))
    await db.flush()
    return saved


@router.post("/staff/{user_id}/leave", response_model=LeaveOut, status_code=201)
async def add_leave(user_id: uuid.UUID, body: LeaveIn, user: CurrentUser, db: DB) -> LeaveOut:
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    await _assert_staff(db, salon, user_id)
    existing = await db.scalar(
        select(StaffLeave).where(StaffLeave.user_id == user_id, StaffLeave.salon_id == salon.id, StaffLeave.day == body.day)
    )
    if existing:
        raise Conflict("This day is already leave", code="leave_exists")
    row = StaffLeave(user_id=user_id, salon_id=salon.id, day=body.day, note=body.note)
    db.add(row)
    await db.flush()
    return LeaveOut(id=row.id, day=row.day, note=row.note)


@router.delete("/staff/{user_id}/leave/{leave_id}", status_code=204)
async def delete_leave(user_id: uuid.UUID, leave_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    require_role(user, *CATALOGUE)
    row = await db.get(StaffLeave, leave_id)
    if row is None or row.user_id != user_id:
        raise NotFound("Leave not found")
    await ensure_salon_access(db, user, row.salon_id)
    await db.delete(row)
    await db.flush()


@router.post("/staff/{user_id}/payout", response_model=StaffOut)
async def pay_staff_month(user_id: uuid.UUID, body: PayoutIn, user: CurrentUser, db: DB) -> StaffOut:
    """Mark this month's service and product pay as paid out. The amount is what paid bills earned so far."""
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    await _assert_staff(db, salon, user_id)
    start, end = _month_bounds(body.month)
    existing = await db.scalar(
        select(StaffPayout).where(
            StaffPayout.user_id == user_id,
            StaffPayout.salon_id == salon.id,
            StaffPayout.month == start.date(),
        )
    )
    if existing and existing.status == "paid":
        raise Conflict("This month was already paid out", code="already_paid")
    from app.services.money import month_payroll

    payroll = await month_payroll(db, user_id, salon.id, start, end)
    service_pay, product_pay, total = payroll["service_pay"], payroll["product_pay"], payroll["total"]
    if existing is None:
        db.add(
            StaffPayout(
                user_id=user_id,
                salon_id=salon.id,
                month=start.date(),
                service_pay=service_pay,
                product_pay=product_pay,
                total=total,
                status="paid",
                paid_at=datetime.now(UTC),
            )
        )
    else:
        existing.service_pay = service_pay
        existing.product_pay = product_pay
        existing.total = total
        existing.status = "paid"
        existing.paid_at = datetime.now(UTC)
    await db.flush()
    rows = await list_staff(user, db, salon.id)
    return next(row for row in rows if row.user_id == user_id)


@router.get("/staff/{user_id}/payslip")
async def staff_payslip(
    user_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    salon_id: uuid.UUID = Query(alias="salonId"),
    month: str = Query(pattern=r"^\d{4}-\d{2}$"),
) -> Response:
    if user.role not in CATALOGUE and user.id != user_id:
        raise Forbidden("You do not have permission to do this")
    salon = await ensure_salon_access(db, user, salon_id)
    person = await _assert_staff(db, salon, user_id)
    from app.services.money import month_payroll, payslip_pdf

    start, end = _month_bounds(month)
    pay = await month_payroll(db, user_id, salon.id, start, end)
    lines = [
        f"Keeng payslip  {salon.name}",
        f"{person.full_name}  {month}",
        "",
        f"Days worked          {pay['attended']} of {pay['scheduled'] or 'salary only'}",
        f"Base salary          Rs {pay['salary']:.2f}",
        f"Service commission   Rs {pay['service_pay']:.2f}",
        f"Product commission   Rs {pay['product_pay']:.2f}",
        f"Incentive            Rs {pay['incentive']:.2f}",
        f"Advance              Rs {pay['advance']:.2f}",
        "",
        f"Pay this month       Rs {pay['total']:.2f}",
        "",
        "Commission uses paid bills only. GST is not included.",
        "Salary uses shifts minus leave. No shift means the full base salary.",
    ]
    return Response(
        content=payslip_pdf(lines),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="payslip-{month}.pdf"'},
    )


# ---------- Appointments ----------


@router.get("/appointments", response_model=list[AppointmentOut])
async def list_appointments(
    user: CurrentUser,
    db: DB,
    salon_id: uuid.UUID | None = Query(None, alias="salonId"),
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[AppointmentOut]:
    now = datetime.now(KOLKATA)
    window_start = _aware(start) if start else now - timedelta(days=1)
    window_end = _aware(end) if end else now + timedelta(days=30)
    staff = aliased(User)
    q = (
        select(Appointment, Customer, Service, Salon, staff)
        .join(Customer, Customer.id == Appointment.customer_id)
        .join(Service, Service.id == Appointment.service_id)
        .join(Salon, Salon.id == Appointment.salon_id)
        .outerjoin(staff, staff.id == Appointment.staff_user_id)
        .where(Appointment.starts_at < window_end, Appointment.ends_at > window_start)
        .order_by(Appointment.starts_at)
    )
    if user.role == Role.customer:
        await attach_login(db, user)
        q = q.where(Customer.user_id == user.id)
        if salon_id:
            q = q.where(Appointment.salon_id == salon_id)
    elif user.role == Role.staff:
        salon = await ensure_salon_access(db, user, salon_id) if salon_id else None
        q = q.where(Appointment.staff_user_id == user.id)
        if salon:
            q = q.where(Appointment.salon_id == salon.id)
    else:
        require_role(user, *DESK)
        if salon_id:
            salon = await ensure_salon_access(db, user, salon_id)
            q = q.where(Appointment.salon_id == salon.id)
        else:
            ids = await accessible_salon_ids(db, user, include_inactive=False)
            if not ids:
                return []
            q = q.where(Appointment.salon_id.in_(ids))
    rows = (await db.execute(q.limit(300))).all()
    return [_appt_out(*row, viewer=user) for row in rows]


@router.get("/appointments/slots", response_model=list[SlotOut])
async def appointment_slots(
    user: CurrentUser,
    db: DB,
    salon_id: uuid.UUID = Query(alias="salonId"),
    service_id: uuid.UUID = Query(alias="serviceId"),
    day: date = Query(),
    staff_user_id: uuid.UUID | None = Query(None, alias="staffUserId"),
    duration_minutes: int | None = Query(None, alias="durationMinutes", ge=5, le=600),
    also_service_id: list[uuid.UUID] = Query(default=[], alias="alsoServiceId"),
    place: str = Query("salon"),
) -> list[SlotOut]:
    """Open 15-minute starts: shift, minus breaks, leave, and bookings."""
    salon = await _salon_for_read(db, user, salon_id)
    return await _open_slots(db, salon, service_id, day, staff_user_id, duration_minutes, also_service_id, place)


async def _open_slots(
    db: DB,
    salon: Salon,
    service_id: uuid.UUID,
    day: date,
    staff_user_id: uuid.UUID | None,
    duration_minutes: int | None,
    also_service_id: list[uuid.UUID],
    place: str,
) -> list[SlotOut]:
    service = await db.get(Service, service_id)
    if service is None or service.salon_id != salon.id or not service.is_active:
        raise NotFound("Service not found")
    needed = [service.id, *[sid for sid in also_service_id if sid != service.id]]
    for sid in needed[1:]:
        extra = await db.get(Service, sid)
        if extra is None or extra.salon_id != salon.id or not extra.is_active:
            raise NotFound("Service not found")
    if staff_user_id:
        people = [await _assert_staff(db, salon, staff_user_id)]
    else:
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
    if place == "home":
        home_ids = set(
            await db.scalars(select(StaffProfile.user_id).where(StaffProfile.available_for_home.is_(True)))
        )
        people = [person for person in people if person.id in home_ids]
    duration = timedelta(minutes=duration_minutes or service.duration_minutes)
    now = datetime.now(KOLKATA)
    # Each row is (start, stylist, bookable). Past and taken times stay in the list so the
    # booking grid can show them as closed instead of hiding the hour.
    raw: list[tuple[datetime, User, bool]] = []
    for person in people:
        shifts = (
            await db.scalars(
                select(Shift).where(Shift.user_id == person.id, Shift.salon_id == salon.id, Shift.weekday == day.weekday())
            )
        ).all()
        windows = [(row.start_time, row.end_time) for row in shifts] or [(time(10, 0), time(19, 0))]
        for open_at, close_at in windows:
            cursor = datetime.combine(day, open_at, tzinfo=KOLKATA)
            closing = datetime.combine(day, close_at, tzinfo=KOLKATA)
            while cursor + duration <= closing:
                bookable = False
                if cursor > now:
                    try:
                        await _assert_available(db, person.id, salon.id, cursor, cursor + duration)
                        await _overlap(db, person.id, cursor, cursor + duration, place=place)
                        bookable = True
                    except Conflict:
                        bookable = False
                raw.append((cursor, person, bookable))
                cursor += timedelta(minutes=15)
    grouped: dict[datetime, list[tuple[datetime, User, bool]]] = defaultdict(list)
    for row in raw:
        grouped[row[0]].append(row)
    found: list[SlotOut] = []
    for cursor in sorted(grouped):
        rows = grouped[cursor]
        free = [row for row in rows if row[2]]
        label = cursor.strftime("%I:%M %p").lstrip("0")
        if free:
            # Home visits list every stylist who is free then. Salon visits keep one open slot per time.
            shown = free if place == "home" or staff_user_id else free[:1]
            for _start, person, _open in shown:
                found.append(
                    SlotOut(
                        starts_at=cursor,
                        label=label,
                        staff_user_id=person.id,
                        staff_name=person.full_name,
                        bookable=True,
                    )
                )
            continue
        person = rows[0][1]
        passed = cursor <= now
        found.append(
            SlotOut(
                starts_at=cursor,
                label=label,
                staff_user_id=person.id,
                staff_name=person.full_name if staff_user_id else "",
                bookable=False,
                closed_reason="passed" if passed else "booked",
            )
        )
    return found


@router.post("/appointments", response_model=AppointmentOut, status_code=201)
async def create_appointment(body: AppointmentIn, user: CurrentUser, db: DB) -> AppointmentOut:
    salon = await _salon_for_read(db, user, body.salon_id)
    if salon.status != SalonStatus.active:
        raise Conflict("This salon is not taking bookings", code="salon_inactive")
    service = await db.get(Service, body.service_id)
    if service is None or service.salon_id != salon.id or not service.is_active:
        raise NotFound("Service not found")
    starts = _aware(body.starts_at)
    ends = starts + timedelta(minutes=service.duration_minutes)
    if starts <= datetime.now(UTC):
        raise Conflict("That time has already passed", code="time_passed")
    staff_id = body.staff_user_id
    if staff_id is None:
        raise Conflict("Choose who will do this service", code="staff_required")
    await _assert_staff(db, salon, staff_id)
    await _assert_can_do(db, staff_id, service.id)
    place = body.place or "salon"
    from app.models import Tenant
    from app.services.entitlements import tenant_allows

    tenant = await db.get(Tenant, salon.tenant_id)
    if place == "home":
        if not await tenant_allows(db, tenant, "homeService"):
            raise Conflict("Home service is turned off", code="home_off")
        profile = await db.scalar(select(StaffProfile).where(StaffProfile.user_id == staff_id))
        if profile is None or not profile.available_for_home:
            raise Conflict("This stylist is not available for home visits", code="staff_not_home")
        if not (body.address or "").strip():
            raise Conflict("Enter the home address", code="address_required")
    if place == "home" and user.role in HOME_PRICE_ROLES:
        if body.home_charge is None:
            raise Conflict("Enter the home charge", code="home_charge_required")
        home_charge = float(body.home_charge)
        home_charge_set = True
    else:
        # Customer and other roles can request a home visit. They do not set the price.
        home_charge = 0
        home_charge_set = False
    await _assert_available(db, staff_id, salon.id, starts, ends)
    await _overlap(db, staff_id, starts, ends, place=place)

    if user.role == Role.customer:
        customer = await _customer_for_login(db, user, salon)
        source = AppointmentSource.online
    else:
        require_role(user, *DESK, Role.staff)
        source = AppointmentSource(body.source)
        if body.customer_id:
            customer = await db.get(Customer, body.customer_id)
            if customer is None:
                raise NotFound("Customer not found")
        elif body.customer_name:
            customer = await reuse_or_create(
                db, salon, name=body.customer_name, phone=body.customer_phone, email=str(body.customer_email) if body.customer_email else None
            )
        else:
            raise Conflict("Choose a customer or enter a name", code="customer_required")
        await claim_account(db, customer)

    appt = Appointment(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        customer_id=customer.id,
        service_id=service.id,
        staff_user_id=staff_id,
        starts_at=starts,
        ends_at=ends,
        status=AppointmentStatus.booked,
        source=source,
        notes=body.notes,
        place=place,
        address=(body.address or "").strip() or None,
        home_charge=home_charge if place == "home" else 0,
        home_charge_set=home_charge_set if place == "home" else False,
    )
    db.add(appt)
    await db.flush()
    loaded = await _load_appt(db, appt.id)
    await announce_visit(
        db,
        salon=loaded[3],
        customer=loaded[1],
        service=loaded[2],
        staff=loaded[4],
        event="booked",
        when=loaded[0].starts_at,
    )
    from app.services.whatsapp import notify_booked

    await notify_booked(db, appointment=loaded[0], customer=loaded[1], service=loaded[2], salon=loaded[3])
    return _appt_out(*loaded, viewer=user)


def _place_home_charge(appt: Appointment, body: AppointmentPatch, user: User) -> None:
    if body.home_charge is None:
        return
    if (appt.place or "salon") != "home":
        raise Conflict("Home charge applies to a home visit", code="not_home")
    if user.role not in HOME_PRICE_ROLES:
        raise Forbidden("Only the salon can set the home charge")
    appt.home_charge = body.home_charge
    appt.home_charge_set = True


def _require_home_charge(appt: Appointment) -> None:
    if (appt.place or "salon") == "home" and appt.status in HOME_ACCEPTED and not appt.home_charge_set:
        raise Conflict("Enter the home charge before accepting this home visit", code="home_charge_required")


@router.patch("/appointments/{appointment_id}", response_model=AppointmentOut)
async def update_appointment(appointment_id: uuid.UUID, body: AppointmentPatch, user: CurrentUser, db: DB) -> AppointmentOut:
    locked = await db.scalar(select(Appointment).where(Appointment.id == appointment_id).with_for_update())
    if locked is None:
        raise NotFound("Appointment not found")
    appt, customer, service, salon, _staff = await _load_appt(db, appointment_id)
    previous = appt.status
    previous_start = appt.starts_at
    previous_staff = appt.staff_user_id

    if user.role == Role.customer:
        await attach_login(db, user)
        if customer.user_id != user.id:
            raise NotFound("Appointment not found")
        if body.home_charge is not None or body.status != "cancelled" or body.starts_at or body.staff_user_id or body.notes:
            raise Forbidden("You can cancel your own booking")
        if appt.status not in {AppointmentStatus.booked, AppointmentStatus.confirmed}:
            raise Conflict("This booking can no longer be cancelled", code="cannot_cancel")
        appt.status = AppointmentStatus.cancelled
    elif user.role == Role.staff:
        if appt.staff_user_id != user.id:
            raise NotFound("Appointment not found")
        if body.starts_at or body.staff_user_id is not None or body.notes is not None:
            raise Forbidden("You can update the status of your own bookings")
        _place_home_charge(appt, body, user)
        if body.status is None:
            if body.home_charge is None:
                raise Forbidden("You can update the status of your own bookings")
        else:
            appt.status = AppointmentStatus(body.status)
        _require_home_charge(appt)
    else:
        require_role(user, *DESK)
        await ensure_salon_access(db, user, appt.salon_id)
        if body.notes is not None:
            appt.notes = body.notes
        if body.staff_user_id is not None:
            await _assert_staff(db, salon, body.staff_user_id)
            appt.staff_user_id = body.staff_user_id
        if body.starts_at is not None:
            moved = _aware(body.starts_at)
            if moved <= datetime.now(UTC):
                raise Conflict("That time has already passed", code="time_passed")
            appt.starts_at = moved
            appt.ends_at = appt.starts_at + timedelta(minutes=service.duration_minutes)
        if body.status is not None and appt.status != AppointmentStatus(body.status):
            appt.status = AppointmentStatus(body.status)
        _place_home_charge(appt, body, user)
        _require_home_charge(appt)
        # Confirm, check-in, and the other status buttons keep the time that was already booked.
        if (body.starts_at is not None or body.staff_user_id is not None) and appt.staff_user_id and appt.status not in {
            AppointmentStatus.cancelled,
            AppointmentStatus.no_show,
        }:
            await _assert_can_do(db, appt.staff_user_id, appt.service_id)
            await _assert_available(db, appt.staff_user_id, appt.salon_id, appt.starts_at, appt.ends_at)
            await _overlap(db, appt.staff_user_id, appt.starts_at, appt.ends_at, ignore=appt.id)

    if previous not in FINISHED and appt.status in {AppointmentStatus.completed, AppointmentStatus.billed}:
        started = previous in {AppointmentStatus.checked_in, AppointmentStatus.in_service}
        # Online customers can't complete early; desk can mark a visit complete anytime.
        if (
            user.role == Role.customer
            and not started
            and appt.starts_at.astimezone(UTC) > datetime.now(UTC)
        ):
            raise Conflict("This visit has not started yet", code="too_early")
        await _apply_complete(db, appt)
        from app.api.routes.commerce import raise_visit_bill

        await raise_visit_bill(db, appt)
        appt.status = AppointmentStatus.billed
    await db.flush()
    loaded = await _load_appt(db, appt.id)
    event = visit_event(previous.value, previous_start, previous_staff, loaded[0])
    if event:
        await announce_visit(
            db,
            salon=loaded[3],
            customer=loaded[1],
            service=loaded[2],
            staff=loaded[4],
            event=event,
            when=loaded[0].starts_at,
            previous_staff_id=previous_staff,
        )
    if previous_start != loaded[0].starts_at and loaded[0].status not in {AppointmentStatus.cancelled, AppointmentStatus.no_show}:
        from app.services.whatsapp import notify_moved

        await notify_moved(db, appointment=loaded[0], customer=loaded[1], service=loaded[2], salon=loaded[3])
    return _appt_out(*loaded, viewer=user)


@router.delete("/appointments/{appointment_id}", status_code=204)
async def delete_appointment(appointment_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Hard-remove a booking from the desk list (linked invoices keep history)."""
    require_role(user, *DESK)
    appt = await db.get(Appointment, appointment_id)
    if appt is None:
        raise NotFound("Appointment not found")
    await ensure_salon_access(db, user, appt.salon_id)
    # Clear soft FKs first so older DBs without ON DELETE SET NULL still allow remove.
    for table in ("invoices", "whatsapp_messages", "whatsapp_threads"):
        await db.execute(
            text(f"UPDATE {table} SET appointment_id = NULL WHERE appointment_id = :id"),
            {"id": appointment_id},
        )
    await db.delete(appt)
    await db.flush()


def _ago(moment: datetime) -> str:
    seconds = int((datetime.now(UTC) - moment.astimezone(UTC)).total_seconds())
    if seconds < 60:
        return "Just now"
    if seconds < 3600:
        minutes = max(1, seconds // 60)
        return f"{minutes} min ago"
    if seconds < 86400:
        hours = max(1, seconds // 3600)
        return f"{hours} hr ago"
    days = seconds // 86400
    return "Yesterday" if days == 1 else f"{days} days ago"


@router.get("/notifications", response_model=list[NoticeOut])
async def notifications(user: CurrentUser, db: DB) -> list[NoticeOut]:
    """Bell items for this login. Every role, including a customer, sees their own changes."""
    if user.role == Role.customer:
        await attach_login(db, user)
    today = datetime.now(KOLKATA).date()
    rows = (
        await db.scalars(select(Notice).where(Notice.user_id == user.id).order_by(Notice.created_at.desc()).limit(40))
    ).all()
    today_items: list[NoticeOut] = []
    earlier: list[NoticeOut] = []
    for row in rows:
        item = NoticeOut(
            id=str(row.id),
            type=row.kind if row.kind in {"booking", "cancel", "change"} else "change",
            title=row.title,
            body=row.body,
            time=_ago(row.created_at),
            group="Today" if row.created_at.astimezone(KOLKATA).date() == today else "Earlier",
        )
        if item.group == "Today":
            today_items.append(item)
        else:
            earlier.append(item)
    return today_items + earlier


# ---------- Wallet (Membership Wallet) ----------


@router.post("/customers/{customer_id}/wallet", response_model=CustomerOut)
async def top_up_wallet(customer_id: uuid.UUID, body: WalletTopUpIn, user: CurrentUser, db: DB) -> CustomerOut:
    """Credit prepaid rupees used later as Membership Wallet at checkout.

    Optional ``bonus_percent`` adds extra wallet credit on top of the amount paid
    (e.g. pay ₹5,000 with 10% bonus → wallet gets ₹5,500).
    """
    require_role(user, *DESK)
    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise NotFound("Customer not found")
    await ensure_salon_access(db, user, customer.salon_id)
    from app.models import Tenant
    from app.services.entitlements import tenant_allows

    tenant = await db.get(Tenant, customer.tenant_id)
    if not await tenant_allows(db, tenant, "wallet"):
        raise Conflict("Wallet is turned off", code="wallet_off")
    paid = round(float(body.amount), 2)
    bonus_pct = round(float(body.bonus_percent or 0), 2)
    bonus = round(paid * bonus_pct / 100, 2)
    # Cash paid is a liability (real wallet). The extra is bonus, not income.
    customer.real_wallet = round(float(customer.real_wallet or 0) + paid, 2)
    customer.bonus_wallet = round(float(customer.bonus_wallet or 0) + bonus, 2)
    customer.wallet_balance = round(float(customer.real_wallet) + float(customer.bonus_wallet), 2)
    await db.flush()
    return (await _customer_outs(db, [customer]))[0]


# ---------- Packages ----------


@router.get("/packages", response_model=list[PackageOut])
async def list_packages(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[PackageOut]:
    require_role(user, *DESK)
    salon = await ensure_salon_access(db, user, salon_id)
    rows = (await db.scalars(select(Package).where(Package.salon_id == salon.id).order_by(Package.name))).all()
    return [
        PackageOut(
            id=row.id,
            salon_id=row.salon_id,
            name=row.name,
            sessions=row.sessions,
            price=_money(row.price),
            validity_days=row.validity_days,
            service_id=row.service_id,
            is_active=row.is_active,
        )
        for row in rows
    ]


@router.post("/packages", response_model=PackageOut, status_code=201)
async def create_package(body: PackageIn, user: CurrentUser, db: DB) -> PackageOut:
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    row = Package(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        name=body.name,
        sessions=body.sessions,
        price=body.price,
        validity_days=body.validity_days,
        service_id=body.service_id,
    )
    db.add(row)
    await db.flush()
    return PackageOut(
        id=row.id,
        salon_id=row.salon_id,
        name=row.name,
        sessions=row.sessions,
        price=_money(row.price),
        validity_days=row.validity_days,
        service_id=row.service_id,
        is_active=row.is_active,
    )


@router.get("/customer-packages", response_model=list[CustomerPackageOut])
async def list_customer_packages(
    user: CurrentUser, db: DB, salon_id: uuid.UUID | None = Query(None, alias="salonId")
) -> list[CustomerPackageOut]:
    q = (
        select(CustomerPackage, Customer, Package)
        .join(Customer, Customer.id == CustomerPackage.customer_id)
        .join(Package, Package.id == CustomerPackage.package_id)
        .order_by(CustomerPackage.created_at.desc())
    )
    if user.role == Role.customer:
        await attach_login(db, user)
        q = q.where(Customer.user_id == user.id)
    else:
        require_role(user, *DESK)
        if salon_id is None:
            raise Conflict("Choose a salon", code="salon_required")
        salon = await ensure_salon_access(db, user, salon_id)
        q = q.where(Customer.salon_id == salon.id)
    rows = (await db.execute(q.limit(200))).all()
    return [
        CustomerPackageOut(
            id=held.id,
            customer_id=customer.id,
            customer_name=customer.full_name,
            package_id=package.id,
            package_name=package.name,
            sessions_total=held.sessions_total,
            sessions_used=held.sessions_used,
            expires_at=held.expires_at,
            status=held.status.value,
        )
        for held, customer, package in rows
    ]


@router.post("/customer-packages", response_model=CustomerPackageOut, status_code=201)
async def sell_package(body: SellPackageIn, user: CurrentUser, db: DB) -> CustomerPackageOut:
    require_role(user, *DESK)
    customer = await db.get(Customer, body.customer_id)
    package = await db.get(Package, body.package_id)
    if customer is None or package is None or package.salon_id != customer.salon_id or not package.is_active:
        raise NotFound("Package not found")
    await ensure_salon_access(db, user, customer.salon_id)
    from app.models import Invoice, InvoiceLine, InvoiceStatus, Tenant
    from app.services.entitlements import tenant_allows
    from app.services.whatsapp import ensure_messaging

    tenant = await db.get(Tenant, customer.tenant_id)
    if not await tenant_allows(db, tenant, "packages"):
        raise Conflict("Packages are turned off", code="packages_off")
    price = round(float(package.price or 0), 2)
    per_service = round(price / package.sessions, 2) if package.sessions else 0
    held = CustomerPackage(
        customer_id=customer.id,
        package_id=package.id,
        sessions_total=package.sessions,
        sessions_used=0,
        price_paid=price,
        per_service_value=per_service,
        expires_at=datetime.now(UTC) + timedelta(days=package.validity_days or 180),
        status=PackageStatus.active,
    )
    db.add(held)
    # The cash paid is income. Credits are services, not wallet money.
    from app.api.routes.commerce import _next_number

    invoice = Invoice(
        tenant_id=customer.tenant_id,
        salon_id=customer.salon_id,
        customer_id=customer.id,
        number=await _next_number(db, customer.salon_id),
        status=InvoiceStatus.paid,
        pay_method="cash",
        subtotal=price,
        discount=0,
        gst=0,
        total=price,
        paid_at=datetime.now(UTC),
        settlement={
            "gross": price,
            "package": 0,
            "membershipDiscount": 0,
            "bonus": 0,
            "points": 0,
            "pointsCount": 0,
            "realWallet": 0,
            "tender": price,
            "tenderMethod": "cash",
            "earnedPoints": 0,
            "kind": "package",
        },
    )
    db.add(invoice)
    await db.flush()
    db.add(
        InvoiceLine(
            invoice_id=invoice.id,
            kind="package",
            name=package.name,
            qty=1,
            unit_price=price,
            gst_rate=0,
            line_total=price,
            service_id=package.service_id,
        )
    )
    if await tenant_allows(db, tenant, "loyalty"):
        messaging = await ensure_messaging(db, customer.salon_id)
        rate = int(messaging.points_per_hundred or 0)
        earned = int(price // 100) * rate
        if earned:
            customer.loyalty_points = int(customer.loyalty_points or 0) + earned
            invoice.settlement = {**invoice.settlement, "earnedPoints": earned}
    await db.flush()
    return CustomerPackageOut(
        id=held.id,
        customer_id=customer.id,
        customer_name=customer.full_name,
        package_id=package.id,
        package_name=package.name,
        sessions_total=held.sessions_total,
        sessions_used=0,
        expires_at=held.expires_at,
        status=held.status.value,
    )


@router.get("/membership-plans", response_model=list[MembershipPlanOut])
async def list_membership_plans(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[MembershipPlanOut]:
    require_role(user, *DESK)
    salon = await ensure_salon_access(db, user, salon_id)
    from app.models import MembershipPlan

    rows = (await db.scalars(select(MembershipPlan).where(MembershipPlan.salon_id == salon.id).order_by(MembershipPlan.name))).all()
    return [
        MembershipPlanOut(
            id=row.id,
            salon_id=row.salon_id,
            name=row.name,
            annual_fee=_money(row.annual_fee),
            discount_percent=_money(row.discount_percent),
            is_active=row.is_active,
        )
        for row in rows
    ]


@router.post("/membership-plans", response_model=MembershipPlanOut, status_code=201)
async def create_membership_plan(body: MembershipPlanIn, user: CurrentUser, db: DB) -> MembershipPlanOut:
    require_role(user, *CATALOGUE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    from app.models import MembershipPlan, Tenant
    from app.services.entitlements import tenant_allows

    tenant = await db.get(Tenant, salon.tenant_id)
    if not await tenant_allows(db, tenant, "membership"):
        raise Conflict("Membership is turned off", code="membership_off")
    row = MembershipPlan(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        name=body.name,
        annual_fee=body.annual_fee,
        discount_percent=body.discount_percent,
    )
    db.add(row)
    await db.flush()
    return MembershipPlanOut(
        id=row.id,
        salon_id=row.salon_id,
        name=row.name,
        annual_fee=_money(row.annual_fee),
        discount_percent=_money(row.discount_percent),
        is_active=row.is_active,
    )


@router.get("/customer-memberships", response_model=list[CustomerMembershipOut])
async def list_customer_memberships(
    user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")
) -> list[CustomerMembershipOut]:
    """Every membership sold at this salon, including ones that have expired."""
    from app.models import CustomerMembership, MembershipPlan

    require_role(user, *DESK)
    salon = await ensure_salon_access(db, user, salon_id)
    rows = (
        await db.execute(
            select(CustomerMembership, Customer, MembershipPlan)
            .join(Customer, Customer.id == CustomerMembership.customer_id)
            .join(MembershipPlan, MembershipPlan.id == CustomerMembership.plan_id)
            .where(Customer.salon_id == salon.id)
            .order_by(CustomerMembership.starts_at.desc())
            .limit(200)
        )
    ).all()
    return [
        CustomerMembershipOut(
            id=held.id,
            customer_id=customer.id,
            customer_name=customer.full_name,
            plan_id=plan.id,
            plan_name=plan.name,
            discount_percent=_money(plan.discount_percent),
            fee=_money(held.fee),
            starts_at=held.starts_at,
            expires_at=held.expires_at,
            status=held.status,
        )
        for held, customer, plan in rows
    ]


@router.post("/customer-memberships", response_model=CustomerOut, status_code=201)
async def sell_membership(body: SellMembershipIn, user: CurrentUser, db: DB) -> CustomerOut:
    """The fee is income. The plan is only a status and a service discount."""
    require_role(user, *DESK)
    from app.models import CustomerMembership, Invoice, InvoiceLine, InvoiceStatus, MembershipPlan, Tenant
    from app.services.entitlements import tenant_allows
    from app.api.routes.commerce import _next_number

    customer = await db.get(Customer, body.customer_id)
    plan = await db.get(MembershipPlan, body.plan_id)
    if customer is None or plan is None or plan.salon_id != customer.salon_id or not plan.is_active:
        raise NotFound("Membership not found")
    await ensure_salon_access(db, user, customer.salon_id)
    tenant = await db.get(Tenant, customer.tenant_id)
    if not await tenant_allows(db, tenant, "membership"):
        raise Conflict("Membership is turned off", code="membership_off")
    now = datetime.now(UTC)
    fee = round(float(plan.annual_fee or 0), 2)
    db.add(
        CustomerMembership(
            customer_id=customer.id,
            plan_id=plan.id,
            starts_at=now,
            expires_at=now + timedelta(days=365),
            fee=fee,
            status="active",
        )
    )
    invoice = Invoice(
        tenant_id=customer.tenant_id,
        salon_id=customer.salon_id,
        customer_id=customer.id,
        number=await _next_number(db, customer.salon_id),
        status=InvoiceStatus.paid,
        pay_method=body.pay_method,
        subtotal=fee,
        discount=0,
        gst=0,
        total=fee,
        paid_at=now,
        settlement={
            "gross": fee,
            "package": 0,
            "membershipDiscount": 0,
            "bonus": 0,
            "points": 0,
            "pointsCount": 0,
            "realWallet": 0,
            "tender": fee,
            "tenderMethod": body.pay_method,
            "earnedPoints": 0,
            "kind": "membership",
        },
    )
    db.add(invoice)
    await db.flush()
    db.add(
        InvoiceLine(
            invoice_id=invoice.id,
            kind="membership",
            name=plan.name,
            qty=1,
            unit_price=fee,
            gst_rate=0,
            line_total=fee,
        )
    )
    await db.flush()
    return (await _customer_outs(db, [customer]))[0]


async def _catalogue_salon(db: DB, token: str, salon_id: uuid.UUID) -> Salon:
    """Salon that this catalogue link is allowed to book. Accepts the salted key or the salon subdomain."""
    parsed = parse_catalogue_token(token)
    if parsed is None:
        salon = await db.scalar(select(Salon).where(func.lower(Salon.slug) == token.strip().lower()))
        if salon is None or salon.id != salon_id or salon.status != SalonStatus.active:
            raise NotFound("Catalogue not found")
        return salon
    code, salt = parsed
    owner = await db.scalar(select(User).where(func.upper(User.hex_code) == code, User.role == Role.super_admin))
    if owner is None or owner.tenant_id is None or not catalogue_salt_ok(owner.catalogue_salt, salt):
        raise NotFound("Catalogue not found")
    salon_ids = set(await db.scalars(select(Membership.salon_id).where(Membership.user_id == owner.id)))
    salon = await db.get(Salon, salon_id)
    if salon is None or salon.id not in salon_ids or salon.status != SalonStatus.active:
        raise NotFound("Catalogue not found")
    return salon


async def _home_on(db: DB, salon: Salon) -> bool:
    from app.services.entitlements import tenant_allows

    tenant = await db.get(Tenant, salon.tenant_id)
    return await tenant_allows(db, tenant, "homeService")


@public_router.get("/catalogue/{group_hex}/staff", response_model=list[PublicStaffOut])
async def public_catalogue_staff(
    group_hex: str,
    db: DB,
    salon_id: uuid.UUID = Query(alias="salonId"),
) -> list[PublicStaffOut]:
    salon = await _catalogue_salon(db, group_hex, salon_id)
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
    home_ids = set(await db.scalars(select(StaffProfile.user_id).where(StaffProfile.available_for_home.is_(True))))
    return [
        PublicStaffOut(
            user_id=person.id,
            full_name=person.full_name,
            job_title=person.job_title,
            available_for_home=person.id in home_ids,
        )
        for person in people
    ]


@public_router.get("/catalogue/{group_hex}/slots", response_model=list[SlotOut])
async def public_catalogue_slots(
    group_hex: str,
    db: DB,
    salon_id: uuid.UUID = Query(alias="salonId"),
    service_id: uuid.UUID = Query(alias="serviceId"),
    day: date = Query(),
    staff_user_id: uuid.UUID | None = Query(None, alias="staffUserId"),
    duration_minutes: int | None = Query(None, alias="durationMinutes", ge=5, le=600),
    also_service_id: list[uuid.UUID] = Query(default=[], alias="alsoServiceId"),
    place: str = Query("salon"),
) -> list[SlotOut]:
    salon = await _catalogue_salon(db, group_hex, salon_id)
    if place == "home" and not await _home_on(db, salon):
        raise Conflict("Home service is turned off", code="home_off")
    return await _open_slots(db, salon, service_id, day, staff_user_id, duration_minutes, also_service_id, place)


@public_router.post("/catalogue/{group_hex}/appointments", response_model=PublicBookingOut, status_code=201)
async def public_catalogue_book(group_hex: str, body: PublicBookingIn, db: DB) -> PublicBookingOut:
    """Guest booking from the customer catalogue. Lands on the salon appointments list as online."""
    salon = await _catalogue_salon(db, group_hex, body.salon_id)
    services: list[Service] = []
    for service_id in body.service_ids:
        service = await db.get(Service, service_id)
        if service is None or service.salon_id != salon.id or not service.is_active:
            raise NotFound("Service not found")
        services.append(service)
    starts = _aware(body.starts_at)
    if starts <= datetime.now(UTC):
        raise Conflict("That time has already passed", code="time_passed")
    staff = await _assert_staff(db, salon, body.staff_user_id)
    place = body.place or "salon"
    if place == "home":
        if not await _home_on(db, salon):
            raise Conflict("Home service is turned off", code="home_off")
        profile = await db.scalar(select(StaffProfile).where(StaffProfile.user_id == staff.id))
        if profile is None or not profile.available_for_home:
            raise Conflict("This stylist is not available for home visits", code="staff_not_home")
        if not (body.address or "").strip():
            raise Conflict("Enter the home address", code="address_required")

    customer = await reuse_or_create(
        db,
        salon,
        name=body.customer_name,
        phone=body.customer_phone,
        email=str(body.customer_email) if body.customer_email else None,
    )
    await claim_account(db, customer)

    visit_id = str(uuid.uuid4()) if len(services) > 1 else None
    note = (body.notes or "").strip()
    notes = f"__visit:{visit_id}__\n{note}" if visit_id and note else (f"__visit:{visit_id}__" if visit_id else (note or None))
    cursor = starts
    names: list[str] = []
    from app.services.whatsapp import notify_booked

    for service in services:
        ends = cursor + timedelta(minutes=service.duration_minutes)
        await _assert_available(db, staff.id, salon.id, cursor, ends)
        await _overlap(db, staff.id, cursor, ends, place=place)
        appt = Appointment(
            tenant_id=salon.tenant_id,
            salon_id=salon.id,
            customer_id=customer.id,
            service_id=service.id,
            staff_user_id=staff.id,
            starts_at=cursor,
            ends_at=ends,
            status=AppointmentStatus.booked,
            source=AppointmentSource.online,
            notes=notes,
            place=place,
            address=(body.address or "").strip() or None,
            home_charge=0,
            home_charge_set=False,
        )
        db.add(appt)
        await db.flush()
        loaded = await _load_appt(db, appt.id)
        await announce_visit(
            db,
            salon=loaded[3],
            customer=loaded[1],
            service=loaded[2],
            staff=loaded[4],
            event="booked",
            when=loaded[0].starts_at,
        )
        await notify_booked(db, appointment=loaded[0], customer=loaded[1], service=loaded[2], salon=loaded[3])
        names.append(service.name)
        cursor = ends

    return PublicBookingOut(
        customer_name=customer.full_name,
        service_name=", ".join(names),
        staff_name=staff.full_name,
        starts_at=starts,
        place=place,
        source="online",
    )


@public_router.post("/catalogue/{group_hex}/events", status_code=204)
async def public_catalogue_event(group_hex: str, body: CatalogueEventIn, db: DB) -> Response:
    """Record a QR scan, a service view, or a booking from the public catalogue."""
    salon = await _catalogue_salon(db, group_hex, body.salon_id)
    db.add(
        CatalogueEvent(
            salon_id=salon.id,
            kind=body.kind,
            service_name=(body.service_name or "").strip() or None,
            visitor=(body.visitor or "").strip() or None,
        )
    )
    await db.flush()
    return Response(status_code=204)


@router.get("/catalogue-report", response_model=CatalogueReportOut)
async def catalogue_report(
    user: CurrentUser,
    db: DB,
    salon_id: uuid.UUID = Query(alias="salonId"),
    days: int = Query(30, ge=1, le=365),
) -> CatalogueReportOut:
    """Traffic from the customer catalogue: QR scans first, then what people opened and booked."""
    salon = await ensure_salon_access(db, user, salon_id)
    start = datetime.now(KOLKATA).date() - timedelta(days=days - 1)
    start_at = datetime.combine(start, time.min, tzinfo=KOLKATA)
    events = (
        await db.scalars(
            select(CatalogueEvent)
            .where(CatalogueEvent.salon_id == salon.id, CatalogueEvent.created_at >= start_at)
            .order_by(CatalogueEvent.created_at.desc())
        )
    ).all()
    scans = [row for row in events if row.kind == "scan"]
    views = [row for row in events if row.kind == "service_view"]
    booked = await db.scalar(
        select(func.count())
        .select_from(Appointment)
        .where(
            Appointment.salon_id == salon.id,
            Appointment.source == AppointmentSource.online,
            Appointment.starts_at >= start_at,
        )
    )
    by_day: dict[str, dict[str, int]] = {}
    for offset in range(days):
        key = (start + timedelta(days=offset)).isoformat()
        by_day[key] = {"scans": 0, "views": 0, "bookings": 0}
    for row in events:
        key = row.created_at.astimezone(KOLKATA).date().isoformat()
        bucket = by_day.get(key)
        if bucket is None:
            continue
        if row.kind == "scan":
            bucket["scans"] += 1
        elif row.kind == "service_view":
            bucket["views"] += 1
    online = (
        await db.scalars(
            select(Appointment.starts_at).where(
                Appointment.salon_id == salon.id,
                Appointment.source == AppointmentSource.online,
                Appointment.starts_at >= start_at,
            )
        )
    ).all()
    for starts_at in online:
        key = starts_at.astimezone(KOLKATA).date().isoformat()
        if key in by_day:
            by_day[key]["bookings"] += 1
    counted: dict[str, int] = defaultdict(int)
    for row in views:
        if row.service_name:
            counted[row.service_name] += 1
    top = sorted(counted.items(), key=lambda item: (-item[1], item[0]))[:8]
    return CatalogueReportOut(
        scans=len(scans),
        people=len({row.visitor for row in scans if row.visitor}),
        service_views=len(views),
        bookings=int(booked or 0),
        by_day=[CatalogueDay(day=day, **counts) for day, counts in by_day.items()],
        top_services=[CatalogueServiceStat(name=name, views=count) for name, count in top],
        recent=[
            CatalogueActivity(kind=row.kind, service_name=row.service_name, at=row.created_at)
            for row in events[:80]
        ],
    )
