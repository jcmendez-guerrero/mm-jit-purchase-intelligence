"""documented ERP fields, sync status and sync issues (feature 022).

Additive except ``stock_movements.reference_id``, which becomes text (the ERP sends document identifiers as text).
The downgrade turns it back into a number and EMPTIES every identifier that is not numeric: those values are lost.

Revision ID: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("product_type", sa.String(40), nullable=True))
    op.add_column("products", sa.Column("unit_of_measure", sa.String(20), nullable=True))
    op.add_column("products", sa.Column("brand", sa.String(120), nullable=True))
    op.add_column("variants", sa.Column("is_infinite_stock", sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("variants", sa.Column("erp_vat_rate", sa.Numeric(5, 2), nullable=True))
    op.add_column("stock_snapshots", sa.Column("allocated", sa.Integer, nullable=True))
    op.alter_column("stock_movements", "reference_id", type_=sa.String(60), existing_type=sa.BigInteger, postgresql_using="reference_id::text")
    op.create_table(
        "sync_status",
        sa.Column("kind", sa.String(20), primary_key=True),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(40)),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("cycle_started_at", sa.DateTime(timezone=True)),
        sa.Column("processed", sa.Integer),
        sa.Column("expected", sa.Integer),
        sa.Column("stored", sa.Integer, nullable=False, server_default="0"),
        sa.Column("known", sa.Integer, nullable=False, server_default="0"),
        sa.Column("in_review", sa.Integer, nullable=False, server_default="0"),
        sa.Column("first_load_done", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "sync_issues",
        sa.Column("kind", sa.String(20), primary_key=True),
        sa.Column("entity", sa.String(20), primary_key=True),
        sa.Column("external_id", sa.String(40), primary_key=True),
        sa.Column("code", sa.String(40), primary_key=True),
        sa.Column("variant_id", sa.Integer),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_sync_issues_open", "sync_issues", ["resolved_at", "confirmed_at"])


def downgrade() -> None:
    op.drop_index("ix_sync_issues_open", table_name="sync_issues")
    op.drop_table("sync_issues")
    op.drop_table("sync_status")
    op.execute("UPDATE stock_movements SET reference_id = NULL WHERE reference_id !~ '^[0-9]{1,18}$'")   # non-numeric identifiers are lost
    op.alter_column("stock_movements", "reference_id", type_=sa.BigInteger, existing_type=sa.String(60), postgresql_using="reference_id::bigint")
    op.drop_column("stock_snapshots", "allocated")
    op.drop_column("variants", "erp_vat_rate")
    op.drop_column("variants", "is_infinite_stock")
    op.drop_column("products", "brand")
    op.drop_column("products", "unit_of_measure")
    op.drop_column("products", "product_type")
