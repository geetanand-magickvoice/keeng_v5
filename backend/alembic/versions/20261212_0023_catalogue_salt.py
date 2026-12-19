"""Add a salt for public catalogue links.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("catalogue_salt", sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "catalogue_salt")
