"""Public subdomain slug for each salon.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-19
"""

from __future__ import annotations

import re
import unicodedata

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

_RESERVED = {
    "www", "api", "app", "login", "mail", "admin", "keeng", "localhost",
    "catalogue", "dashboard", "static", "cdn",
}


def _slug(name: str) -> str:
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    text = text[:40].strip("-")
    if not text or text in _RESERVED:
        text = f"{text}-salon" if text else "salon"
        text = text.strip("-")
    return text


def upgrade() -> None:
    op.add_column("salons", sa.Column("slug", sa.String(length=48), nullable=True))
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, name FROM salons ORDER BY created_at")).fetchall()
    used: set[str] = set()
    for salon_id, name in rows:
        base = _slug(name)
        candidate = base
        n = 2
        while candidate in used:
            suffix = f"-{n}"
            candidate = f"{base[: 48 - len(suffix)].strip('-')}{suffix}"
            n += 1
        used.add(candidate)
        conn.execute(
            sa.text("UPDATE salons SET slug = :slug WHERE id = :id"),
            {"slug": candidate, "id": salon_id},
        )
    op.alter_column("salons", "slug", nullable=False)
    op.create_index("uq_salons_slug", "salons", ["slug"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_salons_slug", table_name="salons")
    op.drop_column("salons", "slug")
