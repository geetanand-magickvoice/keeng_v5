"""GST bills, stock, campaigns, and sales reports.

Revenue is the sum of paid invoices. Managers, front desk, and staff never
receive these totals. A WhatsApp campaign is sent through AiSensy. SMS and
email campaigns are recorded only.
"""

import re
import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import aliased
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import DB, CurrentUser
from app.core.errors import Conflict, NotFound
from app.models import (
    REVENUE_ROLES,
    Appointment,
    AppointmentStatus,
    Campaign,
    Customer,
    CustomerPackage,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    PackageStatus,
    Product,
    Role,
    Salon,
    Service,
    User,
)
from app.schemas import (
    CampaignIn,
    CampaignOut,
    InvoiceIn,
    InvoiceLineOut,
    InvoiceLinesIn,
    InvoiceOut,
    PayInvoiceIn,
    PaymentMethodIn,
    ProductIn,
    ProductOut,
    ProductPatch,
    ReportPay,
    ReportPoint,
    ReportsOut,
    ReportStaff,
)
from app.services.access import ensure_salon_access, require_role
from app.services.customers import attach_login, claim_account, reuse_or_create
from app.services.money import revenue_by_day

router = APIRouter(tags=["commerce"])

KOLKATA = ZoneInfo("Asia/Kolkata")
# The salon desk raises bills and keeps stock. The website owner does not.
BILLING = {Role.super_admin, Role.admin, Role.manager, Role.employee}
STOCK = {Role.super_admin, Role.admin, Role.manager, Role.employee}
OFFICE = REVENUE_ROLES
AUDIENCES = {"all", "birthday", "due", "recent"}


def _money(value) -> float:
    return round(float(value or 0), 2)


def _report_pay(name: str, paid, pay_labels: dict) -> ReportPay:
    rows = [
        row for row in paid
        if pay_labels.get(row.pay_method, row.pay_method or "Unpaid") == name
    ]
    value = _money(sum(float(row.total or 0) for row in rows))
    if name != "Wallet":
        return ReportPay(name=name, value=value)
    actual = 0.0
    bonus = 0.0
    for row in rows:
        settlement = row.settlement if isinstance(row.settlement, dict) else None
        if settlement:
            actual += float(settlement.get("realWallet") or 0)
            bonus += float(settlement.get("bonus") or 0)
        else:
            actual += float(row.total or 0)
    return ReportPay(name=name, value=value, actual=_money(actual), bonus=_money(bonus))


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


def _product_out(row: Product) -> ProductOut:
    return ProductOut(
        id=row.id,
        salon_id=row.salon_id,
        name=row.name,
        category=row.category,
        stock=row.stock,
        min_stock=row.min_stock,
        price=_money(row.price),
        gst_rate=_money(row.gst_rate),
        supplier=row.supplier,
        is_active=row.is_active,
        low_stock=row.stock <= row.min_stock,
    )


async def _invoice_out(db: DB, invoice: Invoice) -> InvoiceOut:
    customer = await db.get(Customer, invoice.customer_id)
    staff = aliased(User)
    rows = (
        await db.execute(
            select(InvoiceLine, staff.full_name)
            .outerjoin(staff, staff.id == InvoiceLine.staff_user_id)
            .where(InvoiceLine.invoice_id == invoice.id)
            .order_by(InvoiceLine.name)
        )
    ).all()
    return InvoiceOut(
        id=invoice.id,
        salon_id=invoice.salon_id,
        number=invoice.number,
        customer_id=invoice.customer_id,
        customer_name=customer.full_name if customer else "Customer",
        appointment_id=invoice.appointment_id,
        status=invoice.status.value,
        pay_method=invoice.pay_method,
        subtotal=_money(invoice.subtotal),
        discount=_money(invoice.discount),
        gst=_money(invoice.gst),
        total=_money(invoice.total),
        paid_at=invoice.paid_at,
        settlement=invoice.settlement,
        lines=[
            InvoiceLineOut(
                kind=line.kind,
                name=line.name,
                qty=line.qty,
                unit_price=_money(line.unit_price),
                gst_rate=_money(line.gst_rate),
                line_total=_money(line.line_total),
                staff_name=staff_name,
            )
            for line, staff_name in rows
        ],
    )


async def _next_number(db: DB, salon_id: uuid.UUID) -> str:
    count = await db.scalar(select(func.count()).select_from(Invoice).where(Invoice.salon_id == salon_id)) or 0
    return f"INV-{count + 1:04d}"


def _net_unit(price: float, rate: float, included: bool) -> float:
    """Bill lines store the price before GST. An included price is split so GST is not added twice."""
    amount = round(float(price), 2)
    rate = float(rate or 0)
    if included and rate:
        tax = round(amount * rate / (100 + rate), 2)
        return round(amount - tax, 2)
    return amount


def _price_lines(raw: list[tuple[float, float, float]], discount_percent: float) -> tuple[float, float, float, list[float]]:
    """Return subtotal, discount, gst, and each line total including its GST."""
    subtotal = round(sum(price * qty for price, qty, _rate in raw), 2)
    discount = round(subtotal * discount_percent / 100, 2)
    taxable_base = subtotal - discount
    totals = []
    gst = 0.0
    for price, qty, rate in raw:
        base = round(price * qty, 2)
        share = 0 if subtotal == 0 else round(base / subtotal * taxable_base, 2)
        tax = round(share * rate / 100, 2)
        gst += tax
        totals.append(round(share + tax, 2))
    return subtotal, discount, round(gst, 2), totals


