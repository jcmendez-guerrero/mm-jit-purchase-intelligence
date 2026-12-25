"""Manual receipts on supplier orders and the content of a registered order's key (feature 022, T099 and T102). Additive.

Revision ID: 0017
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("inbound_order_lines") as b:
        b.add_column(sa.Column("manual_qty", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("manual_at", sa.DateTime(timezone=True)))
    with op.batch_alter_table("special_orders") as b:
        b.add_column(sa.Column("idempotency_hash", sa.String(64)))


def downgrade() -> None:
    with op.batch_alter_table("special_orders") as b:
        b.drop_column("idempotency_hash")
    with op.batch_alter_table("inbound_order_lines") as b:
        b.drop_column("manual_at")
        b.drop_column("manual_qty")
