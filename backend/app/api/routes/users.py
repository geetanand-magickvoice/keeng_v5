"""Team members (super_admins, managers, employees, staff) and their salon access.

Who can do what:
- platform_admin: manage any non-owner user in the business; grant/revoke salon access.
- super_admin:  manage admins, managers, employees and staff in salons they can access.
- admin:        manage managers, employees and staff in their salon.
- manager:      invite employees and staff into their salon.
- employee, staff, customer: no access to this API.
"""

import uuid

from fastapi import APIRouter, Query, Request, status
from sqlalchemy import func, or_, select

from app.api.deps import DB, CurrentUser, client_ip
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.models import SINGLE_SALON_ROLES, Membership, Role, Salon, Tenant, TokenPurpose, User
from app.schemas import MessageOut, SalonIdsIn, UserCreateIn, UserList, UserOut, UserUpdateIn
from app.services import email as mailer
from app.services import tokens
from app.services.access import accessible_salon_ids, ensure_phone_available, is_website_owner, require_role
from app.services.audit import audit
from app.services.ids import allocate_user_hex, ensure_full_user_hex, normalize_hex_query, role_kind

router = APIRouter(prefix="/users", tags=["users"])

_DESK_UNDER_SA = {Role.admin, Role.manager, Role.employee, Role.staff}


async def _salon_ids_of(db: DB, user_id: uuid.UUID) -> list[uuid.UUID]:
    return list((await db.scalars(select(Membership.salon_id).where(Membership.user_id == user_id))).all())


async def _super_admin_of_salon(db: DB, salon_id: uuid.UUID) -> uuid.UUID | None:
    """The one active Super Admin for a salon (if any)."""
    return await db.scalar(
        select(User.id)
        .join(Membership, Membership.user_id == User.id)
        .where(
            Membership.salon_id == salon_id,
            User.role == Role.super_admin,
            User.is_active.is_(True),
            ~User.email.like("%@removed.invalid"),
        )
        .limit(1)
    )


async def _sponsor_for_actor(
    db: DB,
    actor: User,
    role: Role,
    salon_ids: list[uuid.UUID] | None = None,
) -> uuid.UUID | None:
    """Desk roles belong to a Super Admin group; Super Admins are roots.

    Prefer the inviting Super Admin; otherwise the Super Admin of the assigned salon.
    """
    if role == Role.super_admin:
        return None
    if role not in _DESK_UNDER_SA:
        return None
    if actor.role == Role.super_admin:
        return actor.id
    if actor.sponsor_id:
        return actor.sponsor_id
    for sid in salon_ids or []:
        sa_id = await _super_admin_of_salon(db, sid)
        if sa_id:
            return sa_id
    return None


async def _link_sponsor_from_salons(db: DB, user: User) -> None:
    """If a desk user has no sponsor, attach the Super Admin of their salon."""
    if user.role not in _DESK_UNDER_SA or user.sponsor_id:
        return
    for sid in await _salon_ids_of(db, user.id):
        sa_id = await _super_admin_of_salon(db, sid)
        if sa_id:
            user.sponsor_id = sa_id
            return


async def _to_out(db: DB, u: User) -> UserOut:
    await _link_sponsor_from_salons(db, u)
    sponsor_hex = None
    sponsor_name = None
    if u.sponsor_id:
        sponsor = await db.get(User, u.sponsor_id)
        if sponsor is not None:
            sponsor_hex = sponsor.hex_code
            sponsor_name = sponsor.full_name
    return UserOut(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        phone=u.phone,
        role=u.role,
        job_title=u.job_title,
        is_active=u.is_active,
        invite_pending=u.password_hash is None,
        salon_ids=await _salon_ids_of(db, u.id),
        branch_limit=u.branch_limit,
        last_login_at=u.last_login_at,
        created_at=u.created_at,
        hex_code=u.hex_code,
        sponsor_id=u.sponsor_id,
        sponsor_hex_code=sponsor_hex,
        sponsor_name=sponsor_name,
    )


def _assignable_roles(actor: User) -> set[Role]:
    if actor.role == Role.platform_admin:
        return {Role.super_admin, Role.admin, Role.manager, Role.employee, Role.staff}
    if actor.role == Role.super_admin:
        return {Role.admin, Role.manager, Role.employee, Role.staff}
    if actor.role == Role.admin:
        return {Role.manager, Role.employee, Role.staff}
    if actor.role == Role.manager:
        return {Role.employee, Role.staff}
    return set()