_VISIT_NOTE = re.compile(r"^__visit:([0-9a-f-]{36})__", re.I)


async def _visit_siblings(db: DB, appt: Appointment) -> list[Appointment]:
    """Appointments booked together as one multi-service visit (shared __visit:uuid__ note)."""
    key = _VISIT_NOTE.match(appt.notes or "")
    if not key:
        return [appt]
    visit_id = key.group(1)
    rows = (
        await db.scalars(
            select(Appointment)
            .where(
                Appointment.salon_id == appt.salon_id,
                Appointment.customer_id == appt.customer_id,
                Appointment.notes.is_not(None),
                Appointment.notes.like(f"__visit:{visit_id}__%"),
                Appointment.status.notin_(
                    [AppointmentStatus.cancelled, AppointmentStatus.no_show]
                ),
            )
            .order_by(Appointment.starts_at)
        )
    ).all()
    return list(rows) or [appt]


async def _reprice_invoice(db: DB, invoice: Invoice) -> None:
    lines = (
        await db.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id == invoice.id))
    ).all()
    raw = [(float(line.unit_price), int(line.qty), float(line.gst_rate)) for line in lines]
    subtotal, discount, gst, totals = _price_lines(raw, float(invoice.discount or 0))
    for line, total in zip(lines, totals, strict=False):
        line.line_total = total
    invoice.subtotal = subtotal
    invoice.discount = discount
    invoice.gst = gst
    invoice.total = round(subtotal - discount + gst, 2)


async def raise_visit_bill(db: DB, appt: Appointment) -> Invoice | None:
    """Create one unpaid bill for a finished visit.

    Multi-service bookings share a visit id in notes — they become one invoice
    with a line per service, not one bill per appointment.
    """
    siblings = await _visit_siblings(db, appt)
    sibling_ids = [row.id for row in siblings]

    existing = await db.scalar(
        select(Invoice).where(Invoice.appointment_id.in_(sibling_ids or [appt.id]))
    )
    if existing is not None:
        # A home visit is billed at the amount the salon typed, once. Do not add the catalogue price.
        if (appt.place or "salon") == "home":
            return existing
        # Make sure this appointment's service is on the shared bill.
        service = await db.get(Service, appt.service_id)
        if service is not None:
            already = await db.scalar(
                select(InvoiceLine.id).where(
                    InvoiceLine.invoice_id == existing.id,
                    InvoiceLine.service_id == service.id,
                    InvoiceLine.kind == "service",
                )
            )
            if already is None:
                db.add(
                    InvoiceLine(
                        invoice_id=existing.id,
                        kind="service",
                        name=service.name,
                        qty=1,
                        unit_price=_net_unit(service.price, service.gst_rate, service.gst_included),
                        gst_rate=service.gst_rate,
                        line_total=_net_unit(service.price, service.gst_rate, service.gst_included),
                        service_id=service.id,
                        staff_user_id=appt.staff_user_id,
                    )
                )
                await db.flush()
                await _reprice_invoice(db, existing)
                await db.flush()
        return existing

    primary = siblings[0]
    priced: list[tuple[Appointment, Service]] = []
    for row in siblings:
        service = await db.get(Service, row.service_id)
        if service is not None:
            priced.append((row, service))
    if not priced:
        return None

    home_rows = [(row, service) for row, service in priced if (row.place or "salon") == "home"]
    if home_rows and len(home_rows) == len(priced):
        # The salon calculated this visit and typed the amount. That is the bill, not the list price.
        charge = round(sum(float(row.home_charge or 0) for row, _service in home_rows), 2)
        names = " · ".join(dict.fromkeys(service.name for _row, service in home_rows))
        raw = [(charge, 1, 0.0)]
        subtotal, discount, gst, totals = _price_lines(raw, 0)
        invoice = Invoice(
            tenant_id=primary.tenant_id,
            salon_id=primary.salon_id,
            customer_id=primary.customer_id,
            appointment_id=primary.id,
            number=await _next_number(db, primary.salon_id),
            status=InvoiceStatus.unpaid,
            subtotal=subtotal,
            discount=discount,
            gst=gst,
            total=round(subtotal - discount + gst, 2),
        )
        db.add(invoice)
        await db.flush()
        staff_id = next((row.staff_user_id for row, _service in home_rows if row.staff_user_id), None)
        service_id = home_rows[0][1].id
        db.add(
            InvoiceLine(
                invoice_id=invoice.id,
                kind="home",
                name=names,
                qty=1,
                unit_price=charge,
                gst_rate=0,
                line_total=totals[0],
                service_id=service_id,
                staff_user_id=staff_id,
            )
        )
        await db.flush()
        return invoice

    raw = [(_net_unit(service.price, service.gst_rate, service.gst_included), 1, float(service.gst_rate)) for _, service in priced]
    subtotal, discount, gst, totals = _price_lines(raw, 0)
    invoice = Invoice(
        tenant_id=primary.tenant_id,
        salon_id=primary.salon_id,
        customer_id=primary.customer_id,
        appointment_id=primary.id,
        number=await _next_number(db, primary.salon_id),
        status=InvoiceStatus.unpaid,
        subtotal=subtotal,
        discount=discount,
        gst=gst,
        total=round(subtotal - discount + gst, 2),
    )
    db.add(invoice)
    await db.flush()
    for (row, service), line_total in zip(priced, totals, strict=False):
        db.add(
            InvoiceLine(
                invoice_id=invoice.id,
                kind="service",
                name=service.name,
                qty=1,
                unit_price=_net_unit(service.price, service.gst_rate, service.gst_included),
                gst_rate=service.gst_rate,
                line_total=line_total,
                service_id=service.id,
                staff_user_id=row.staff_user_id,
            )
        )
    await db.flush()
    return invoice


