"""Feature 022: when the data held for each collected item was announced, so a late event never replaces newer data.

One row per item (kinds: supplier_costs (by product), tax_rates (by variant)). Empty after the migration: the first event of each item is applied.

Revision ID: 0019
"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sync_applied",
        sa.Column("kind", sa.String(20), primary_key=True),
        sa.Column("external_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("announced_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("sync_applied")
