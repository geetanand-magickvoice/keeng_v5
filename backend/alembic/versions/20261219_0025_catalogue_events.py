"""Traffic events for the public catalogue.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "catalogue_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("salon_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("service_name", sa.String(length=120), nullable=True),
        sa.Column("visitor", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["salon_id"], ["salons.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_catalogue_events_salon_created", "catalogue_events", ["salon_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_catalogue_events_salon_created", table_name="catalogue_events")
    op.drop_table("catalogue_events")