def _manageable_roles(actor: User) -> set[Role]:
    return _assignable_roles(actor)


def _one_salon_message(role: Role) -> str:
    label = role.value.replace("_", " ")
    article = "An" if label[0] in "aeiou" else "A"
    return f"{article} {label} must belong to exactly one salon"


async def _check_salons(db: DB, actor: User, role: Role, salon_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    salon_ids = list(dict.fromkeys(salon_ids))
    if role in SINGLE_SALON_ROLES and len(salon_ids) != 1:
        raise AppError(_one_salon_message(role), code="one_salon_required")
    allowed = set(await accessible_salon_ids(db, actor))
    if not set(salon_ids) <= allowed:
        raise Forbidden("You can only assign salons you have access to")
    if salon_ids:
        tenant_ids = set(
            (await db.scalars(select(Salon.tenant_id).where(Salon.id.in_(salon_ids)))).all()
        )
        if len(tenant_ids) != 1:
            raise AppError("Pick salons from one client business", code="one_business_required")
    return salon_ids


async def _tenant_id_for_salons(db: DB, actor: User, salon_ids: list[uuid.UUID]) -> uuid.UUID | None:
    """New team members join the salon business, not the Keeng platform tenant."""
    if salon_ids:
        tenant_ids = set(
            (await db.scalars(select(Salon.tenant_id).where(Salon.id.in_(salon_ids)))).all()
        )
        if len(tenant_ids) == 1:
            return next(iter(tenant_ids))
    return actor.tenant_id


async def _ensure_one_super_admin_per_salon(
    db: DB,
    salon_ids: list[uuid.UUID],
    *,
    except_user_id: uuid.UUID | None = None,
) -> None:
    """Each salon may have at most one active Super Admin."""
    if not salon_ids:
        return
    stmt = (
        select(Salon.id, Salon.name, User.full_name, User.hex_code)
        .join(Membership, Membership.salon_id == Salon.id)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.salon_id.in_(salon_ids),
            User.role == Role.super_admin,
            User.is_active.is_(True),
            ~User.email.like("%@removed.invalid"),
        )
    )
    if except_user_id is not None:
        stmt = stmt.where(User.id != except_user_id)
    row = (await db.execute(stmt.limit(1))).first()
    if row is None:
        return
    salon_id, salon_name, sa_name, sa_hex = row
    who = sa_hex or sa_name or "another Super Admin"
    label = salon_name or "This salon"
    raise Conflict(
        f"{label} already has Super Admin {who}. One salon can have only one Super Admin.",
        code="salon_super_admin_taken",
    )


async def _get_resettable(db: DB, actor: User, user_id: uuid.UUID) -> User:
    """Any member the actor can see, including themselves. Customers use the forgot-password page."""
    require_role(actor, Role.platform_admin, Role.super_admin, Role.admin, Role.manager)
    target = await db.get(User, user_id)
    if target is None or target.role == Role.customer:
        raise NotFound("User not found")
    if await is_website_owner(db, actor):
        tenant = await db.get(Tenant, target.tenant_id) if target.tenant_id else None
        if tenant is None or (tenant.business_type or "").lower() == "platform":
            raise NotFound("User not found")
        return target
    if target.tenant_id != actor.tenant_id:
        raise NotFound("User not found")
    if actor.role == Role.platform_admin or target.id == actor.id:
        return target
    if target.role not in _manageable_roles(actor) | {actor.role}:
        raise Forbidden("Only the owner can change this user")
    mine = set(await accessible_salon_ids(db, actor))
    if not set(await _salon_ids_of(db, target.id)) & mine:
        raise NotFound("User not found")
    return target


async def _get_manageable(db: DB, actor: User, user_id: uuid.UUID) -> User:
    """Load a user the actor may change. Others look like 404."""
    target = await db.get(User, user_id)
    if target is None or target.role == Role.customer:
        raise NotFound("User not found")
    if await is_website_owner(db, actor):
        tenant = await db.get(Tenant, target.tenant_id) if target.tenant_id else None
        if tenant is None or (tenant.business_type or "").lower() == "platform":
            raise NotFound("User not found")
        if target.role == Role.platform_admin:
            raise NotFound("User not found")
        return target
    if target.tenant_id != actor.tenant_id:
        raise NotFound("User not found")
    if actor.role == Role.platform_admin:
        if target.role == Role.platform_admin and target.id != actor.id:
            raise NotFound("User not found")
        return target
    if actor.role in {Role.super_admin, Role.admin, Role.manager}:
        if target.role not in _manageable_roles(actor):
            raise Forbidden("Only the owner can change this user")
        mine = set(await accessible_salon_ids(db, actor))
        if not set(await _salon_ids_of(db, target.id)) & mine:
            raise NotFound("User not found")
        return target
    raise Forbidden("You do not have permission to do this")


