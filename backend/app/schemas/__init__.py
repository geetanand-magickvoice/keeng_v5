"""Request/response schemas. JSON uses camelCase to match the React frontend."""

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator
from pydantic.alias_generators import to_camel

from app.models import Role, SalonStatus


class Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


def _phone(v: str | None) -> str | None:
    if v is None or v == "":
        return None
    digits = re.sub(r"[\s-]", "", v)
    if digits.startswith("+91"):
        digits = digits[3:]
    if not re.fullmatch(r"\d{10}", digits):
        raise ValueError("Enter a valid 10-digit phone number")
    return digits


def _gst(v: str | None) -> str | None:
    if v is None or v.strip() == "":
        return None
    v = v.strip().upper()
    if not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", v):
        raise ValueError("Enter a valid 15-character GSTIN")
    return v


def _lower_email(v: str) -> str:
    return v.strip().lower()


def _password(v: str) -> str:
    if not 8 <= len(v) <= 128:
        raise ValueError("Use 8 to 128 characters")
    if not re.search(r"[A-Z]", v):
        raise ValueError("Include one capital letter")
    if not re.search(r"[a-z]", v):
        raise ValueError("Include one small letter")
    if not re.search(r"\d", v):
        raise ValueError("Include one number")
    if not re.search(r"[^A-Za-z0-9]", v):
        raise ValueError("Include one special character")
    return v


Phone = Annotated[str, AfterValidator(_phone)]
OptPhone = Annotated[str | None, AfterValidator(_phone)]
Email = Annotated[EmailStr, AfterValidator(_lower_email)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, AfterValidator(_password)]


# ---------- Auth ----------


class RegisterBusinessIn(Camel):
    name: Name
    email: Email
    phone: Phone
    business_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    business_type: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    city: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=80)] = None
    password: Password


def _dob(v: date | None) -> date | None:
    if v is None:
        return None
    today = datetime.now().date()
    if v > today:
        raise ValueError("Date of birth cannot be in the future")
    if today.year - v.year > 120:
        raise ValueError("Enter a real date of birth")
    return v


Dob = Annotated[date, AfterValidator(_dob)]
OptDob = Annotated[date | None, AfterValidator(_dob)]
LongText = Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=2000)]


class RegisterCustomerIn(Camel):
    name: Name
    email: Email
    phone: Phone
    password: Password
    date_of_birth: Dob
    allergies: LongText = None
    preferences: LongText = None


class LoginIn(Camel):
    """Sign in with an email or a phone number. The React form sends email only."""

    email: Email | None = None
    phone: OptPhone = None
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]

    @model_validator(mode="after")
    def one_identifier(self):
        if self.email and self.phone:
            raise ValueError("Enter either an email or a phone number")
        if not self.email and not self.phone:
            raise ValueError("Email or phone is required")
        return self


class ForgotPasswordIn(Camel):
    email: Email


class ResetPasswordIn(Camel):
    token: Annotated[str, StringConstraints(min_length=20, max_length=200)]
    password: Password


class AcceptInviteIn(Camel):
    token: Annotated[str, StringConstraints(min_length=20, max_length=200)]
    password: Password
    # Required for Super Admin invites; ignored for other roles.
    salon_name: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] = None
    accepted_terms: bool = False
    # Optional browser data-URL (image/png|jpeg|webp;base64,...)
    logo_data_url: Annotated[str | None, StringConstraints(max_length=2_200_000)] = None


class InvitePreviewOut(Camel):
    role: Role
    full_name: str
    email: str
    needs_onboarding: bool
    salon_id: uuid.UUID | None = None
    salon_name: str | None = None


class ChangePasswordIn(Camel):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: Password


class TenantBrief(Camel):
    id: uuid.UUID
    name: str
    business_type: str
    trial_ends_at: datetime | None = None


class SalonBrief(Camel):
    id: uuid.UUID
    name: str
    slug: str | None = None
    city: str | None = None
    status: SalonStatus
    logo_url: str | None = None


