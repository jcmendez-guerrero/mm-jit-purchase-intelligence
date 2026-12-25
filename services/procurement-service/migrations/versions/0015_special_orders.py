"""Special orders (feature 022): three tables, proposal_lines.special_order_qty and proposals.edited_by.

All additive. Existing proposal lines get 0 special units and existing proposals an empty editors list; the downgrade drops them.

Revision ID: 0015
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("proposals") as b:
        b.add_column(sa.Column("edited_by", sa.JSON(), nullable=False, server_default="[]"))
    with op.batch_alter_table("proposal_lines") as b:
        b.add_column(sa.Column("special_order_qty", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "special_orders",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("registered_by", sa.String(120), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("date_needed", sa.Date()),
        sa.Column("customer_ref", sa.Integer()),
        sa.Column("customer_name", sa.String(120)),
        sa.Column("customer_state", sa.String(12), nullable=False),
        sa.Column("blocked_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("idempotency_key", sa.String(80), unique=True),
        sa.Column("updated_by", sa.String(120), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_special_orders_customer_ref", "special_orders", ["customer_ref"])
    op.create_index("ix_special_orders_closed_at", "special_orders", ["closed_at"])
    op.create_index("ix_special_orders_customer_state", "special_orders", ["customer_state"])
    op.create_table(
        "special_order_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("order_id", sa.String(36), sa.ForeignKey("special_orders.id"), nullable=False),
        sa.Column("variant_id", sa.Integer()),
        sa.Column("description", sa.String(120)),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(14), nullable=False),
        sa.Column("ordered_qty", sa.Integer(), nullable=False),
        sa.Column("received_qty", sa.Integer(), nullable=False),
        sa.Column("handed_over_qty", sa.Integer(), nullable=False),
        sa.Column("flags", sa.JSON(), nullable=False),
        sa.Column("state_changed_by", sa.String(120), nullable=False),
        sa.Column("state_changed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_special_order_lines_order_id", "special_order_lines", ["order_id"])
    op.create_index("ix_special_order_lines_variant_id", "special_order_lines", ["variant_id"])
    op.create_table(
        "special_order_allocations",
        sa.Column("line_id", sa.String(36), sa.ForeignKey("special_order_lines.id"), primary_key=True),
        sa.Column("proposal_id", sa.String(36), primary_key=True),
        sa.Column("variant_id", sa.Integer(), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("inbound_order_id", sa.String(36)),
    )


def downgrade() -> None:
    op.drop_table("special_order_allocations")
    op.drop_index("ix_special_order_lines_variant_id", "special_order_lines")
    op.drop_index("ix_special_order_lines_order_id", "special_order_lines")
    op.drop_table("special_order_lines")
    op.drop_index("ix_special_orders_customer_state", "special_orders")
    op.drop_index("ix_special_orders_closed_at", "special_orders")
    op.drop_index("ix_special_orders_customer_ref", "special_orders")
    op.drop_table("special_orders")
    with op.batch_alter_table("proposal_lines") as b:
        b.drop_column("special_order_qty")
    with op.batch_alter_table("proposals") as b:
        b.drop_column("edited_by")
