"""T007 (feature 022): migration 0015 adds the special-order tables, proposal_lines.special_order_qty and proposals.edited_by, and downgrades cleanly."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from db.tables import proposal_lines, proposals, special_order_allocations, special_order_lines, special_orders

MIG = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0015_special_orders.py"
spec = importlib.util.spec_from_file_location("mig0015", MIG)
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)

TABLES = ("special_orders", "special_order_lines", "special_order_allocations")


def _base(eng):
    with eng.begin() as c:
        c.execute(sa.text("create table proposals (id varchar(36) primary key, status varchar(12) not null)"))
        c.execute(sa.text("create table proposal_lines (id varchar(36) primary key, proposal_id varchar(36) not null, qty integer not null)"))
        c.execute(sa.text("insert into proposals values ('p1', 'draft')"))
        c.execute(sa.text("insert into proposal_lines values ('l1', 'p1', 3)"))


def _cols(eng, table):
    return {c["name"]: c for c in sa.inspect(eng).get_columns(table)}


def test_revision_chain_continues_after_0014():
    assert (mig.revision, mig.down_revision) == ("0015", "0014")


def test_upgrade_adds_tables_and_columns_with_defaults_for_existing_rows():
    eng = sa.create_engine("sqlite://")
    _base(eng)
    with eng.begin() as c, Operations.context(MigrationContext.configure(c)):
        mig.upgrade()
    names = set(sa.inspect(eng).get_table_names())
    assert set(TABLES) <= names
    assert {"customer_ref", "customer_name", "customer_state", "blocked_at", "closed_at", "version"} <= set(_cols(eng, "special_orders"))
    assert {"variant_id", "description", "qty", "state", "ordered_qty", "received_qty", "handed_over_qty", "flags"} <= set(_cols(eng, "special_order_lines"))
    assert {"line_id", "proposal_id", "variant_id", "qty", "inbound_order_id"} <= set(_cols(eng, "special_order_allocations"))
    with eng.begin() as c:
        assert c.execute(sa.text("select special_order_qty from proposal_lines")).scalar() == 0
        assert c.execute(sa.text("select edited_by from proposals")).scalar() == "[]"
    with eng.begin() as c, Operations.context(MigrationContext.configure(c)):
        mig.downgrade()
    assert not set(TABLES) & set(sa.inspect(eng).get_table_names())
    assert "special_order_qty" not in _cols(eng, "proposal_lines") and "edited_by" not in _cols(eng, "proposals")


def test_the_model_matches_the_data_model():
    assert special_orders.c.customer_name.type.length == 120 and special_orders.c.customer_ref.nullable
    assert special_order_lines.c.description.type.length == 120 and special_order_lines.c.variant_id.nullable
    assert len(max(("pending_link", "in_proposal", "handed_over", "cancelled"), key=len)) <= special_order_lines.c.state.type.length
    assert {c.name for c in special_order_allocations.primary_key} == {"line_id", "proposal_id"}
    assert "special_order_qty" in proposal_lines.c and "edited_by" in proposals.c