@router.get("", response_model=UserList)
async def list_users(
    actor: CurrentUser,
    db: DB,
    salon_id: uuid.UUID | None = Query(None, alias="salonId"),
    role: Role | None = None,
    q: str | None = Query(None, max_length=100),
    include_inactive: bool = Query(True, alias="includeInactive"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100, alias="pageSize"),
) -> UserList:
    require_role(actor, Role.platform_admin, Role.super_admin, Role.admin, Role.manager)
    if await is_website_owner(db, actor):
        client_tenants = select(Tenant.id).where(func.lower(Tenant.business_type) != "platform")
        stmt = select(User).where(User.tenant_id.in_(client_tenants), User.role != Role.customer)
    else:
        stmt = select(User).where(User.tenant_id == actor.tenant_id, User.role != Role.customer)
    # Soft-deleted team members (Remove) must never reappear in the table.
    stmt = stmt.where(~User.email.like("%@removed.invalid"))
    if actor.role == Role.platform_admin:
        # Platform admin manages invited team roles (not themselves).
        stmt = stmt.where(User.role.in_(_assignable_roles(actor)))

    if actor.role != Role.platform_admin:
        scope = await accessible_salon_ids(db, actor)
        stmt = stmt.where(User.id.in_(select(Membership.user_id).where(Membership.salon_id.in_(scope))))
        visible = _manageable_roles(actor) | {actor.role}
        stmt = stmt.where(User.role.in_(visible))
    if salon_id:
        stmt = stmt.where(User.id.in_(select(Membership.user_id).where(Membership.salon_id == salon_id)))
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        like = f"%{q.lower()}%"
        hex_needle = normalize_hex_query(q)
        # Match name/email, own hex, or Super Admin group hex (sponsor).
        clauses = [func.lower(User.full_name).like(like), func.lower(User.email).like(like)]
        if hex_needle:
            hex_like = f"%{hex_needle}%"
            hex_norm = func.replace(func.upper(User.hex_code), "-", "")
            clauses.append(hex_norm.ilike(hex_like))
            sponsor_ids = select(User.id).where(
                User.role == Role.super_admin,
                func.replace(func.upper(User.hex_code), "-", "").ilike(hex_like),
            )
            clauses.append(User.sponsor_id.in_(sponsor_ids))
        stmt = stmt.where(or_(*clauses))
    if not include_inactive:
        stmt = stmt.where(User.is_active.is_(True))

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = (await db.scalars(stmt.order_by(User.created_at).offset((page - 1) * page_size).limit(page_size))).all()
    team_roles = {Role.super_admin, Role.admin, Role.manager, Role.employee, Role.staff}
    dirty = False
    for u in rows:
        if u.is_active and u.role in team_roles:
            if await ensure_full_user_hex(db, u):
                dirty = True
        before = u.sponsor_id
        await _link_sponsor_from_salons(db, u)
        if u.sponsor_id != before:
            dirty = True
    if dirty:
        await db.flush()
    return UserList(items=[await _to_out(db, u) for u in rows], total=total, page=page, page_size=page_size)


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreateIn, actor: CurrentUser, request: Request, db: DB) -> UserOut:
    role = Role(body.role)
    if role not in _assignable_roles(actor):
        raise Forbidden("You cannot add a user with this role")
    branch_limit = None
    if role == Role.super_admin:
        # Assign only the salons explicitly picked on invite — not every salon up to branch_limit.
        if not body.salon_ids:
            raise AppError("Pick a salon for this Super Admin", code="salon_required")
        salon_ids = await _check_salons(db, actor, role, list(body.salon_ids))
        if body.branch_limit is not None:
            branch_limit = body.branch_limit
    else:
        salon_ids = await _check_salons(db, actor, role, body.salon_ids)

    tenant_id = await _tenant_id_for_salons(db, actor, salon_ids)
    existing = await db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if role == Role.super_admin:
        await _ensure_one_super_admin_per_salon(
            db, salon_ids, except_user_id=existing.id if existing else None
        )
    # Re-invite: removed/disabled accounts keep the email until deleted — reclaim them.
    if existing is not None and (
        existing.is_active
        or existing.tenant_id != tenant_id
        or existing.role == Role.platform_admin
        or existing.role == Role.customer
    ):
        raise Conflict("A user with this email already exists", code="email_taken")
    await ensure_phone_available(db, body.phone, except_user_id=existing.id if existing else None)

    sponsor_id = await _sponsor_for_actor(db, actor, role, salon_ids)

    if existing is not None:
        for m in list(await db.scalars(select(Membership).where(Membership.user_id == existing.id))):
            await db.delete(m)
        existing.full_name = body.full_name
        existing.phone = body.phone
        existing.role = role
        existing.job_title = body.job_title
        existing.branch_limit = branch_limit
        existing.sponsor_id = sponsor_id
        existing.is_active = True
        existing.password_hash = None
        existing.token_version += 1
        existing.hex_code = await allocate_user_hex(db, role)
        await tokens.revoke_all_for_user(db, existing.id)
        user = existing
        action = "user.reinvite"
    else:
        user = User(
            tenant_id=tenant_id,
            email=body.email,
            phone=body.phone,
            full_name=body.full_name,
            role=role,
            job_title=body.job_title,
            branch_limit=branch_limit,
            sponsor_id=sponsor_id,
            hex_code=await allocate_user_hex(db, role),
            password_hash=None,
        )
        db.add(user)
        await db.flush()
        action = "user.create"

    db.add_all([Membership(user_id=user.id, salon_id=sid, granted_by_id=actor.id) for sid in salon_ids])
    raw = await tokens.issue_one_time_token(db, user, TokenPurpose.invite)
    audit(
        db,
        actor=actor,
        action=action,
        target_type="user",
        target_id=user.id,
        meta={"role": role.value, "salon_ids": [str(s) for s in salon_ids]},
        ip=client_ip(request),
    )
    tenant = await db.get(Tenant, tenant_id)
    await db.commit()
    emailed = await mailer.send_invite(user.email, user.full_name, tenant.name if tenant else "Your salon", raw)
    out = await _to_out(db, user)
    return out.model_copy(update={"invite_link": mailer.invite_link(raw), "invite_email_sent": emailed})


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: uuid.UUID, actor: CurrentUser, request: Request, db: DB) -> None:
    """Remove a team member: clear salon access, free email/phone, deactivate permanently."""
    require_role(actor, Role.platform_admin, Role.super_admin, Role.admin, Role.manager)
    target = await _get_manageable(db, actor, user_id)
    if target.id == actor.id:
        raise AppError("You cannot remove your own account", code="self_delete")
    if target.role == Role.platform_admin:
        raise AppError("The platform admin cannot be removed", code="owner_delete")

    for m in list(await db.scalars(select(Membership).where(Membership.user_id == target.id))):
        await db.delete(m)
    await tokens.revoke_all_for_user(db, target.id)
    target.token_version += 1
    target.is_active = False
    target.password_hash = None
    target.branch_limit = None
    # Free unique email/phone so the same person can be invited again.
    target.email = f"deleted+{target.id}@removed.invalid"
    target.phone = None
    target.hex_code = None
    target.sponsor_id = None
    audit(
        db,
        actor=actor,
        action="user.delete",
        target_type="user",
        target_id=target.id,
        meta={"email_freed": True},
        ip=client_ip(request),
    )
    await db.commit()


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, actor: CurrentUser, db: DB) -> UserOut:
    if actor.id == user_id:
        return await _to_out(db, actor)
    return await _to_out(db, await _get_manageable(db, actor, user_id))


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, body: UserUpdateIn, actor: CurrentUser, request: Request, db: DB) -> UserOut:
    target = actor if actor.id == user_id else await _get_manageable(db, actor, user_id)
    data = body.model_dump(exclude_unset=True)
    if target.id == actor.id and any(k in data for k in ("role", "email", "is_active")):
        if "is_active" in data and not data["is_active"]:
            raise AppError("You cannot deactivate your own account", code="self_deactivate")
        if "role" in data:
            raise AppError("You cannot change your own role", code="self_role")
    if "is_active" in data and target.is_active and not data["is_active"]:
        target.token_version += 1
        await tokens.revoke_all_for_user(db, target.id)
    if "phone" in data:
        await ensure_phone_available(db, data["phone"], except_user_id=target.id)
    if "email" in data and data["email"]:
        email = data["email"]
        taken = await db.scalar(
            select(func.count())
            .select_from(User)
            .where(func.lower(User.email) == email.lower(), User.id != target.id)
        )
        if taken:
            raise Conflict("A user with this email already exists", code="email_taken")
        data["email"] = email
    if "role" in data:
        new_role = Role(data["role"])
        if new_role not in _assignable_roles(actor):
            raise Forbidden("You cannot assign this role")
        if target.role == Role.platform_admin:
            raise AppError("The platform admin role cannot be changed here", code="owner_role")
        data["role"] = new_role
        if new_role != Role.super_admin:
            data["branch_limit"] = None
        elif "branch_limit" not in data and target.branch_limit is None:
            data["branch_limit"] = 1
        team_roles = {Role.super_admin, Role.admin, Role.manager, Role.employee, Role.staff}
        if new_role in team_roles and (not target.hex_code or role_kind(new_role) != role_kind(target.role)):
            data["hex_code"] = await allocate_user_hex(db, new_role)
        elif new_role not in team_roles:
            data["hex_code"] = None
        # Promote to Super Admin → become a group root; desk roles inherit actor's SA group.
        if new_role == Role.super_admin:
            data["sponsor_id"] = None
            await _ensure_one_super_admin_per_salon(
                db, await _salon_ids_of(db, target.id), except_user_id=target.id
            )
        elif new_role in _DESK_UNDER_SA and target.sponsor_id is None:
            data["sponsor_id"] = await _sponsor_for_actor(db, actor, new_role)
    if "branch_limit" in data and data["branch_limit"] is not None:
        role_after = data.get("role", target.role)
        if role_after != Role.super_admin:
            raise AppError("Branch limit applies only to Super Admins", code="branch_limit_role")
        if actor.role != Role.platform_admin:
            raise Forbidden("Only the platform admin can set branch limits")
    for k, v in data.items():
        if k == "full_name" and v is None:
            continue
        setattr(target, k, v)
    audit(
        db,
        actor=actor,
        action="user.update",
        target_type="user",
        target_id=target.id,
        meta={k: (v.value if isinstance(v, Role) else v) for k, v in data.items()},
        ip=client_ip(request),
    )
    await db.flush()
    return await _to_out(db, target)


