"""Home service, split wallets, membership plans, and bill settlement.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("feature_flags", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("services", sa.Column("allow_home_service", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("services", sa.Column("home_charge", sa.Numeric(12, 2), server_default="0", nullable=False))
    op.add_column("staff_profiles", sa.Column("available_for_home", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("appointments", sa.Column("place", sa.String(10), server_default="salon", nullable=False))
    op.add_column("appointments", sa.Column("address", sa.Text(), nullable=True))
    op.add_column("appointments", sa.Column("home_charge", sa.Numeric(12, 2), server_default="0", nullable=False))
    op.add_column("customers", sa.Column("real_wallet", sa.Numeric(12, 2), server_default="0", nullable=False))
    op.add_column("customers", sa.Column("bonus_wallet", sa.Numeric(12, 2), server_default="0", nullable=False))
    op.execute("UPDATE customers SET real_wallet = COALESCE(wallet_balance, 0)")
    op.add_column("packages", sa.Column("service_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_packages_service", "packages", "services", ["service_id"], ["id"], ondelete="SET NULL")
    op.add_column("customer_packages", sa.Column("price_paid", sa.Numeric(12, 2), server_default="0", nullable=False))
    op.add_column("customer_packages", sa.Column("per_service_value", sa.Numeric(12, 2), server_default="0", nullable=False))
    op.add_column("invoices", sa.Column("settlement", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_index("ix_appointments_staff_start", "appointments", ["staff_user_id", "starts_at"])
    op.create_table(
        "membership_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("salon_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("annual_fee", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount_percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.ForeignKeyConstraint(["salon_id"], ["salons.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_membership_plans_salon", "membership_plans", ["salon_id"])
    op.create_table(
        "customer_memberships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fee", sa.Numeric(12, 2), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["membership_plans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_customer_memberships_customer", "customer_memberships", ["customer_id", "expires_at"])
    # Salons still on the old default (1 point per ₹100) move to 10 points per ₹100, each worth ₹1.
    op.execute(
        "UPDATE salon_messaging SET points_per_hundred = 10, point_value = 1 "
        "WHERE points_per_hundred = 1 AND point_value = 1"
    )


def downgrade() -> None:
    op.drop_index("ix_customer_memberships_customer", table_name="customer_memberships")
    op.drop_table("customer_memberships")
    op.drop_index("ix_membership_plans_salon", table_name="membership_plans")
    op.drop_table("membership_plans")
    op.drop_index("ix_appointments_staff_start", table_name="appointments")
    op.drop_column("invoices", "settlement")
    op.drop_column("customer_packages", "per_service_value")
    op.drop_column("customer_packages", "price_paid")
    op.drop_constraint("fk_packages_service", "packages", type_="foreignkey")
    op.drop_column("packages", "service_id")
    op.drop_column("customers", "bonus_wallet")
    op.drop_column("customers", "real_wallet")
    op.drop_column("appointments", "home_charge")
    op.drop_column("appointments", "address")
    op.drop_column("appointments", "place")
    op.drop_column("staff_profiles", "available_for_home")
    op.drop_column("services", "home_charge")
    op.drop_column("services", "allow_home_service")
    op.drop_column("tenants", "feature_flags")
