"""T077 (feature 022): migration 0016 adds product_refs.status, active for existing rows, and downgrades cleanly."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

MIG = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0016_product_status.py"
spec = importlib.util.spec_from_file_location("mig0016", MIG)
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)


def test_upgrade_marks_existing_products_active_and_downgrade_removes_the_column():
    assert (mig.revision, mig.down_revision) == ("0016", "0015")
    eng = sa.create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(sa.text("create table product_refs (variant_id integer primary key, product_id integer not null)"))
        c.execute(sa.text("insert into product_refs values (1, 10)"))
    with eng.begin() as c, Operations.context(MigrationContext.configure(c)):
        mig.upgrade()
    with eng.begin() as c:
        assert c.execute(sa.text("select status from product_refs")).scalar() == "active"
    with eng.begin() as c, Operations.context(MigrationContext.configure(c)):
        mig.downgrade()
    assert "status" not in {c["name"] for c in sa.inspect(eng).get_columns("product_refs")}
