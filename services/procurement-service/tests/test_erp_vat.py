"""Feature 022 (T059): the ERP's tax rate fills the product rate, never replaces the buyer's, and differences go to review."""

from decimal import Decimal

from conftest import NOW, add_product, add_supplier
from costs.directory import SqlProductDirectory, apply_erp_vat
from costs.recargo import load_table
from costs.rules import load_rules
from costs.store import NewCost, add_version, current
from db.tables import product_refs, supplier_review_items
from sqlalchemy import select

D = Decimal


def detail(vid, pid, rate):
    return {"variant_id": vid, "product_id": pid, "sku": f"SYN-{vid}", "name": "Variante sintética", "price_tax_rate": rate, "cost_tax_rate": rate}


def apply(conn, details):
    apply_erp_vat(conn, details, load_rules(conn), load_table(conn), NOW)


def items(conn, kind):
    return conn.execute(select(supplier_review_items).where(supplier_review_items.c.kind == kind, supplier_review_items.c.status == "open")).all()


def test_an_erp_rate_fills_an_empty_one(conn):
    add_product(conn, 5, 1)
    apply(conn, [detail(5, 1, "21"), detail(6, 1, "21")])                         # variant 6 arrives with its details
    assert SqlProductDirectory(conn).vat_for_product(1) == D("21")
    assert {r.vat_source for r in conn.execute(select(product_refs).where(product_refs.c.product_id == 1)).all()} == {"erp"}


def test_a_buyer_rate_is_never_replaced_and_a_difference_opens_one_item(conn):
    add_product(conn, 5, 1, vat=D("10"), sku="SYN-5")
    apply(conn, [detail(5, 1, "21")])
    apply(conn, [detail(5, 1, "21")])
    assert SqlProductDirectory(conn).vat_for_product(1) == D("10")
    found = items(conn, "vat_differs")
    assert len(found) == 1 and "SYN-5" in found[0].detail
    apply(conn, [detail(5, 1, "10")])                                              # agreeing again opens nothing new
    assert len(items(conn, "vat_differs")) == 1


def test_differing_variants_open_one_conflict_and_give_no_product_rate(conn):
    apply(conn, [detail(5, 1, "21"), detail(6, 1, "10")])
    apply(conn, [detail(5, 1, "21"), detail(6, 1, "10")])
    assert SqlProductDirectory(conn).vat_for_product(1) is None
    assert len(items(conn, "vat_conflict")) == 1


def test_clearing_the_buyer_rate_returns_to_the_erp_rate(conn):
    add_product(conn, 5, 1, vat=D("10"))
    apply(conn, [detail(5, 1, "21")])
    directory = SqlProductDirectory(conn)
    directory.set_vat(1, None)
    assert directory.vat_for_product(1) == D("21")
    directory.set_vat(1, D("4"))
    assert directory.vat_for_product(1) == D("4")


def test_a_cost_stored_without_a_rate_gets_a_new_version_when_the_rate_arrives(conn):
    add_product(conn, 5, 1)
    sid = add_supplier(conn)
    first = add_version(conn, NewCost(product_id=1, supplier_id=sid, cost_with_recargo=D("12.62"), source="siweb_product_supplier", actor="siweb-import"),
                        load_rules(conn), NOW)
    assert first.vat_rate_used is None and first.cost_net is None
    apply(conn, [detail(5, 1, "21")])
    now = current(conn, 1, sid)
    assert now.version == 2 and D(str(now.vat_rate_used)) == D("21") and now.cost_net is not None
    assert D(str(now.cost_with_recargo)) == D("12.62")
    apply(conn, [detail(5, 1, "21")])                                              # no second revision
    assert current(conn, 1, sid).version == 2


def test_an_absent_erp_rate_keeps_the_last_one(conn):
    """Feature 022 (T098, FR-013)."""
    apply(conn, [detail(5, 1, "21")])
    apply(conn, [detail(5, 1, None)])
    assert conn.execute(select(product_refs.c.erp_vat_rate)).scalar_one() == D("21")
    assert SqlProductDirectory(conn).vat_for_product(1) == D("21")