class MeOut(Camel):
    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    role: Role
    job_title: str | None
    tenant: TenantBrief | None
    salons: list[SalonBrief]
    modules: list[str]
    can_view_revenue: bool
    branch_limit: int | None = None
    feature_flags: dict[str, bool] = {}
    hex_code: str | None = None
    sponsor_hex_code: str | None = None
    catalogue_token: str | None = None
    terms_accepted_at: datetime | None = None
    is_master_admin: bool = False
    subscription: dict | None = None
    feature_access: dict[str, dict] = {}


class TokenOut(Camel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: MeOut


class LoginOut(Camel):
    """A code challenge. The session is issued only after the email code is confirmed."""

    two_factor_required: bool = False
    challenge_id: uuid.UUID | None = None
    message: str | None = None
    access_token: str | None = None
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = 0
    user: MeOut | None = None


class LoginCodeIn(Camel):
    challenge_id: uuid.UUID
    code: Annotated[str, StringConstraints(pattern=r"^\d{6}$")]


class MessageOut(Camel):
    message: str


# ---------- Users ----------

AssignableRole = Literal["super_admin", "admin", "manager", "employee", "staff"]


class UserCreateIn(Camel):
    full_name: Name
    email: Email
    phone: OptPhone = None
    role: AssignableRole
    job_title: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=60)] = None
    salon_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    branch_limit: Annotated[int | None, Field(ge=1, le=500)] = None


class UserUpdateIn(Camel):
    full_name: Name | None = None
    email: Email | None = None
    phone: OptPhone = None
    job_title: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=60)] = None
    role: AssignableRole | None = None
    branch_limit: Annotated[int | None, Field(ge=1, le=500)] = None
    is_active: bool | None = None


class SalonIdsIn(Camel):
    salon_ids: list[uuid.UUID] = Field(max_length=200)


class UserOut(Camel):
    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    role: Role
    job_title: str | None
    is_active: bool
    invite_pending: bool
    salon_ids: list[uuid.UUID]
    branch_limit: int | None = None
    last_login_at: datetime | None
    created_at: datetime
    hex_code: str | None = None
    # Super Admin this desk user belongs to (null for Super Admins themselves).
    sponsor_id: uuid.UUID | None = None
    sponsor_hex_code: str | None = None
    sponsor_name: str | None = None
    # Present only right after create/resend so the inviter can copy the link.
    invite_link: str | None = None
    invite_email_sent: bool | None = None


class UserList(Camel):
    items: list[UserOut]
    total: int
    page: int
    page_size: int


# ---------- Salons ----------


class SalonCreateIn(Camel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    phone: Phone
    tenant_id: uuid.UUID | None = None


class SalonUpdateIn(Camel):
    name: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] = None
    city: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = None
    address: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] = None
    phone: OptPhone = None
    status: SalonStatus | None = None


class SalonOut(Camel):
    id: uuid.UUID
    name: str
    city: str | None
    address: str | None
    phone: str | None
    status: SalonStatus
    logo_url: str | None = None
    staff: int = 0
    appointments: int = 0
    # Null for roles that may not see revenue (manager, staff).
    revenue: float | None = None
    created_at: datetime
    tenant_id: uuid.UUID | None = None
    # Platform archive fields (filled for platform_admin listings).
    hex_code: str | None = None
    business_name: str | None = None
    license_plan: Literal["basic", "pro", "plus"] | None = None
    renewal_at: datetime | None = None
    branch_count: int | None = None


class PublicSalonOut(Camel):
    id: uuid.UUID
    name: str
    city: str | None
    address: str | None
    phone: str | None
    business_name: str


class PublicCatalogueCategory(Camel):
    id: uuid.UUID
    name: str
    icon: str | None
    sort_order: int


class PublicCatalogueService(Camel):
    id: uuid.UUID
    name: str
    category_id: uuid.UUID | None = None
    category: str
    duration_minutes: int
    price: float
    gst_rate: float
    gst_included: bool = False
    allow_home_service: bool = False


class PublicCatalogueSalon(Camel):
    id: uuid.UUID
    name: str
    city: str | None
    address: str | None
    phone: str | None
    logo_url: str | None = None
    categories: list[PublicCatalogueCategory]
    services: list[PublicCatalogueService]


