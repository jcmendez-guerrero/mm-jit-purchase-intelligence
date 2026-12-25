"""product_refs.status (feature 022, T077): active or discontinued, as inventory-service reports it. Additive; existing rows are active.

Revision ID: 0016
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("product_refs") as b:
        b.add_column(sa.Column("status", sa.String(12), nullable=False, server_default="active"))


def downgrade() -> None:
    with op.batch_alter_table("product_refs") as b:
        b.drop_column("status")
