"""Feature 022: whether a variant is still sold, its purchase tax rate, and room for any movement type.

Existing variants start as active; the next complete list of the ERP corrects the others.

Revision ID: 0014
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("variants", sa.Column("status", sa.String(12), nullable=False, server_default="active"))
    op.add_column("variants", sa.Column("missed_syncs", sa.Integer, nullable=False, server_default="0"))
    op.add_column("variants", sa.Column("erp_cost_vat_rate", sa.Numeric(5, 2)))
    op.alter_column("stock_movements", "movement_type", type_=sa.String(40), existing_type=sa.String(10), existing_nullable=True)


def downgrade() -> None:
    op.alter_column("stock_movements", "movement_type", type_=sa.String(10), existing_type=sa.String(40), existing_nullable=True,
                    postgresql_using="left(movement_type, 10)")
    op.drop_column("variants", "erp_cost_vat_rate")
    op.drop_column("variants", "missed_syncs")
    op.drop_column("variants", "status")
