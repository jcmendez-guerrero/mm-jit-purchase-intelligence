"""Feature 022: the stored result of ``python -m job check`` per kind (research R10).

``findings`` holds field names, problems and type names only, never a value read from the ERP.

Revision ID: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contract_checks",
        sa.Column("kind", sa.String(20), primary_key=True),
        sa.Column("shapes_version", sa.String(10), nullable=False),
        sa.Column("result", sa.String(16), nullable=False),         # match / differs / not_verifiable / accepted
        sa.Column("findings", sa.JSON, nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("contract_checks")
