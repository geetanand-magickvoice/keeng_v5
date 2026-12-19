"""Add service_categories master table and services.category_id

Revision ID: 0016
Revises: 0015
Create Date: 2026-03-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "service_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("salon_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("icon", sa.String(length=40), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.ForeignKeyConstraint(["salon_id"], ["salons.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_service_categories_salon", "service_categories", ["salon_id"])
    op.create_index("uq_service_categories_salon_name", "service_categories", ["salon_id", "name"], unique=True)

    op.add_column("services", sa.Column("category_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_services_category_id",
        "services",
        "service_categories",
        ["category_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Backfill one master category per existing free-text category label.
    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            """
            SELECT DISTINCT s.salon_id, s.tenant_id, COALESCE(NULLIF(TRIM(s.category), ''), 'General') AS name
            FROM services s
            """
        )
    ).fetchall()
    for salon_id, tenant_id, name in rows:
        existing = conn.execute(
            sa.text(
                "SELECT id FROM service_categories WHERE salon_id = :salon_id AND name = :name"
            ),
            {"salon_id": salon_id, "name": name},
        ).fetchone()
        if existing:
            category_id = existing[0]
        else:
            category_id = conn.execute(
                sa.text(
                    """
                    INSERT INTO service_categories (id, tenant_id, salon_id, name, sort_order, is_active)
                    VALUES (gen_random_uuid(), :tenant_id, :salon_id, :name, 0, true)
                    RETURNING id
                    """
                ),
                {"tenant_id": tenant_id, "salon_id": salon_id, "name": name},
            ).scalar_one()
        conn.execute(
            sa.text(
                """
                UPDATE services
                SET category_id = :category_id
                WHERE salon_id = :salon_id
                  AND COALESCE(NULLIF(TRIM(category), ''), 'General') = :name
                """
            ),
            {"category_id": category_id, "salon_id": salon_id, "name": name},
        )


def downgrade() -> None:
    op.drop_constraint("fk_services_category_id", "services", type_="foreignkey")
    op.drop_column("services", "category_id")
    op.drop_index("uq_service_categories_salon_name", table_name="service_categories")
    op.drop_index("ix_service_categories_salon", table_name="service_categories")
    op.drop_table("service_categories")
