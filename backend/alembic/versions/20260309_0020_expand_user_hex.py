"""Expand legacy 8-digit user hex codes to 16 digits

Revision ID: 0020
Revises: 0019
Create Date: 2026-03-09
"""

from __future__ import annotations

import secrets

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

_PREFIX = {
    "super_admin": "SA",
    "admin": "A",
    "manager": "M",
    "employee": "E",
    "staff": "ST",
}


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            """
            SELECT id, role, hex_code FROM users
            WHERE is_active IS TRUE
              AND role IN ('super_admin', 'admin', 'manager', 'employee', 'staff')
              AND (
                hex_code IS NULL
                OR length(split_part(hex_code, '-', 2)) < 16
              )
            """
        )
    ).fetchall()
    for row_id, role, _old in rows:
        prefix = _PREFIX.get(role)
        if not prefix:
            continue
        for _ in range(12):
            code = f"{prefix}-{secrets.token_hex(8).upper()}"
            taken = conn.execute(
                sa.text("SELECT 1 FROM users WHERE hex_code = :code LIMIT 1"),
                {"code": code},
            ).fetchone()
            if not taken:
                conn.execute(
                    sa.text("UPDATE users SET hex_code = :code WHERE id = :id"),
                    {"code": code, "id": row_id},
                )
                break


def downgrade() -> None:
    # Irreversible: old short codes are not retained.
    pass
