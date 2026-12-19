"""whatsapp messaging, rebooking threads, and loyalty setup

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-25 21:50:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "salon_messaging",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("salon_id", sa.Uuid(), sa.ForeignKey("salons.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("google_review_url", sa.Text(), nullable=True),
        sa.Column("reminder_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("feedback_hours", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("winback_days", sa.Integer(), nullable=False, server_default="21"),
        sa.Column("points_per_hundred", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("point_value", sa.Numeric(8, 2), nullable=False, server_default="1"),
        sa.Column("project_id", sa.String(length=80), nullable=True),
        sa.Column("api_password", sa.String(length=200), nullable=True),
        sa.Column("send_confirmation", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("send_reminder", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("send_reschedule", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("send_invoice", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("send_feedback", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("send_review", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("send_winback", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("send_birthday", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "whatsapp_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("salon_id", sa.Uuid(), sa.ForeignKey("salons.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("appointment_id", sa.Uuid(), sa.ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("invoice_id", sa.Uuid(), sa.ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("direction", sa.String(length=3), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="logged"),
        sa.Column("provider_message_id", sa.String(length=120), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_whatsapp_messages_salon_created", "whatsapp_messages", ["salon_id", "created_at"])
    op.create_index("ix_whatsapp_messages_appointment_kind", "whatsapp_messages", ["appointment_id", "kind"])
    op.create_index("ix_whatsapp_messages_provider", "whatsapp_messages", ["provider_message_id"])
    op.create_table(
        "whatsapp_threads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("salon_id", sa.Uuid(), sa.ForeignKey("salons.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("step", sa.String(length=20), nullable=False, server_default="menu"),
        sa.Column("service_id", sa.Uuid(), sa.ForeignKey("services.id", ondelete="SET NULL"), nullable=True),
        sa.Column("appointment_id", sa.Uuid(), sa.ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("salon_id", "phone", name="uq_whatsapp_threads_salon_phone"),
    )
    op.create_table(
        "webhook_events",
        sa.Column("id", sa.String(length=80), primary_key=True),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("webhook_events")
    op.drop_table("whatsapp_threads")
    op.drop_index("ix_whatsapp_messages_provider", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_appointment_kind", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_salon_created", table_name="whatsapp_messages")
    op.drop_table("whatsapp_messages")
    op.drop_table("salon_messaging")
