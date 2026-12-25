"""Feature 022: what a whole cycle has processed and when it started, for kinds that take several runs.

Both columns are null for lists read whole in one run and for runs stored before this migration.

Revision ID: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sync_runs", sa.Column("cycle_started_at", sa.DateTime(timezone=True)))
    op.add_column("sync_runs", sa.Column("cycle_processed", sa.Integer))


def downgrade() -> None:
    op.drop_column("sync_runs", "cycle_processed")
    op.drop_column("sync_runs", "cycle_started_at")