@router.put("/{user_id}/salons", response_model=UserOut)
async def set_user_salons(user_id: uuid.UUID, body: SalonIdsIn, actor: CurrentUser, request: Request, db: DB) -> UserOut:
    """Replace a user's salon access (e.g. move a stylist to another branch)."""
    require_role(actor, Role.platform_admin, Role.super_admin, Role.admin, Role.manager)
    target = await _get_manageable(db, actor, user_id)
    if target.role == Role.platform_admin:
        raise AppError("The owner has access to every salon", code="owner_access")
    if target.role == Role.super_admin and actor.role != Role.platform_admin:
        raise Forbidden("Only the owner can change an admin's salons")
    salon_ids = body.salon_ids
    if not salon_ids:
        # Allow clearing all salon access (e.g. Remove salon from the team menu).
        new_ids = []
    elif target.role in SINGLE_SALON_ROLES or salon_ids:
        new_ids = await _check_salons(db, actor, target.role, salon_ids)
    else:
        new_ids = []
    current = set(await _salon_ids_of(db, target.id))
    if actor.role in {Role.super_admin, Role.admin, Role.manager}:
        # A super_admin can only move people between salons they themselves manage.
        mine = set(await accessible_salon_ids(db, actor))
        if not current <= mine:
            raise Forbidden("This user also works in salons you don't manage")
    if new_ids:
        salon_tenants = set(
            (await db.scalars(select(Salon.tenant_id).where(Salon.id.in_(new_ids)))).all()
        )
        if salon_tenants != {target.tenant_id}:
            raise Forbidden("You can only assign salons from this person's business")
    if target.role == Role.super_admin:
        await _ensure_one_super_admin_per_salon(db, new_ids, except_user_id=target.id)
    for sid in current - set(new_ids):
        m = await db.get(Membership, (target.id, sid))
        if m:
            await db.delete(m)
    for sid in set(new_ids) - current:
        db.add(Membership(user_id=target.id, salon_id=sid, granted_by_id=actor.id))
    # Desk roles follow the Super Admin of their salon.
    if target.role in _DESK_UNDER_SA:
        target.sponsor_id = None
        for sid in new_ids:
            sa_id = await _super_admin_of_salon(db, sid)
            if sa_id:
                target.sponsor_id = sa_id
                break
    audit(
        db,
        actor=actor,
        action="user.set_salons",
        target_type="user",
        target_id=target.id,
        meta={"from": [str(s) for s in current], "to": [str(s) for s in new_ids]},
        ip=client_ip(request),
    )
    await db.flush()
    return await _to_out(db, target)


