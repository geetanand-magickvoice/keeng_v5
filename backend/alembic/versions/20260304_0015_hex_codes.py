"""Add random hex_code columns to tenants, users, salons

Revision ID: 0015
Revises: 0014
Create Date: 2026-03-04
"""

from __future__ import annotations

import secrets

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def _fill(table: str, prefix: str) -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text(f"SELECT id FROM {table} WHERE hex_code IS NULL")).fetchall()
    for (row_id,) in rows:
        code = f"{prefix}-{secrets.token_hex(4).upper()}"
        conn.execute(
            sa.text(f"UPDATE {table} SET hex_code = :code WHERE id = :id"),
            {"code": code, "id": row_id},
        )


def upgrade() -> None:
    op.add_column("tenants", sa.Column("hex_code", sa.String(length=24), nullable=True))
    op.add_column("users", sa.Column("hex_code", sa.String(length=24), nullable=True))
    op.add_column("salons", sa.Column("hex_code", sa.String(length=24), nullable=True))

    # Role-aware user prefixes
    conn = op.get_bind()
    users = conn.execute(sa.text("SELECT id, role FROM users WHERE hex_code IS NULL")).fetchall()
    for row_id, role in users:
        prefix = "SA" if role == "super_admin" else "PA" if role == "platform_admin" else "U"
        code = f"{prefix}-{secrets.token_hex(4).upper()}"
        conn.execute(
            sa.text("UPDATE users SET hex_code = :code WHERE id = :id"),
            {"code": code, "id": row_id},
        )
    _fill("tenants", "T")
    _fill("salons", "S")

    op.create_unique_constraint("uq_tenants_hex_code", "tenants", ["hex_code"])
    op.create_unique_constraint("uq_users_hex_code", "users", ["hex_code"])
    op.create_unique_constraint("uq_salons_hex_code", "salons", ["hex_code"])


def downgrade() -> None:
    op.drop_constraint("uq_salons_hex_code", "salons", type_="unique")
    op.drop_constraint("uq_users_hex_code", "users", type_="unique")
    op.drop_constraint("uq_tenants_hex_code", "tenants", type_="unique")
    op.drop_column("salons", "hex_code")
    op.drop_column("users", "hex_code")
    op.drop_column("tenants", "hex_code")
