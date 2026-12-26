"""Feature 023: read movements from the start once. Versions before feature 022 could store a position without the movements.

Movements already stored are not duplicated: they are recognised by their identifier.

Revision ID: 0004
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM sync_checkpoints WHERE kind = 'movements'")


def downgrade() -> None:
    pass                                    # the position is stored again by the next collection
