"""Feature 022 (T061): migration 0015 adds the ERP supplier details and the ERP tax rate, and downgrades cleanly."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from db.tables import erp_supplier_links, product_refs

MIG = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0015_erp_supplier_details.py"
spec = importlib.util.spec_from_file_location("mig0015", MIG)
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)


def cols(eng, table):
    return {c["name"] for c in sa.inspect(eng).get_columns(table)}


def test_revision_chain_continues_after_0014():
    assert (mig.revision, mig.down_revision) == ("0015", "0014")


def test_the_model_matches_the_migration():
    assert {"supplier_reference", "is_preferred", "removed_at", "lead_time_days", "min_order_qty"} <= set(erp_supplier_links.c.keys())
    assert "erp_vat_rate" in product_refs.c


def test_upgrade_keeps_rows_and_downgrade_drops_only_erp_rates():
    eng = sa.create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(sa.text("create table erp_supplier_links (product_id integer, supplier_id varchar(36), has_cost boolean not null, last_seen_at timestamp not null,"
                          " primary key (product_id, supplier_id))"))
        c.execute(sa.text("create table product_refs (variant_id integer primary key, product_id integer not null, vat_rate numeric(5,2), vat_source varchar(20))"))
        c.execute(sa.text("insert into erp_supplier_links values (1, 's', 1, '2026-12-01')"))
        c.execute(sa.text("insert into product_refs values (5, 1, 10, 'buyer')"))
    with eng.begin() as c, Operations.context(MigrationContext.configure(c)):
        mig.upgrade()
    assert {"supplier_reference", "is_preferred", "removed_at", "lead_time_days", "min_order_qty"} <= cols(eng, "erp_supplier_links") and "erp_vat_rate" in cols(eng, "product_refs")
    with eng.begin() as c:
        assert c.execute(sa.text("select is_preferred from erp_supplier_links")).scalar_one() in (0, False)
        c.execute(sa.text("insert into product_refs (variant_id, product_id, vat_rate, vat_source, erp_vat_rate) values (6, 2, 21, 'erp', 21)"))
    with eng.begin() as c, Operations.context(MigrationContext.configure(c)):
        mig.downgrade()
    assert "erp_vat_rate" not in cols(eng, "product_refs") and "removed_at" not in cols(eng, "erp_supplier_links")
    with eng.begin() as c:
        rows = {r.variant_id: (r.vat_rate, r.vat_source) for r in c.execute(sa.text("select variant_id, vat_rate, vat_source from product_refs")).all()}
    assert rows[5][1] == "buyer" and rows[6] == (None, None)