class PublicCatalogueOut(Camel):
    group_hex: str
    business_name: str
    home_service: bool = True
    salons: list[PublicCatalogueSalon]


class PublicStaffOut(Camel):
    user_id: uuid.UUID
    full_name: str
    job_title: str | None = None
    available_for_home: bool = False


class PublicBookingIn(Camel):
    salon_id: uuid.UUID
    service_ids: list[uuid.UUID] = Field(min_length=1, max_length=8)
    starts_at: datetime
    staff_user_id: uuid.UUID
    customer_name: Name
    customer_phone: Phone
    customer_email: Email | None = None
    place: Literal["salon", "home"] = "salon"
    address: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=500)] = None
    notes: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=2000)] = None


class CatalogueEventIn(Camel):
    salon_id: uuid.UUID
    kind: Literal["scan", "service_view", "booking"]
    service_name: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=120)] = None
    visitor: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=64)] = None


class CatalogueDay(Camel):
    day: str
    scans: int
    views: int
    bookings: int


class CatalogueServiceStat(Camel):
    name: str
    views: int


class CatalogueActivity(Camel):
    kind: str
    service_name: str | None = None
    at: datetime


class CatalogueReportOut(Camel):
    scans: int
    people: int
    service_views: int
    bookings: int
    by_day: list[CatalogueDay]
    top_services: list[CatalogueServiceStat]
    recent: list[CatalogueActivity]


class PublicBookingOut(Camel):
    customer_name: str
    service_name: str
    staff_name: str | None
    starts_at: datetime
    place: str
    source: str = "online"


# ---------- Settings ----------


class BusinessSettings(Camel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    type: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    email: Email | None = None
    phone: OptPhone = None
    address: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=500)] = None
    gst: Annotated[str | None, AfterValidator(_gst)] = None
    currency: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{3}$")] = "INR"
    timezone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] = "Asia/Kolkata"
    license_plan: Literal["basic", "pro", "plus"] = "basic"
    renewal_at: datetime | None = None
    hex_code: str | None = None


class NotificationPrefs(Camel):
    appointment_reminders: bool = True
    new_bookings: bool = True
    cancellations: bool = True
    low_stock: bool = True
    daily_summary: bool = False
    weekly_summary: bool = True


class FeatureFlags(Camel):
    home_service: bool = True
    wallet: bool = True
    loyalty: bool = True
    membership: bool = True
    packages: bool = True


class BillingConfigIn(Camel):
    trial_days_x: Annotated[int, Field(ge=0, le=3650)]
    pro_plan_amount_y: Annotated[float, Field(ge=0, le=10_000_000)]


class BillingConfigOut(Camel):
    trial_days_x: int
    pro_plan_amount_y: float


class PlatformClientSalonOut(Camel):
    id: uuid.UUID
    name: str
    city: str | None = None
    status: str


class PlatformClientOut(Camel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    email: str | None = None
    hex_code: str | None = None
    plan: str
    prepaid: bool
    trial_started_at: datetime
    trial_expires_at: datetime
    trial_active: bool
    salons: list[PlatformClientSalonOut] = []


class ClientFlagOut(Camel):
    feature_key: str
    label: str
    group_key: str
    description: str = ""
    is_enabled: bool | None = None
    override: bool = False
    updated_by: uuid.UUID | None = None
    updated_at: datetime | None = None


class ClientFlagIn(Camel):
    feature_key: str
    is_enabled: bool | None = None


class ClientFlagsIn(Camel):
    flags: list[ClientFlagIn]


class ClientFlagsOut(Camel):
    tenant_id: uuid.UUID
    tenant_name: str
    plan: str
    flags: list[ClientFlagOut]


class MembershipPlanIn(Camel):
    salon_id: uuid.UUID
    name: Name
    annual_fee: Annotated[float, Field(ge=0, le=10_000_000)]
    discount_percent: Annotated[float, Field(ge=0, le=100)]


class MembershipPlanOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    name: str
    annual_fee: float
    discount_percent: float
    is_active: bool


class SellMembershipIn(Camel):
    customer_id: uuid.UUID
    plan_id: uuid.UUID
    pay_method: Literal["cash", "upi", "card"] = "cash"


class CustomerMembershipOut(Camel):
    id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    plan_id: uuid.UUID
    plan_name: str
    discount_percent: float
    fee: float
    starts_at: datetime
    expires_at: datetime
    status: str


# ---------- Dashboard ----------


class Card(Camel):
    key: str
    label: str
    value: float | int | None
    format: Literal["currency", "number", "text"] = "number"
    hint: str | None = None
    bonus: float | None = None


class ModuleCard(Camel):
    key: str
    label: str
    path: str
    description: str
    available: bool
    release: str


class DashboardOut(Camel):
    role: Role
    scope_label: str
    salon_id: uuid.UUID | None
    cards: list[Card]
    modules: list[ModuleCard]
    revenue_trend: list[dict] | None
    top_services: list[dict]
    today_appointments: list[dict]
    upcoming: list[dict]


# ---------- Bookings (V2) ----------


CategoryName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class ServiceCategoryIn(Camel):
    salon_id: uuid.UUID
    name: CategoryName
    icon: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=40)] = None
    sort_order: Annotated[int, Field(ge=0, le=10_000)] = 0
    is_active: bool = True