@router.post("/{user_id}/salons/{salon_id}", response_model=UserOut)
async def grant_salon(user_id: uuid.UUID, salon_id: uuid.UUID, actor: CurrentUser, request: Request, db: DB) -> UserOut:
    """Owner grants a super_admin access to one more salon."""
    require_role(actor, Role.platform_admin)
    target = await _get_manageable(db, actor, user_id)
    if target.role != Role.super_admin:
        raise AppError(
            "Only admins can have several salons; use PUT /salons to move managers, employees and staff",
            code="not_multi_salon",
        )
    salon = await db.get(Salon, salon_id)
    if salon is None or salon.tenant_id != target.tenant_id:
        raise NotFound("Salon not found")
    if await db.get(Membership, (target.id, salon_id)) is None:
        await _ensure_one_super_admin_per_salon(db, [salon_id], except_user_id=target.id)
        db.add(Membership(user_id=target.id, salon_id=salon_id, granted_by_id=actor.id))
        audit(
            db,
            actor=actor,
            action="access.grant",
            target_type="user",
            target_id=target.id,
            meta={"salon_id": str(salon_id)},
            ip=client_ip(request),
        )
        await db.flush()
    return await _to_out(db, target)


@router.delete("/{user_id}/salons/{salon_id}", response_model=UserOut)
async def revoke_salon(user_id: uuid.UUID, salon_id: uuid.UUID, actor: CurrentUser, request: Request, db: DB) -> UserOut:
    """Owner removes a super_admin's access to one salon without touching the others."""
    require_role(actor, Role.platform_admin)
    target = await _get_manageable(db, actor, user_id)
    if target.role != Role.super_admin:
        raise AppError("Use PUT /salons to move managers, employees and staff", code="not_multi_salon")
    m = await db.get(Membership, (target.id, salon_id))
    if m is not None:
        await db.delete(m)
        audit(
            db,
            actor=actor,
            action="access.revoke",
            target_type="user",
            target_id=target.id,
            meta={"salon_id": str(salon_id)},
            ip=client_ip(request),
        )
        await db.flush()
    return await _to_out(db, target)


