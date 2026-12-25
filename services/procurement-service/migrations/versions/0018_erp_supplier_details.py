"""Feature 022: supplier details and the tax rate read from the ERP.

``erp_supplier_links`` gains the supplier's reference, the preferred mark, the lead time and minimum quantity (kept while the
link has no cost) and ``removed_at`` (set when a successful read of the
product no longer lists the supplier; costs are kept). ``product_refs`` gains ``erp_vat_rate``, the last rate the ERP sent for
the variant; ``vat_source`` may now also hold ``erp``. All columns are additive and nullable or defaulted.

Revision ID: 0018
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("erp_supplier_links") as b:
        b.add_column(sa.Column("supplier_reference", sa.String(80)))
        b.add_column(sa.Column("is_preferred", sa.Boolean, nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("lead_time_days", sa.Integer))
        b.add_column(sa.Column("min_order_qty", sa.Integer))
        b.add_column(sa.Column("removed_at", sa.DateTime(timezone=True)))
    with op.batch_alter_table("product_refs") as b:
        b.add_column(sa.Column("erp_vat_rate", sa.Numeric(5, 2)))


def downgrade() -> None:
    # an ERP-filled rate was never the buyer's: it goes with the column that explains it
    op.execute("update product_refs set vat_rate = null, vat_source = null where vat_source = 'erp'")
    with op.batch_alter_table("product_refs") as b:
        b.drop_column("erp_vat_rate")
    with op.batch_alter_table("erp_supplier_links") as b:
        b.drop_column("removed_at")
        b.drop_column("min_order_qty")
        b.drop_column("lead_time_days")
        b.drop_column("is_preferred")
        b.drop_column("supplier_reference")