async def _package_balance(db: DB, customer: Customer) -> tuple[list[CustomerPackage], int]:
    now = datetime.now(UTC)
    packages = list(
        await db.scalars(
            select(CustomerPackage)
            .where(
                CustomerPackage.customer_id == customer.id,
                CustomerPackage.status == PackageStatus.active,
                CustomerPackage.expires_at > now,
                CustomerPackage.sessions_used < CustomerPackage.sessions_total,
            )
            .order_by(CustomerPackage.expires_at)
        )
    )
    left = sum(max(0, row.sessions_total - row.sessions_used) for row in packages)
    return packages, left


async def _burn_sessions(packages: list[CustomerPackage], count: int) -> None:
    remaining = count
    for row in packages:
        if remaining <= 0:
            break
        available = max(0, row.sessions_total - row.sessions_used)
        take = min(available, remaining)
        row.sessions_used += take
        remaining -= take
        if row.sessions_used >= row.sessions_total:
            row.status = PackageStatus.completed


async def _apply_package_sessions(
    db: DB, invoice: Invoice, customer: Customer, sessions_to_use: int
) -> float:
    """Burn package sessions and knock that many service units off the bill. Returns ₹ covered."""
    want = int(sessions_to_use or 0)
    if want <= 0:
        return 0.0
    lines = list(await db.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id == invoice.id)))
    # Highest-value service units first so limited sessions save the most.
    units: list[float] = []
    for line in lines:
        if line.kind != "service" or line.qty < 1:
            continue
        each = round(float(line.line_total or 0) / line.qty, 2)
        units.extend([each] * line.qty)
    units.sort(reverse=True)
    if not units:
        raise Conflict("This bill has no services to cover with a package", code="no_services")
    packages, left = await _package_balance(db, customer)
    if left < 1:
        raise Conflict("No package sessions left", code="package_empty")
    use = min(want, left, len(units))
    if want > left:
        raise Conflict(
            f"Package has {left} session{'s' if left != 1 else ''} left",
            code="package_short",
        )
    covered = round(sum(units[:use]), 2)
    due = round(float(invoice.total or 0), 2)
    covered = min(covered, due)
    await _burn_sessions(packages, use)
    invoice.discount = round(float(invoice.discount or 0) + covered, 2)
    invoice.total = round(due - covered, 2)
    return covered


async def _apply_wallet(db: DB, invoice: Invoice, customer: Customer, wallet_amount: float) -> float:
    """Take rupees from the membership wallet and reduce what is due. Returns amount used."""
    want = round(float(wallet_amount or 0), 2)
    if want <= 0:
        return 0.0
    due = round(float(invoice.total or 0), 2)
    balance = round(float(customer.wallet_balance or 0), 2)
    if balance <= 0:
        raise Conflict("Wallet balance is empty", code="wallet_empty")
    use = min(want, due, balance)
    if want - balance > 0.001:
        raise Conflict(
            f"Wallet has ₹{balance:,.2f}; cannot use ₹{want:,.2f}",
            code="wallet_short",
        )
    customer.wallet_balance = round(balance - use, 2)
    invoice.discount = round(float(invoice.discount or 0) + use, 2)
    invoice.total = round(due - use, 2)
    return use


async def _active_membership_percent(db: DB, customer: Customer) -> float:
    from app.models import CustomerMembership, MembershipPlan

    row = (
        await db.execute(
            select(MembershipPlan.discount_percent)
            .join(CustomerMembership, CustomerMembership.plan_id == MembershipPlan.id)
            .where(
                CustomerMembership.customer_id == customer.id,
                CustomerMembership.status == "active",
                CustomerMembership.expires_at > datetime.now(UTC),
                MembershipPlan.is_active.is_(True),
            )
            .order_by(CustomerMembership.expires_at.desc())
            .limit(1)
        )
    ).first()
    return float(row[0]) if row else 0.0


async def _cover_package(db: DB, customer: Customer, lines: list[InvoiceLine], sessions: int) -> float:
    """Burn service credits. A covered service is ₹0 and gets no membership discount."""
    want = int(sessions or 0)
    if want <= 0:
        return 0.0
    from app.models import Package

    held = list(
        (
            await db.execute(
                select(CustomerPackage, Package)
                .join(Package, Package.id == CustomerPackage.package_id)
                .where(
                    CustomerPackage.customer_id == customer.id,
                    CustomerPackage.status == PackageStatus.active,
                    CustomerPackage.expires_at > datetime.now(UTC),
                    CustomerPackage.sessions_used < CustomerPackage.sessions_total,
                )
                .order_by(CustomerPackage.expires_at)
                .with_for_update()
            )
        ).all()
    )
    units: list[tuple[float, uuid.UUID | None]] = []
    for line in lines:
        if line.kind != "service" or line.qty < 1:
            continue
        each = round(float(line.line_total or 0) / line.qty, 2)
        units.extend((each, line.service_id) for _ in range(line.qty))
    units.sort(key=lambda item: item[0], reverse=True)
    if want and not units:
        raise Conflict("This bill has no services to cover with a package", code="no_services")
    covered = 0.0
    used = 0
    for value, service_id in units:
        if used >= want:
            break
        match = next(
            (
                row
                for row, package in held
                if row.sessions_used < row.sessions_total
                and (package.service_id is None or package.service_id == service_id)
            ),
            None,
        )
        if match is None:
            continue
        match.sessions_used += 1
        if match.sessions_used >= match.sessions_total:
            match.status = PackageStatus.completed
        covered = round(covered + value, 2)
        used += 1
    if want > used:
        raise Conflict(f"Package has {used} matching session{'s' if used != 1 else ''} left", code="package_short")
    return covered


