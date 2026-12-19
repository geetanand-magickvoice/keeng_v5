"""Track whether a salon role has entered the home charge.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "appointments",
        sa.Column("home_charge_set", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.execute(
        "UPDATE appointments SET home_charge_set = true WHERE place = 'home' AND home_charge > 0"
    )


def downgrade() -> None:
    op.drop_column("appointments", "home_charge_set")
