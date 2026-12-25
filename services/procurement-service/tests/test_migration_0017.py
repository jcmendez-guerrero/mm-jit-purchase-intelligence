"""T099 and T102 (feature 022): migration 0017 adds the manual receipt and request hash columns, and downgrades cleanly."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

MIG = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0017_manual_receipts_idempotency.py"
spec = importlib.util.spec_from_file_location("mig0017", MIG)
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)


def _columns(eng, table):
    return {c["name"] for c in sa.inspect(eng).get_columns(table)}


def test_upgrade_keeps_existing_rows_and_downgrade_removes_the_columns():
    assert (mig.revision, mig.down_revision) == ("0017", "0016")
    eng = sa.create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(sa.text("create table inbound_order_lines (order_id text, variant_id integer, received_qty integer)"))
        c.execute(sa.text("create table special_orders (id text primary key, idempotency_key text)"))
        c.execute(sa.text("insert into inbound_order_lines values ('o', 1, 2)"))
    with eng.begin() as c, Operations.context(MigrationContext.configure(c)):
        mig.upgrade()
    with eng.begin() as c:
        assert tuple(c.execute(sa.text("select received_qty, manual_qty, manual_at from inbound_order_lines")).one()) == (2, 0, None)
    assert "idempotency_hash" in _columns(eng, "special_orders")
    with eng.begin() as c, Operations.context(MigrationContext.configure(c)):
        mig.downgrade()
    assert not {"manual_qty", "manual_at"} & _columns(eng, "inbound_order_lines") and "idempotency_hash" not in _columns(eng, "special_orders")
