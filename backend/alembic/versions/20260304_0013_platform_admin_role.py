"""Rename master_admin role to platform_admin

Revision ID: 0013
Revises: 0012
Create Date: 2026-03-04 12:50:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE user_role RENAME VALUE 'master_admin' TO 'platform_admin'")


def downgrade() -> None:
    op.execute("ALTER TYPE user_role RENAME VALUE 'platform_admin' TO 'master_admin'")
