"""Link team members to their Super Admin via users.sponsor_id

Revision ID: 0018
Revises: 0017
Create Date: 2026-03-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("sponsor_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_users_sponsor_id_users",
        "users",
        "users",
        ["sponsor_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_users_sponsor_id", "users", ["sponsor_id"])

    # Backfill: desk roles invited by a super_admin inherit that SA as sponsor.
    op.execute(
        """
        UPDATE users AS desk
        SET sponsor_id = sa.id
        FROM memberships AS m
        JOIN users AS sa ON sa.id = m.granted_by_id
        WHERE desk.id = m.user_id
          AND desk.role IN ('admin', 'manager', 'employee', 'staff')
          AND desk.sponsor_id IS NULL
          AND sa.role = 'super_admin'
        """
    )


def downgrade() -> None:
    op.drop_index("ix_users_sponsor_id", table_name="users")
    op.drop_constraint("fk_users_sponsor_id_users", "users", type_="foreignkey")
    op.drop_column("users", "sponsor_id")