async def _mark_paid(
    db: DB,
    invoice: Invoice,
    method: str,
    redeem_points: int = 0,
    wallet_amount: float = 0,
    package_sessions: int = 0,
    bonus_amount: float | None = None,
) -> None:
    # Already paid — only correct the payment method.
    if invoice.status == InvoiceStatus.paid:
        invoice.pay_method = method
        return
    from app.models import Tenant
    from app.services.entitlements import tenant_allows
    from app.services.settlement import SettlementError, settle
    from app.services.whatsapp import ensure_messaging

    customer = await db.scalar(select(Customer).where(Customer.id == invoice.customer_id).with_for_update())
    if customer is None:
        invoice.status = InvoiceStatus.paid
        invoice.pay_method = method
        invoice.paid_at = datetime.now(UTC)
        return

    from app.services.notices import announce_payment
    from app.services.whatsapp import notify_invoice

    tenant = await db.get(Tenant, invoice.tenant_id)
    packages_on = await tenant_allows(db, tenant, "packages")
    loyalty_on = await tenant_allows(db, tenant, "loyalty")
    wallet_on = await tenant_allows(db, tenant, "wallet")
    membership_on = await tenant_allows(db, tenant, "membership")
    lines = list(await db.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id == invoice.id)))
    service_gross = round(sum(float(line.line_total or 0) for line in lines if line.kind == "service"), 2)
    sessions = int(package_sessions or 0)
    if method == "package" and sessions < 1:
        sessions = sum(line.qty for line in lines if line.kind == "service")
    try:
        package_cover = await _cover_package(db, customer, lines, sessions if packages_on else 0)
        messaging = await ensure_messaging(db, invoice.salon_id)
        result = settle(
            gross=float(invoice.total or 0),
            service_gross=service_gross,
            package_cover=package_cover,
            membership_percent=await _active_membership_percent(db, customer),
            bonus_balance=float(customer.bonus_wallet or 0),
            bonus_use=bonus_amount,
            points_balance=int(customer.loyalty_points or 0),
            point_value=float(messaging.point_value or 1),
            points_use=int(redeem_points or 0),
            real_balance=float(customer.real_wallet or 0),
            real_use=float(wallet_amount or 0),
            points_per_hundred=int(messaging.points_per_hundred or 0),
            loyalty_on=loyalty_on,
            wallet_on=wallet_on,
            membership_on=membership_on,
            packages_on=packages_on,
        )
    except SettlementError as exc:
        raise Conflict(str(exc), code=exc.code) from exc
    if result.tender > 0.001 and method not in {"cash", "upi", "card"}:
        raise Conflict(
            f"Still due ₹{result.tender:,.2f}. Choose UPI, cash, or card for the rest.",
            code="balance_due",
        )
    covered = round(
        result.package + result.membership_discount + result.bonus + result.points + result.real_wallet,
        2,
    )
    if covered:
        invoice.discount = round(float(invoice.discount or 0) + covered, 2)
        invoice.total = round(float(invoice.total or 0) - covered, 2)
    customer.bonus_wallet = round(float(customer.bonus_wallet or 0) - result.bonus, 2)
    customer.real_wallet = round(float(customer.real_wallet or 0) - result.real_wallet, 2)
    customer.wallet_balance = round(float(customer.real_wallet) + float(customer.bonus_wallet), 2)
    customer.loyalty_points = int(customer.loyalty_points or 0) - result.points_count + result.earned_points
    if result.tender <= 0.001 and method not in {"cash", "upi", "card"}:
        method = "package" if result.package >= result.real_wallet + result.bonus + result.points else "wallet"
    invoice.settlement = {**result.as_dict(), "tenderMethod": method}
    invoice.status = InvoiceStatus.paid
    invoice.pay_method = method
    invoice.paid_at = datetime.now(UTC)
    await announce_payment(db, invoice, customer)
    salon = await db.get(Salon, invoice.salon_id)
    if salon is not None:
        await notify_invoice(db, invoice=invoice, customer=customer, salon=salon)


# ---------- Stock ----------


