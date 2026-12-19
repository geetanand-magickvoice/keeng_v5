"""Subscription plans, billing config, and per-client feature flags.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

FEATURES = [
    ("catalogue", "Catalogue", "catalogue", "Service catalogue and pricing", 10),
    ("operations", "Operations", "operations", "Appointments, customers, staff, bills, and stock", 20),
    ("business", "Business", "business", "Membership, marketing, reports, branches, and settings", 30),
    ("dashboard", "Dashboard", "dashboard", "Today at a glance", 40),
    ("services", "Catalogue desk", "catalogue", "Desk catalogue editor", 50),
    ("appointments", "Appointments", "operations", "Bookings and live calendar", 60),
    ("calendar", "Calendar", "operations", "Chair calendar", 70),
    ("customers", "Customers", "operations", "Profiles, history and notes", 80),
    ("billing", "Bills", "operations", "GST invoices and payments", 90),
    ("staff", "Staff", "operations", "Profiles, shifts and commission", 100),
    ("inventory", "Inventory", "operations", "Products and stock", 110),
    ("membership", "Membership", "business", "Memberships, packages, loyalty", 120),
    ("marketing", "Marketing", "business", "Reminders and campaigns", 130),
    ("reports", "Reports", "business", "Sales, staff and customer reports", 140),
    ("branches", "Branches", "business", "Salons and Super Admin access", 150),
    ("settings", "Settings", "business", "Team access, login invites, and password resets", 160),
    ("homeService", "Home service", "operations", "Customer home-visit requests", 170),
    ("wallet", "Wallet", "business", "Customer wallet and bonus credit", 180),
    ("loyalty", "Loyalty", "business", "Loyalty points", 190),
    ("packages", "Packages", "business", "Prepaid visit packages", 200),
]


def upgrade() -> None:
    op.create_table(
        "billing_config",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("trial_days_x", sa.Integer(), nullable=False, server_default="14"),
        sa.Column("pro_plan_amount_y", sa.Numeric(12, 2), nullable=False, server_default="4999"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_table(
        "tenant_subscriptions",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("plan", sa.String(length=20), nullable=False, server_default="free"),
        sa.Column("trial_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trial_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("prepaid", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("prepaid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("prepaid_amount", sa.Numeric(12, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "features",
        sa.Column("key", sa.String(length=40), primary_key=True),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("group_key", sa.String(length=20), nullable=False),
        sa.Column("description", sa.String(length=240), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "tenant_feature_flags",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("feature_key", sa.String(length=40), sa.ForeignKey("features.key", ondelete="CASCADE"), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_tenant_feature_flags_tenant_id", "tenant_feature_flags", ["tenant_id"])
    op.create_index(
        "uq_tenant_feature_flags_tenant_key",
        "tenant_feature_flags",
        ["tenant_id", "feature_key"],
        unique=True,
    )

    op.execute(
        sa.text(
            "INSERT INTO billing_config (id, trial_days_x, pro_plan_amount_y) VALUES (1, 14, 4999)"
        )
    )
    features = sa.table(
        "features",
        sa.column("key", sa.String),
        sa.column("label", sa.String),
        sa.column("group_key", sa.String),
        sa.column("description", sa.String),
        sa.column("sort_order", sa.Integer),
    )
    op.bulk_insert(
        features,
        [
            {
                "key": key,
                "label": label,
                "group_key": group,
                "description": desc,
                "sort_order": order,
            }
            for key, label, group, desc, order in FEATURES
        ],
    )
    op.execute(
        sa.text(
            """
            INSERT INTO tenant_subscriptions (tenant_id, plan, trial_started_at, trial_expires_at, prepaid)
            SELECT
                id,
                CASE WHEN lower(license_plan) IN ('pro', 'plus') THEN 'pro' ELSE 'free' END,
                COALESCE(created_at, NOW()),
                COALESCE(trial_ends_at, COALESCE(created_at, NOW()) + INTERVAL '14 days'),
                CASE WHEN lower(license_plan) IN ('pro', 'plus') THEN TRUE ELSE FALSE END
            FROM tenants
            """
        )
    )


def downgrade() -> None:
    op.drop_index("uq_tenant_feature_flags_tenant_key", table_name="tenant_feature_flags")
    op.drop_index("ix_tenant_feature_flags_tenant_id", table_name="tenant_feature_flags")
    op.drop_table("tenant_feature_flags")
    op.drop_table("features")
    op.drop_table("tenant_subscriptions")
    op.drop_table("billing_config")
