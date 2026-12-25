"""T093 (feature 022): two people changing the same draft at once never lose units nor block each other. SQLite has no row locks, so this needs PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from time import sleep

import pytest
from approvals.workflow import decide, submit
from db.tables import inbound_order_lines, proposals, special_order_lines
from mmi_common.auth import Principal
from orders.confirm import ConfirmLine, confirm_order
from orders.reconcile import Receipt, reconcile_receipts
from proposal_support import generate, h
from proposals.edit import ConcurrencyError, LineConflictError, edit_line
from special_orders import SpecialOrderError
from special_orders.orders import NewLine, create_order, edit_order
from special_orders.states import mark_received
from sqlalchemy import insert, select
from test_orders import Blob
from test_special_order_draft import _line, _order, _setup

pytestmark = pytest.mark.skipif(not os.environ.get("MMI_TEST_DATABASE_URL"), reason="needs a real PostgreSQL (MMI_TEST_DATABASE_URL)")
NOW = datetime.now(UTC)


def _overlap(engine, first, second):
    """Runs ``second`` in its own transaction while ``first`` is done but not committed."""
    def other():
        with engine.begin() as conn:
            return second(conn)

    with ThreadPoolExecutor(1) as pool:
        with engine.begin() as conn:
            first(conn)
            running = pool.submit(other)
            sleep(0.5)
            assert not running.done()                  # it waits for the first one
        return running.result(timeout=20)


def _draft(api, engine):
    c, sid = api
    _setup(engine, sid)
    return c, generate(c)


def test_two_orders_changed_at_once_both_keep_their_units(api, engine):
    c, pid = _draft(api, engine)
    a, b = _order(c, ("SYN-1", 1)), _order(c, ("SYN-1", 1))
    change = lambda o, qty: lambda conn: edit_order(conn, o["id"], "user-shop", 1, {o["lines"][0]["id"]: qty}, now=NOW)  # noqa: E731
    _overlap(engine, change(a, 20), change(b, 30))
    assert _line(engine, pid, 1).special_order_qty == 50


def test_an_order_and_a_line_edit_at_once_never_overwrite_each_other(api, engine):
    _c, pid = _draft(api, engine)
    with suppress(LineConflictError):
        _overlap(engine, lambda conn: create_order(conn, "user-shop", [NewLine(20, "SYN-1")], now=NOW),
                 lambda conn: edit_line(conn, pid, 1, 1, "user-buyer", qty=12, now=NOW))
        raise AssertionError("the edit was based on a version that no longer exists")
    line = _line(engine, pid, 1)
    assert (line.qty, line.special_order_qty) == (30, 20)


def test_a_line_edit_first_then_an_order_adds_its_units(api, engine):
    _c, pid = _draft(api, engine)
    _overlap(engine, lambda conn: edit_line(conn, pid, 1, 1, "user-buyer", qty=18, now=NOW),
             lambda conn: create_order(conn, "user-shop", [NewLine(6, "SYN-1")], now=NOW))
    line = _line(engine, pid, 1)
    with engine.connect() as conn:
        assert conn.execute(select(proposals.c.version).where(proposals.c.id == pid)).scalar_one() == 3
    assert (line.qty, line.special_order_qty) == (24, 6)


def test_an_order_being_saved_and_one_being_changed_do_not_block_each_other(api, engine):
    """Every order operation takes the draft before the audit chain, so neither waits for what the other holds."""
    c, pid = _draft(api, engine)
    a = _order(c, ("SYN-1", 1))
    _overlap(engine, lambda conn: create_order(conn, "user-shop", [NewLine(5, "SYN-1")], now=NOW),
             lambda conn: edit_order(conn, a["id"], "user-shop", 1, {a["lines"][0]["id"]: 7}, now=NOW))
    assert _line(engine, pid, 1).special_order_qty == 12


def test_an_order_cannot_be_lowered_while_its_purchase_is_being_approved(api, engine):
    c, pid = _draft(api, engine)
    a = _order(c, ("SYN-1", 10))
    assert c.post(f"/proposals/{pid}/submit", headers=h("buyer")).status_code == 200
    with engine.connect() as conn:
        version = conn.execute(select(proposals.c.version).where(proposals.c.id == pid)).scalar_one()
    approver = Principal("user-approver", frozenset({"approver"}), NOW - timedelta(minutes=1))
    with pytest.raises(SpecialOrderError, match="special_order_line_locked"):
        _overlap(engine, lambda conn: decide(conn, pid, approver, version, now=NOW),
                 lambda conn: edit_order(conn, a["id"], "user-shop", 1, {a["lines"][0]["id"]: 4}, now=NOW))


def test_a_manual_and_a_matched_receipt_at_once_count_every_unit_once(api, engine, tmp_path):
    """T099: the movement waits for the person, then confirms the units marked by hand and receives only the rest."""
    c, pid = _draft(api, engine)
    a = _order(c, ("SYN-1", 5))
    line_id = a["lines"][0]["id"]
    assert c.post(f"/proposals/{pid}/submit", headers=h("buyer")).status_code == 200
    with engine.begin() as conn:
        version = conn.execute(select(proposals.c.version).where(proposals.c.id == pid)).scalar_one()
        decide(conn, pid, Principal("user-approver", frozenset({"approver"}), NOW - timedelta(minutes=1)), version, now=NOW)
        confirm_order(conn, pid, _line(engine, pid, 1).supplier_id, [ConfirmLine(1, 5, Decimal("1.00"))], "user-buyer", Blob(tmp_path), NOW)
    _overlap(engine, lambda conn: mark_received(conn, a["id"], line_id, 2, "user-shop", NOW), lambda conn: reconcile_receipts(conn, [Receipt(100, 1, 4)], NOW))
    with engine.connect() as conn:
        assert conn.execute(select(special_order_lines.c.received_qty).where(special_order_lines.c.id == line_id)).scalar_one() == 4
        assert conn.execute(select(inbound_order_lines.c.received_qty, inbound_order_lines.c.manual_qty)).one() == (4, 0)


class _Users:
    def active_approvers(self):
        return {"user-approver"}


def test_a_draft_changed_while_it_is_submitted_is_not_submitted_unseen(api, engine):
    """T107: the version the buyer saw no longer exists when the order is saved."""
    _c, pid = _draft(api, engine)
    with pytest.raises(ConcurrencyError):
        _overlap(engine, lambda conn: create_order(conn, "user-shop", [NewLine(20, "SYN-1")], now=NOW),
                 lambda conn: submit(conn, pid, "user-buyer", 1, _Users(), NOW))
    with engine.connect() as conn:
        assert conn.execute(select(proposals.c.status).where(proposals.c.id == pid)).scalar_one() == "draft"


@pytest.mark.parametrize("change", [lambda conn, pid: edit_line(conn, pid, 1, 1, "user-buyer", qty=18, now=NOW),
                                    lambda conn, pid: submit(conn, pid, "user-buyer", 1, _Users(), NOW)], ids=["edit", "submit"])
def test_a_proposal_change_takes_the_same_locks_as_an_order_change(api, engine, change):
    """T107: with another live proposal, locking only its own and then the rest could end in a deadlock."""
    _c, pid = _draft(api, engine)
    with engine.begin() as conn:
        row = dict(conn.execute(select(proposals).where(proposals.c.id == pid)).one()._mapping)
        conn.execute(insert(proposals).values(**{**row, "id": "other-week", "week": "2026-W01", "status": "exported"}))
    _overlap(engine, lambda conn: conn.execute(select(proposals.c.id).where(proposals.c.id == "other-week").with_for_update()).all(), lambda conn: change(conn, pid))