@router.get("/products", response_model=list[ProductOut])
async def list_products(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[ProductOut]:
    require_role(user, *STOCK)
    salon = await ensure_salon_access(db, user, salon_id)
    rows = (
        await db.scalars(select(Product).where(Product.salon_id == salon.id).order_by(Product.category, Product.name))
    ).all()
    return [_product_out(row) for row in rows]


@router.post("/products", response_model=ProductOut, status_code=201)
async def create_product(body: ProductIn, user: CurrentUser, db: DB) -> ProductOut:
    require_role(user, *STOCK)
    salon = await ensure_salon_access(db, user, body.salon_id)
    row = Product(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        name=body.name,
        category=body.category,
        stock=body.stock,
        min_stock=body.min_stock,
        price=body.price,
        gst_rate=body.gst_rate,
        supplier=body.supplier,
    )
    db.add(row)
    await db.flush()
    return _product_out(row)


@router.patch("/products/{product_id}", response_model=ProductOut)
async def update_product(product_id: uuid.UUID, body: ProductPatch, user: CurrentUser, db: DB) -> ProductOut:
    require_role(user, *STOCK)
    row = await db.get(Product, product_id)
    if row is None:
        raise NotFound("Product not found")
    await ensure_salon_access(db, user, row.salon_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    await db.flush()
    return _product_out(row)


# ---------- Invoices ----------


@router.get("/invoices", response_model=list[InvoiceOut])
async def list_invoices(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[InvoiceOut]:
    require_role(user, *BILLING)
    salon = await ensure_salon_access(db, user, salon_id)
    rows = (
        await db.scalars(
            select(Invoice).where(Invoice.salon_id == salon.id).order_by(Invoice.created_at.desc()).limit(200)
        )
    ).all()
    return [await _invoice_out(db, row) for row in rows]


@router.post("/invoices", response_model=InvoiceOut, status_code=201)
async def create_invoice(body: InvoiceIn, user: CurrentUser, db: DB) -> InvoiceOut:
    require_role(user, *BILLING)
    if body.pay_now and body.pay_method is None:
        raise Conflict("Choose how this bill is paid", code="pay_method_required")
    salon = await ensure_salon_access(db, user, body.salon_id)
    appointment = None
    if body.appointment_id:
        appointment = await db.get(Appointment, body.appointment_id)
        if appointment is None or appointment.salon_id != salon.id:
            raise NotFound("Appointment not found")
        existing = await db.scalar(select(Invoice.id).where(Invoice.appointment_id == appointment.id))
        if existing:
            raise Conflict("This visit already has a bill", code="already_billed")

    if body.customer_id:
        customer = await db.get(Customer, body.customer_id)
        if customer is None:
            raise NotFound("Customer not found")
    elif appointment is not None:
        customer = await db.get(Customer, appointment.customer_id)
    elif body.customer_name:
        customer = await reuse_or_create(db, salon, name=body.customer_name, phone=body.customer_phone)
    else:
        raise Conflict("Choose a customer or enter a name", code="customer_required")
    await claim_account(db, customer)
    if appointment is not None and customer.id != appointment.customer_id:
        raise Conflict("This visit belongs to a different customer", code="customer_mismatch")

    priced: list[tuple[float, float, float]] = []
    built: list[InvoiceLine] = []
    for item in body.lines:
        if item.kind == "service":
            service = await db.get(Service, item.ref_id)
            if service is None or service.salon_id != salon.id or not service.is_active:
                raise NotFound("Service not found")
            priced.append((_net_unit(service.price, service.gst_rate, service.gst_included), item.qty, float(service.gst_rate)))
            seller = item.staff_user_id or body.staff_user_id
            if seller is None and appointment is not None and appointment.service_id == service.id:
                seller = appointment.staff_user_id
            splits = [{"staffUserId": str(share.staff_user_id), "percent": share.percent} for share in item.shares]
            if splits and abs(sum(share.percent for share in item.shares) - 100) > 0.01:
                raise Conflict("A split must add up to 100 percent", code="bad_split")
            built.append(
                InvoiceLine(
                    kind="service",
                    name=service.name,
                    qty=item.qty,
                    unit_price=_net_unit(service.price, service.gst_rate, service.gst_included),
                    gst_rate=service.gst_rate,
                    line_total=0,
                    service_id=service.id,
                    staff_user_id=item.shares[0].staff_user_id if splits else seller,
                    splits=splits or None,
                )
            )
        else:
            product = await db.get(Product, item.ref_id)
            if product is None or product.salon_id != salon.id or not product.is_active:
                raise NotFound("Product not found")
            if product.stock < item.qty:
                raise Conflict(f"{product.name} only has {product.stock} left", code="out_of_stock")
            product.stock -= item.qty
            priced.append((float(product.price), item.qty, float(product.gst_rate)))
            built.append(
                InvoiceLine(
                    kind="product",
                    name=product.name,
                    qty=item.qty,
                    unit_price=product.price,
                    gst_rate=product.gst_rate,
                    line_total=0,
                    product_id=product.id,
                    staff_user_id=item.staff_user_id or body.staff_user_id,
                )
            )
    if appointment is not None and (appointment.place or "salon") == "home":
        # The amount typed for this home visit replaces the catalogue price.
        charge = float(appointment.home_charge or 0)
        kept_lines: list[InvoiceLine] = []
        kept_prices: list[tuple[float, float, float]] = []
        for line, item in zip(built, priced, strict=True):
            if line.kind == "service":
                continue
            kept_lines.append(line)
            kept_prices.append(item)
        built = kept_lines
        priced = kept_prices
        visit_service = await db.get(Service, appointment.service_id)
        priced.append((charge, 1, 0.0))
        built.append(
            InvoiceLine(
                kind="home",
                name=visit_service.name if visit_service else "Home charge",
                qty=1,
                unit_price=charge,
                gst_rate=0,
                line_total=0,
                service_id=appointment.service_id,
                staff_user_id=appointment.staff_user_id,
            )
        )

    subtotal, discount, gst, totals = _price_lines(priced, body.discount_percent)
    for line, total in zip(built, totals, strict=True):
        line.line_total = total
    invoice = Invoice(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        customer_id=customer.id,
        appointment_id=appointment.id if appointment else None,
        number=await _next_number(db, salon.id),
        status=InvoiceStatus.unpaid,
        subtotal=subtotal,
        discount=discount,
        gst=gst,
        total=round(subtotal - discount + gst, 2),
    )
    db.add(invoice)
    await db.flush()
    for line in built:
        line.invoice_id = invoice.id
        db.add(line)
    await db.flush()
    if body.pay_now:
        await _mark_paid(
            db, invoice, body.pay_method, body.redeem_points, body.wallet_amount, body.package_sessions, body.bonus_amount
        )
    return await _invoice_out(db, invoice)


@router.get("/me/bills", response_model=list[InvoiceOut])
async def my_bills(user: CurrentUser, db: DB) -> list[InvoiceOut]:
    require_role(user, Role.customer)
    await attach_login(db, user)
    rows = (
        await db.scalars(
            select(Invoice)
            .join(Customer, Customer.id == Invoice.customer_id)
            .where(Customer.user_id == user.id)
            .order_by(Invoice.created_at.desc())
            .limit(50)
        )
    ).all()
    return [await _invoice_out(db, row) for row in rows]


@router.post("/me/bills/{invoice_id}/pay", response_model=InvoiceOut)
async def pay_my_bill(invoice_id: uuid.UUID, body: PayInvoiceIn, user: CurrentUser, db: DB) -> InvoiceOut:
    """The customer records UPI or card. Cash is still taken at the desk."""
    require_role(user, Role.customer)
    if body.pay_method == "cash":
        raise Conflict("Pay cash at the salon", code="pay_at_desk")
    await attach_login(db, user)
    invoice = await db.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFound("Invoice not found")
    customer = await db.get(Customer, invoice.customer_id)
    if customer is None or customer.user_id != user.id:
        raise NotFound("Invoice not found")
    await _mark_paid(
        db, invoice, body.pay_method, body.redeem_points, body.wallet_amount, body.package_sessions, body.bonus_amount
    )
    return await _invoice_out(db, invoice)


@router.post("/invoices/{invoice_id}/pay", response_model=InvoiceOut)
async def pay_invoice(invoice_id: uuid.UUID, body: PayInvoiceIn, user: CurrentUser, db: DB) -> InvoiceOut:
    require_role(user, *BILLING)
    invoice = await db.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFound("Invoice not found")
    await ensure_salon_access(db, user, invoice.salon_id)
    await _mark_paid(
        db, invoice, body.pay_method, body.redeem_points, body.wallet_amount, body.package_sessions, body.bonus_amount
    )
    return await _invoice_out(db, invoice)


@router.patch("/invoices/{invoice_id}/payment", response_model=InvoiceOut)
async def update_payment_method(invoice_id: uuid.UUID, body: PaymentMethodIn, user: CurrentUser, db: DB) -> InvoiceOut:
    """Record a different cash, UPI, or card method. The amount and settlement stay the same."""
    require_role(user, *BILLING)
    invoice = await db.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFound("Invoice not found")
    await ensure_salon_access(db, user, invoice.salon_id)
    if invoice.status != InvoiceStatus.paid:
        raise Conflict("Only a paid bill can change the payment mode", code="not_paid")
    invoice.pay_method = body.pay_method
    if isinstance(invoice.settlement, dict):
        invoice.settlement = {**invoice.settlement, "tenderMethod": body.pay_method}
        flag_modified(invoice, "settlement")
    await db.flush()
    return await _invoice_out(db, invoice)


@router.post("/invoices/{invoice_id}/lines", response_model=InvoiceOut)
async def add_invoice_lines(invoice_id: uuid.UUID, body: InvoiceLinesIn, user: CurrentUser, db: DB) -> InvoiceOut:
    """Add a service or product the customer took after the first bill was saved."""
    require_role(user, *BILLING)
    invoice = await db.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFound("Invoice not found")
    salon = await ensure_salon_access(db, user, invoice.salon_id)
    appointment = await db.get(Appointment, invoice.appointment_id) if invoice.appointment_id else None
    existing = (await db.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id == invoice.id))).all()
    priced = [(float(line.unit_price), line.qty, float(line.gst_rate)) for line in existing]
    for item in body.lines:
        if item.kind == "service":
            service = await db.get(Service, item.ref_id)
            if service is None or service.salon_id != salon.id or not service.is_active:
                raise NotFound("Service not found")
            seller = item.staff_user_id or body.staff_user_id
            if seller is None and appointment is not None:
                seller = appointment.staff_user_id
            splits = [{"staffUserId": str(share.staff_user_id), "percent": share.percent} for share in item.shares]
            if splits and abs(sum(share.percent for share in item.shares) - 100) > 0.01:
                raise Conflict("A split must add up to 100 percent", code="bad_split")
            line = InvoiceLine(
                invoice_id=invoice.id,
                kind="service",
                name=service.name,
                qty=item.qty,
                unit_price=_net_unit(service.price, service.gst_rate, service.gst_included),
                gst_rate=service.gst_rate,
                line_total=0,
                service_id=service.id,
                staff_user_id=item.shares[0].staff_user_id if splits else seller,
                splits=splits or None,
            )
            priced.append((_net_unit(service.price, service.gst_rate, service.gst_included), item.qty, float(service.gst_rate)))
        else:
            product = await db.get(Product, item.ref_id)
            if product is None or product.salon_id != salon.id or not product.is_active:
                raise NotFound("Product not found")
            if product.stock < item.qty:
                raise Conflict(f"{product.name} only has {product.stock} left", code="out_of_stock")
            product.stock -= item.qty
            line = InvoiceLine(
                invoice_id=invoice.id,
                kind="product",
                name=product.name,
                qty=item.qty,
                unit_price=product.price,
                gst_rate=product.gst_rate,
                line_total=0,
                product_id=product.id,
                staff_user_id=item.staff_user_id or body.staff_user_id,
            )
            priced.append((float(product.price), item.qty, float(product.gst_rate)))
        db.add(line)
        existing.append(line)
    discount_percent = 0 if invoice.subtotal == 0 else round(float(invoice.discount) / float(invoice.subtotal) * 100, 2)
    subtotal, discount, gst, totals = _price_lines(priced, discount_percent)
    invoice.subtotal = subtotal
    invoice.discount = discount
    invoice.gst = gst
    invoice.total = round(subtotal - discount + gst, 2)
    for line, total in zip(existing, totals, strict=True):
        line.line_total = total
    await db.flush()
    return await _invoice_out(db, invoice)


# ---------- Campaigns ----------


async def _matching_customers(db: DB, salon_id: uuid.UUID, audience: str) -> list[Customer]:
    customers = (await db.scalars(select(Customer).where(Customer.salon_id == salon_id))).all()
    if audience == "all":
        return list(customers)
    from app.services.whatsapp import ensure_messaging

    messaging = await ensure_messaging(db, salon_id)
    winback_after = messaging.winback_days or 21
    found = (
        await db.execute(
            select(Appointment).where(Appointment.customer_id.in_([row.id for row in customers] or [uuid.uuid4()]))
        )
    ).scalars().all() if customers else []
    grouped: dict[uuid.UUID, list[Appointment]] = defaultdict(list)
    for appt in found:
        grouped[appt.customer_id].append(appt)
    today = datetime.now(KOLKATA).date()
    now = datetime.now(UTC)
    open_status = {AppointmentStatus.booked, AppointmentStatus.confirmed, AppointmentStatus.checked_in, AppointmentStatus.in_service}
    picked = []
    for row in customers:
        history = grouped.get(row.id, [])
        completed = [appt for appt in history if appt.status in {AppointmentStatus.completed, AppointmentStatus.billed} and appt.starts_at <= now]
        upcoming = [appt for appt in history if appt.status in open_status and appt.starts_at >= now]
        last = max(completed, key=lambda appt: appt.starts_at) if completed else None
        days = (today - last.starts_at.astimezone(KOLKATA).date()).days if last else None
        until = _days_until_birthday(row.date_of_birth, today)
        if audience == "birthday" and until is not None and until <= 14:
            picked.append(row)
        elif audience == "due" and days is not None and days >= winback_after and not upcoming:
            picked.append(row)
        elif audience == "recent" and days is not None and days <= 7:
            picked.append(row)
    return picked


def _empty_audience(audience: str, winback_days: int) -> str:
    if audience == "due":
        return (
            f"Nobody is due for a repeat visit yet. Winback starts {winback_days} days after the last visit, "
            "and only when they have no upcoming booking."
        )
    if audience == "birthday":
        return "Nobody has a birthday in the next 14 days."
    if audience == "recent":
        return "Nobody has visited in the last 7 days."
    return "This salon has no customers yet."


async def _reach(db: DB, row: Campaign) -> CampaignOut:
    out = _campaign_out(row)
    if row.status == "sent":
        return out
    people = await _matching_customers(db, row.salon_id, row.audience)
    if row.channel == "whatsapp":
        people = [person for person in people if person.phone]
    return out.model_copy(update={"recipient_count": len(people)})


def _campaign_out(row: Campaign) -> CampaignOut:
    return CampaignOut(
        id=row.id,
        salon_id=row.salon_id,
        name=row.name,
        channel=row.channel,
        audience=row.audience,
        message=row.message,
        status=row.status,
        recipient_count=row.recipient_count,
        sent_at=row.sent_at,
    )


@router.get("/campaigns", response_model=list[CampaignOut])
async def list_campaigns(user: CurrentUser, db: DB, salon_id: uuid.UUID = Query(alias="salonId")) -> list[CampaignOut]:
    require_role(user, *OFFICE)
    salon = await ensure_salon_access(db, user, salon_id)
    rows = (
        await db.scalars(select(Campaign).where(Campaign.salon_id == salon.id).order_by(Campaign.created_at.desc()))
    ).all()
    return [await _reach(db, row) for row in rows]


@router.post("/campaigns", response_model=CampaignOut, status_code=201)
async def create_campaign(body: CampaignIn, user: CurrentUser, db: DB) -> CampaignOut:
    require_role(user, *OFFICE)
    salon = await ensure_salon_access(db, user, body.salon_id)
    row = Campaign(
        tenant_id=salon.tenant_id,
        salon_id=salon.id,
        name=body.name,
        channel=body.channel,
        audience=body.audience,
        message=body.message,
        status="draft",
    )
    db.add(row)
    await db.flush()
    return await _reach(db, row)


@router.post("/campaigns/{campaign_id}/send", response_model=CampaignOut)
async def send_campaign(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> CampaignOut:
    """Send a WhatsApp campaign, or record an SMS or email campaign."""
    require_role(user, *OFFICE)
    row = await db.get(Campaign, campaign_id)
    if row is None:
        raise NotFound("Campaign not found")
    await ensure_salon_access(db, user, row.salon_id)
    if row.status == "sent":
        raise Conflict("This campaign was already recorded", code="already_sent")
    if row.audience not in AUDIENCES:
        raise Conflict("Choose an audience", code="bad_audience")
    people = await _matching_customers(db, row.salon_id, row.audience)
    if row.channel == "whatsapp":
        from app.services.whatsapp import ensure_messaging, send_offer

        messaging = await ensure_messaging(db, row.salon_id)
        if not people:
            raise Conflict(_empty_audience(row.audience, messaging.winback_days or 21), code="nobody_to_send")
        targets = [person for person in people if person.phone]
        if not targets:
            raise Conflict("These customers have no phone number, so WhatsApp cannot reach them.", code="no_phones")
        salon = await db.get(Salon, row.salon_id)
        if salon is None:
            raise NotFound("Salon not found")
        for person in targets:
            await send_offer(db, salon=salon, customer=person, message=row.message)
        row.recipient_count = len(targets)
    else:
        row.recipient_count = len(people)
    row.status = "sent"
    row.sent_at = datetime.now(UTC)
    await db.flush()
    return await _reach(db, row)


# ---------- Reports ----------


@router.get("/reports", response_model=ReportsOut)
async def reports(
    user: CurrentUser,
    db: DB,
    salon_id: uuid.UUID | None = Query(None, alias="salonId"),
    days: int = Query(30, ge=7, le=180),
) -> ReportsOut:
    require_role(user, *OFFICE)
    if salon_id:
        salon = await ensure_salon_access(db, user, salon_id)
        salon_ids = [salon.id]
    else:
        from app.services.access import accessible_salon_ids

        salon_ids = await accessible_salon_ids(db, user, include_inactive=False)
    start = datetime.now(KOLKATA) - timedelta(days=days)
    paid = []
    if salon_ids:
        paid = (
            await db.execute(
                select(Invoice).where(
                    Invoice.salon_id.in_(salon_ids),
                    Invoice.status == InvoiceStatus.paid,
                    Invoice.paid_at >= start,
                )
            )
        ).scalars().all()
    invoice_ids = [row.id for row in paid]
    service_rows = []
    staff_rows = []
    if invoice_ids:
        service_rows = (
            await db.execute(
                select(InvoiceLine.name, func.coalesce(func.sum(InvoiceLine.line_total), 0))
                .where(InvoiceLine.invoice_id.in_(invoice_ids), InvoiceLine.kind == "service")
                .group_by(InvoiceLine.name)
                .order_by(func.sum(InvoiceLine.line_total).desc())
            )
        ).all()
        staff_user = aliased(User)
        staff_rows = (
            await db.execute(
                select(staff_user.full_name, func.count(), func.coalesce(func.sum(InvoiceLine.line_total), 0))
                .join(staff_user, staff_user.id == InvoiceLine.staff_user_id)
                .where(InvoiceLine.invoice_id.in_(invoice_ids))
                .group_by(staff_user.full_name)
                .order_by(func.sum(InvoiceLine.line_total).desc())
            )
        ).all()
    pay_labels = {"upi": "UPI", "cash": "Cash", "card": "Card", "wallet": "Wallet", "package": "Package"}
    methods = Counter(pay_labels.get(row.pay_method, row.pay_method or "Unpaid") for row in paid)
    customers = 0
    appointments = 0
    if salon_ids:
        customers = await db.scalar(select(func.count()).select_from(Customer).where(Customer.salon_id.in_(salon_ids))) or 0
        appointments = (
            await db.scalar(
                select(func.count()).select_from(Appointment).where(
                    Appointment.salon_id.in_(salon_ids), Appointment.starts_at >= start
                )
            )
            or 0
        )
    actual_amount = 0.0
    bonus_amount = 0.0
    for row in paid:
        settlement = row.settlement if isinstance(row.settlement, dict) else None
        if settlement:
            actual_amount += float(settlement.get("tender") or 0) + float(settlement.get("realWallet") or 0)
            bonus_amount += float(settlement.get("bonus") or 0)
        else:
            actual_amount += float(row.total or 0)
    return ReportsOut(
        revenue_by_day=await revenue_by_day(db, salon_ids, days if days <= 31 else 30),
        services=[ReportPoint(name=name, revenue=_money(total)) for name, total in service_rows],
        staff=[ReportStaff(name=name, appointments=count, revenue=_money(total)) for name, count, total in staff_rows],
        payments=[
            _report_pay(name, paid, pay_labels)
            for name in methods
        ],
        revenue=_money(sum(float(row.total) for row in paid)),
        actual_amount=_money(actual_amount),
        bonus_amount=_money(bonus_amount),
        invoices=len(paid),
        customers=customers,
        appointments=appointments,
    )
