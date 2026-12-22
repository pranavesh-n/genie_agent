"""Add order_confirmations and order ETA/lifecycle columns

Revision ID: 0002_mcp_confirmations
Revises: 0001_initial_schema
Create Date: 2026-12-22
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_mcp_confirmations"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_confirmations",
        sa.Column("token_hash", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "restaurant_id",
            sa.String(length=32),
            sa.ForeignKey("restaurants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("cart_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("delivery_address_snapshot", sa.Text(), nullable=True),
        sa.Column("eta_minutes", sa.Integer(), nullable=False),
        sa.Column("requires_high_value_ack", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("total_amount >= 0", name="ck_order_conf_total_non_negative"),
        sa.CheckConstraint("eta_minutes >= 0", name="ck_order_conf_eta_non_negative"),
    )
    op.create_index("ix_order_confirmations_user_id", "order_confirmations", ["user_id"], unique=False)
    op.create_index(
        "ix_order_confirmations_restaurant_id", "order_confirmations", ["restaurant_id"], unique=False
    )
    op.create_index(
        "ix_order_confirmations_user_expires",
        "order_confirmations",
        ["user_id", "expires_at"],
        unique=False,
    )

    op.add_column(
        "orders",
        sa.Column("confirmation_token_hash", sa.String(length=64), nullable=True),
    )
    op.add_column("orders", sa.Column("eta_minutes", sa.Integer(), nullable=True))
    op.add_column(
        "orders",
        sa.Column(
            "status_updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column("orders", sa.Column("cancelled_reason", sa.Text(), nullable=True))
    op.create_unique_constraint(
        "uq_orders_confirmation_token_hash", "orders", ["confirmation_token_hash"]
    )
    op.create_foreign_key(
        "fk_orders_confirmation_token_hash",
        "orders",
        "order_confirmations",
        ["confirmation_token_hash"],
        ["token_hash"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_orders_confirmation_token_hash", "orders", type_="foreignkey")
    op.drop_constraint("uq_orders_confirmation_token_hash", "orders", type_="unique")
    op.drop_column("orders", "cancelled_reason")
    op.drop_column("orders", "status_updated_at")
    op.drop_column("orders", "eta_minutes")
    op.drop_column("orders", "confirmation_token_hash")
    op.drop_table("order_confirmations")