class ServiceCategoryPatch(Camel):
    name: CategoryName | None = None
    icon: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=40)] = None
    sort_order: Annotated[int, Field(ge=0, le=10_000)] | None = None
    is_active: bool | None = None


class ServiceCategoryOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    name: str
    icon: str | None
    sort_order: int
    is_active: bool


class ServiceIn(Camel):
    salon_id: uuid.UUID
    name: Name
    category_id: uuid.UUID | None = None
    category: CategoryName = "General"
    duration_minutes: Annotated[int, Field(ge=5, le=480)]
    price: Annotated[float, Field(ge=0, le=10_000_000)]
    gst_rate: Annotated[float, Field(ge=0, le=28)] = 18
    gst_included: bool = False
    is_active: bool = True
    allow_home_service: bool = False
    home_charge: Annotated[float, Field(ge=0, le=10_000_000)] = 0


class HomeServiceFlag(Camel):
    allow_home_service: bool


class ServicePatch(Camel):
    name: Name | None = None
    category_id: uuid.UUID | None = None
    category: CategoryName | None = None
    duration_minutes: Annotated[int, Field(ge=5, le=480)] | None = None
    price: Annotated[float, Field(ge=0, le=10_000_000)] | None = None
    gst_rate: Annotated[float, Field(ge=0, le=28)] | None = None
    gst_included: bool | None = None
    is_active: bool | None = None
    allow_home_service: bool | None = None
    home_charge: Annotated[float, Field(ge=0, le=10_000_000)] | None = None


class ServiceOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    category_id: uuid.UUID | None = None
    name: str
    category: str
    duration_minutes: int
    price: float
    gst_rate: float
    gst_included: bool = False
    is_active: bool
    allow_home_service: bool = False
    home_charge: float | None = None


class CatalogueInstallOut(Camel):
    categories_created: int
    services_created: int


class CustomerIn(Camel):
    salon_id: uuid.UUID
    full_name: Name
    phone: OptPhone = None
    email: Email | None = None
    notes: LongText = None
    date_of_birth: OptDob = None
    allergies: LongText = None
    preferences: LongText = None


class CustomerPatch(Camel):
    full_name: Name | None = None
    phone: OptPhone = None
    email: Email | None = None
    notes: LongText = None
    date_of_birth: OptDob = None
    allergies: LongText = None
    preferences: LongText = None
    share_across_branches: bool | None = None


class VisitBrief(Camel):
    id: uuid.UUID
    starts_at: datetime
    service_name: str
    staff_name: str | None
    status: str
    price: float
    notes: str | None
    salon_name: str


class CustomerOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    full_name: str
    phone: str | None
    email: str | None
    notes: str | None
    date_of_birth: date | None
    allergies: str | None
    preferences: str | None
    loyalty_points: int
    wallet_balance: float = 0
    real_wallet: float = 0
    bonus_wallet: float = 0
    membership_name: str | None = None
    membership_discount_percent: float = 0
    visits: int = 0
    first_visit_at: datetime | None = None
    last_visit_at: datetime | None = None
    next_visit_at: datetime | None = None
    days_since_visit: int | None = None
    days_until_birthday: int | None = None
    birthday_soon: bool = False
    usual_staff: str | None = None
    due_back: bool = False
    share_across_branches: bool = True
    recent_visits: list[VisitBrief] = []