@router.post("/{user_id}/resend-invite", response_model=UserOut)
async def resend_invite(user_id: uuid.UUID, actor: CurrentUser, db: DB) -> UserOut:
    target = await _get_manageable(db, actor, user_id)
    if target.password_hash is not None:
        raise AppError("This user has already accepted their invite", code="already_active")
    raw = await tokens.issue_one_time_token(db, target, TokenPurpose.invite)
    tenant = await db.get(Tenant, target.tenant_id)
    await db.commit()
    emailed = await mailer.send_invite(target.email, target.full_name, tenant.name if tenant else "Your salon", raw)
    out = await _to_out(db, target)
    return out.model_copy(update={"invite_link": mailer.invite_link(raw), "invite_email_sent": emailed})


@router.post("/{user_id}/send-reset", response_model=MessageOut)
async def send_password_reset(user_id: uuid.UUID, actor: CurrentUser, db: DB) -> MessageOut:
    """Email a password-reset link to any member this person can see, including themselves."""
    target = await _get_resettable(db, actor, user_id)
    if not target.is_active:
        raise AppError("This account is disabled", code="account_disabled")
    if target.password_hash is None:
        raise AppError("This user has not set a password yet. Resend the invite instead.", code="invite_pending")
    raw = await tokens.issue_one_time_token(db, target, TokenPurpose.password_reset)
    await db.commit()
    await mailer.send_password_reset(target.email, target.full_name, raw)
    return MessageOut(message="Reset email sent")
