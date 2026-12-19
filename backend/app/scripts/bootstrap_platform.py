"""Wipe all app data and create the platform admin from .env.

    python -m app.scripts.bootstrap_platform

Requires PLATFORM_ADMIN_EMAIL and PLATFORM_ADMIN_PASSWORD in backend/.env.
Refuses to run when ENVIRONMENT=production.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import dispose_engine, get_engine, get_sessionmaker
from app.models import Base, Role, Tenant, User


async def _clear_database() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        if tables:
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


async def _create_platform_admin() -> User:
    settings = get_settings()
    email = (settings.platform_admin_email or "").strip().lower()
    password = settings.platform_admin_password or ""
    if not email or not password:
        raise SystemExit(
            "Set PLATFORM_ADMIN_EMAIL and PLATFORM_ADMIN_PASSWORD in backend/.env before bootstrapping"
        )
    if len(password) < 8:
        raise SystemExit("PLATFORM_ADMIN_PASSWORD must be at least 8 characters")

    async with get_sessionmaker()() as db:
        existing = await db.scalar(select(User).where(User.email == email))
        if existing is not None:
            raise SystemExit(f"User already exists for {email}; clear the database first")

        # Platform admin owns the Keeng website — no salon business of their own.
        tenant = Tenant(
            name=settings.platform_admin_business_name or "Keeng",
            business_type="Platform",
            email=email,
            phone=settings.platform_admin_phone,
            license_plan="pro",
            trial_ends_at=datetime(2027, 3, 31, tzinfo=UTC),
        )
        db.add(tenant)
        await db.flush()

        owner = User(
            tenant_id=tenant.id,
            email=email,
            phone=settings.platform_admin_phone,
            full_name=settings.platform_admin_name,
            password_hash=hash_password(password),
            role=Role.platform_admin,
            job_title="Website owner",
        )
        db.add(owner)
        await db.commit()
        await db.refresh(owner)
        return owner


async def main() -> None:
    settings = get_settings()
    if settings.is_production:
        raise SystemExit("Refusing to wipe/bootstrap in production")

    print("Clearing all application tables…")
    await _clear_database()
    owner = await _create_platform_admin()
    await dispose_engine()
    print(f"Platform admin ready: {owner.email} ({owner.full_name})")
    print("Role: website owner (no salon business)")


if __name__ == "__main__":
    asyncio.run(main())