class MyProfileIn(Camel):
    date_of_birth: OptDob = None
    allergies: LongText = None
    preferences: LongText = None


class ShiftIn(Camel):
    weekday: Annotated[int, Field(ge=0, le=6)]
    start_time: Annotated[str, StringConstraints(pattern=r"^\d{2}:\d{2}$")]
    end_time: Annotated[str, StringConstraints(pattern=r"^\d{2}:\d{2}$")]


class ShiftOut(Camel):
    weekday: int
    start_time: str
    end_time: str


class StaffOut(Camel):
    user_id: uuid.UUID
    full_name: str
    job_title: str | None
    salon_id: uuid.UUID
    commission_percent: float | None = None
    product_commission_percent: float | None = None
    service_ids: list[uuid.UUID] = []
    shifts: list[ShiftOut] = []
    breaks: list[ShiftOut] = []
    leave: list["LeaveOut"] = []
    month_pay: float | None = None
    payout_status: str | None = None
    commission_kind: str | None = None
    slab_upto: float | None = None
    slab_percent: float | None = None
    slab_after_percent: float | None = None
    fixed_amount: float | None = None
    base_salary: float | None = None
    incentive: float | None = None
    advance: float | None = None
    service_pay: float | None = None
    product_pay: float | None = None
    salary_pay: float | None = None
    available_for_home: bool = False


class StaffPatch(Camel):
    commission_percent: Annotated[float, Field(ge=0, le=100)] | None = None
    product_commission_percent: Annotated[float, Field(ge=0, le=100)] | None = None
    commission_kind: Literal["percent", "slab", "fixed"] | None = None
    slab_upto: Annotated[float, Field(ge=0, le=10_000_000)] | None = None
    slab_percent: Annotated[float, Field(ge=0, le=100)] | None = None
    slab_after_percent: Annotated[float, Field(ge=0, le=100)] | None = None
    fixed_amount: Annotated[float, Field(ge=0, le=10_000_000)] | None = None
    base_salary: Annotated[float, Field(ge=0, le=10_000_000)] | None = None
    incentive: Annotated[float, Field(ge=0, le=10_000_000)] | None = None
    advance: Annotated[float, Field(ge=0, le=10_000_000)] | None = None
    available_for_home: bool | None = None


class SkillsPut(Camel):
    salon_id: uuid.UUID
    service_ids: list[uuid.UUID] = Field(max_length=40)


class BreaksPut(Camel):
    salon_id: uuid.UUID
    breaks: list[ShiftIn] = Field(max_length=21)


class LeaveIn(Camel):
    salon_id: uuid.UUID
    day: date
    note: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=200)] = None


class LeaveOut(Camel):
    id: uuid.UUID
    day: date
    note: str | None = None


class PayoutIn(Camel):
    salon_id: uuid.UUID
    month: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}$")]


class ShiftsPut(Camel):
    salon_id: uuid.UUID
    shifts: list[ShiftIn] = Field(max_length=21)


class AppointmentIn(Camel):
    salon_id: uuid.UUID
    service_id: uuid.UUID
    starts_at: datetime
    staff_user_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    customer_name: Name | None = None
    customer_phone: OptPhone = None
    customer_email: Email | None = None
    source: Literal["desk", "online", "walk_in"] = "desk"
    place: Literal["salon", "home"] = "salon"
    address: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=500)] = None
    home_charge: Annotated[float | None, Field(ge=0, le=10_000_000)] = None
    notes: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=2000)] = None


class AppointmentPatch(Camel):
    starts_at: datetime | None = None
    staff_user_id: uuid.UUID | None = None
    status: Literal["booked", "confirmed", "checked_in", "in_service", "completed", "billed", "no_show", "cancelled"] | None = None
    notes: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    home_charge: Annotated[float | None, Field(ge=0, le=10_000_000)] = None


class AppointmentOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    salon_name: str
    customer_id: uuid.UUID
    customer_name: str
    customer_phone: str | None
    service_id: uuid.UUID
    service_name: str
    duration_minutes: int
    price: float
    staff_user_id: uuid.UUID | None
    staff_name: str | None
    starts_at: datetime
    ends_at: datetime
    status: str
    source: str
    place: str = "salon"
    address: str | None = None
    home_charge: float | None = None
    home_charge_set: bool = False
    home_charge_pending: bool = False
    notes: str | None


class SlotOut(Camel):
    starts_at: datetime
    label: str
    staff_user_id: uuid.UUID
    staff_name: str
    bookable: bool = True
    closed_reason: str | None = None


class NoticeOut(Camel):
    id: str
    type: Literal["booking", "cancel", "change"]
    title: str
    body: str
    time: str
    group: str


class MyProfileOut(Camel):
    full_name: str
    email: str
    phone: str | None
    date_of_birth: date | None
    allergies: str | None
    preferences: str | None
    visits: list[AppointmentOut] = []


class PackageIn(Camel):
    salon_id: uuid.UUID
    name: Name
    sessions: Annotated[int, Field(ge=1, le=100)]
    price: Annotated[float, Field(ge=0, le=10_000_000)]
    validity_days: Annotated[int, Field(ge=1, le=730)] = 180
    service_id: uuid.UUID | None = None


class PackageOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    name: str
    sessions: int
    price: float
    validity_days: int
    service_id: uuid.UUID | None = None
    is_active: bool


class SellPackageIn(Camel):
    customer_id: uuid.UUID
    package_id: uuid.UUID


class WalletTopUpIn(Camel):
    amount: Annotated[float, Field(gt=0, le=10_000_000)]
    bonus_percent: Annotated[float, Field(ge=0, le=100)] = 0
    pay_method: Literal["cash", "upi", "card"] = "cash"
    note: Annotated[str, StringConstraints(max_length=200)] | None = None


class CustomerPackageOut(Camel):
    id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    package_id: uuid.UUID
    package_name: str
    sessions_total: int
    sessions_used: int
    expires_at: datetime
    status: str


# ---------- Billing, stock, campaigns (V3) ----------

Gst = Annotated[float, Field(ge=0, le=28)]


class ProductIn(Camel):
    salon_id: uuid.UUID
    name: Name
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] = "General"
    stock: Annotated[int, Field(ge=0, le=100_000)] = 0
    min_stock: Annotated[int, Field(ge=0, le=100_000)] = 5
    price: Annotated[float, Field(ge=0, le=10_000_000)]
    gst_rate: Gst = 18
    supplier: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=120)] = None


class ProductPatch(Camel):
    name: Name | None = None
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    stock: Annotated[int, Field(ge=0, le=100_000)] | None = None
    min_stock: Annotated[int, Field(ge=0, le=100_000)] | None = None
    price: Annotated[float, Field(ge=0, le=10_000_000)] | None = None
    gst_rate: Gst | None = None
    supplier: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    is_active: bool | None = None


class ProductOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    name: str
    category: str
    stock: int
    min_stock: int
    price: float
    gst_rate: float
    supplier: str | None
    is_active: bool
    low_stock: bool


class ShareIn(Camel):
    staff_user_id: uuid.UUID
    percent: Annotated[float, Field(gt=0, le=100)]


class InvoiceLineIn(Camel):
    kind: Literal["service", "product"]
    ref_id: uuid.UUID
    qty: Annotated[int, Field(ge=1, le=99)] = 1
    staff_user_id: uuid.UUID | None = None
    shares: list[ShareIn] = Field(default_factory=list, max_length=4)


class InvoiceIn(Camel):
    salon_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    customer_name: Name | None = None
    customer_phone: OptPhone = None
    appointment_id: uuid.UUID | None = None
    discount_percent: Annotated[float, Field(ge=0, le=100)] = 0
    pay_now: bool = True
    pay_method: Literal["cash", "upi", "card", "wallet", "package"] | None = None
    redeem_points: Annotated[int, Field(ge=0, le=100000)] = 0
    wallet_amount: Annotated[float, Field(ge=0, le=10_000_000)] = 0
    bonus_amount: Annotated[float | None, Field(ge=0, le=10_000_000)] = None
    package_sessions: Annotated[int, Field(ge=0, le=100)] = 0
    staff_user_id: uuid.UUID | None = None
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=30)


