"""Refresh-token rotation and one-time (reset / invite) tokens."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError, Unauthorized
from app.core.security import hash_token, new_opaque_token
from app.models import OneTimeToken, RefreshToken, TokenPurpose, User


def _now() -> datetime:
    return datetime.now(UTC)


async def issue_refresh_token(
    db: AsyncSession, user: User, *, family_id: uuid.UUID | None = None, user_agent: str | None = None, ip: str | None = None
) -> str:
    raw = new_opaque_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            family_id=family_id or uuid.uuid4(),
            expires_at=_now() + timedelta(hours=get_settings().session_ttl_hours),
            user_agent=(user_agent or "")[:255] or None,
            ip=ip,
        )
    )
    await db.flush()
    return raw


async def active_refresh_user(db: AsyncSession, raw: str) -> User:
    """The user for a still-valid refresh token. The token stays until logout or expiry."""
    row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    if row is None or row.rotated_at is not None or row.revoked_at is not None:
        raise Unauthorized("Session expired, please sign in again", code="invalid_refresh_token")
    if row.expires_at <= _now():
        raise Unauthorized("Session expired, please sign in again", code="refresh_token_expired")
    user = await db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Account is disabled", code="account_disabled")
    return user


async def revoke_family(db: AsyncSession, family_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


async def revoke_by_raw(db: AsyncSession, raw: str) -> None:
    row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    if row is not None:
        await revoke_family(db, row.family_id)


async def revoke_all_for_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)).values(revoked_at=_now())
    )


def _token_ttl(purpose: TokenPurpose) -> timedelta:
    s = get_settings()
    if purpose == TokenPurpose.password_reset:
        return timedelta(minutes=s.password_reset_ttl_minutes)
    return timedelta(hours=s.invite_ttl_hours)


def _reject_one_time(row: OneTimeToken | None, purpose: TokenPurpose) -> None:
    """Raise a clear error for missing / used / expired one-time links."""
    label = "invite" if purpose == TokenPurpose.invite else "reset"
    if row is None:
        raise AppError(f"This {label} link is invalid. Ask for a new one.", code="invalid_token")
    if row.used_at is not None:
        raise AppError(
            f"This {label} link was already used. Sign in, or ask for a new link.",
            code="token_used",
        )
    if row.expires_at <= _now():
        hours = get_settings().invite_ttl_hours if purpose == TokenPurpose.invite else None
        if hours is not None:
            raise AppError(
                f"This invite link has expired (valid for {hours} hours). Ask your admin to resend it.",
                code="token_expired",
            )
        raise AppError("This reset link has expired. Request a new one.", code="token_expired")


async def issue_one_time_token(db: AsyncSession, user: User, purpose: TokenPurpose) -> str:
    ttl = _token_ttl(purpose)
    # Password-reset: only the newest link stays valid.
    # Invites: keep prior unused links valid so an earlier email/copy still works after resend.
    if purpose == TokenPurpose.password_reset:
        await db.execute(
            update(OneTimeToken)
            .where(OneTimeToken.user_id == user.id, OneTimeToken.purpose == purpose, OneTimeToken.used_at.is_(None))
            .values(used_at=_now())
        )
    raw = new_opaque_token()
    db.add(OneTimeToken(user_id=user.id, purpose=purpose, token_hash=hash_token(raw), expires_at=_now() + ttl))
    await db.flush()
    return raw


async def peek_one_time_token(db: AsyncSession, raw: str, purpose: TokenPurpose) -> User:
    """Resolve a still-valid one-time token without consuming it."""
    raw = (raw or "").strip()
    row = await db.scalar(
        select(OneTimeToken).where(OneTimeToken.token_hash == hash_token(raw), OneTimeToken.purpose == purpose)
    )
    _reject_one_time(row, purpose)
    user = await db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AppError("This link is invalid. Ask for a new one.", code="invalid_token")
    return user


async def consume_one_time_token(db: AsyncSession, raw: str, purpose: TokenPurpose) -> User:
    raw = (raw or "").strip()
    row = await db.scalar(
        select(OneTimeToken).where(OneTimeToken.token_hash == hash_token(raw), OneTimeToken.purpose == purpose).with_for_update()
    )
    _reject_one_time(row, purpose)
    user = await db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AppError("This link is invalid. Ask for a new one.", code="invalid_token")
    row.used_at = _now()
    # Accepting one invite invalidates any other unused invites for the same user.
    if purpose == TokenPurpose.invite:
        await db.execute(
            update(OneTimeToken)
            .where(
                OneTimeToken.user_id == user.id,
                OneTimeToken.purpose == purpose,
                OneTimeToken.id != row.id,
                OneTimeToken.used_at.is_(None),
            )
            .values(used_at=_now())
        )
    return user
