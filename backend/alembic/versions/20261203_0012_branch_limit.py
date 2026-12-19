"""branch limit for super admins

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-03 16:50:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("branch_limit", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "branch_limit")