class InvoiceLinesIn(Camel):
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=30)
    staff_user_id: uuid.UUID | None = None


class PayInvoiceIn(Camel):
    pay_method: Literal["cash", "upi", "card", "wallet", "package"]
    redeem_points: Annotated[int, Field(ge=0, le=100000)] = 0
    wallet_amount: Annotated[float, Field(ge=0, le=10_000_000)] = 0
    bonus_amount: Annotated[float | None, Field(ge=0, le=10_000_000)] = None
    package_sessions: Annotated[int, Field(ge=0, le=100)] = 0


class PaymentMethodIn(Camel):
    """Change only how a paid bill was collected. Amounts stay as they were."""

    pay_method: Literal["cash", "upi", "card"]


class InvoiceLineOut(Camel):
    kind: str
    name: str
    qty: int
    unit_price: float
    gst_rate: float
    line_total: float
    staff_name: str | None = None


class InvoiceOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    number: str
    customer_id: uuid.UUID
    customer_name: str
    appointment_id: uuid.UUID | None
    status: str
    pay_method: str | None
    subtotal: float
    discount: float
    gst: float
    total: float
    paid_at: datetime | None
    settlement: dict | None = None
    lines: list[InvoiceLineOut]


class CampaignIn(Camel):
    salon_id: uuid.UUID
    name: Name
    channel: Literal["whatsapp", "sms", "email"]
    audience: Literal["all", "birthday", "due", "recent"]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class CampaignOut(Camel):
    id: uuid.UUID
    salon_id: uuid.UUID
    name: str
    channel: str
    audience: str
    message: str
    status: str
    recipient_count: int
    sent_at: datetime | None


class ReportPoint(Camel):
    name: str
    revenue: float


class ReportStaff(Camel):
    name: str
    appointments: int
    revenue: float


class ReportPay(Camel):
    name: str
    value: float
    actual: float | None = None
    bonus: float | None = None


class MessagingIn(Camel):
    enabled: bool | None = None
    google_review_url: str | None = None
    reminder_hours: Annotated[int, Field(ge=1, le=72)] | None = None
    feedback_hours: Annotated[int, Field(ge=1, le=72)] | None = None
    winback_days: Annotated[int, Field(ge=7, le=365)] | None = None
    points_per_hundred: Annotated[int, Field(ge=0, le=100)] | None = None
    point_value: Annotated[float, Field(ge=0, le=1000)] | None = None
    project_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    api_password: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    send_confirmation: bool | None = None
    send_reminder: bool | None = None
    send_reschedule: bool | None = None
    send_invoice: bool | None = None
    send_feedback: bool | None = None
    send_review: bool | None = None
    send_winback: bool | None = None
    send_birthday: bool | None = None


class MessagingOut(Camel):
    salon_id: uuid.UUID
    enabled: bool
    google_review_url: str | None
    reminder_hours: int
    feedback_hours: int
    winback_days: int
    points_per_hundred: int
    point_value: float
    project_id: str | None
    has_api_password: bool
    send_confirmation: bool
    send_reminder: bool
    send_reschedule: bool
    send_invoice: bool
    send_feedback: bool
    send_review: bool
    send_winback: bool
    send_birthday: bool
    mode: Literal["aisensy", "meta", "log", "sandesh"]
    webhook_url: str
    templates: list[str]


class WhatsAppMessageOut(Camel):
    id: uuid.UUID
    phone: str
    direction: str
    kind: str
    body: str
    status: str
    created_at: datetime


class DispatchOut(Camel):
    sent: int


class ReportsOut(Camel):
    revenue_by_day: list[dict]
    services: list[ReportPoint]
    staff: list[ReportStaff]
    payments: list[ReportPay]
    revenue: float
    actual_amount: float = 0
    bonus_amount: float = 0
    invoices: int
    customers: int
    appointments: int
