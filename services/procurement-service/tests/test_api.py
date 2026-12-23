"""T082: cost, terms and price-list endpoints."""

import io
from datetime import UTC, datetime
from decimal import Decimal

from conftest import add_product, add_supplier, auth
from db.tables import erp_supplier_links
from sqlalchemy import insert


def test_reads_need_authentication_and_writes_need_the_buyer_role(client, engine):
    assert client.get("/costs").status_code == 401
    assert client.post("/costs", json={}, headers=auth("viewer")).status_code == 403
    assert client.put("/suppliers/x/terms", json={}, headers=auth("viewer")).status_code == 403
    assert client.post("/costs/c/verify", headers=auth("viewer")).status_code == 403


def seed(engine, vat=Decimal("21")):
    with engine.begin() as c:
        sid = add_supplier(c)
        add_product(c, 10, 1, vat=vat)
    return sid


def test_net_entry_shows_the_cost_with_recargo_and_flags_the_write_case(client, engine):
    sid = seed(engine)
    with engine.begin() as c:
        c.execute(insert(erp_supplier_links).values(product_id=1, supplier_id=sid, has_cost=False, last_seen_at=datetime.now(UTC)))
    r = client.post("/costs", json={"product_id": 1, "supplier_id": sid, "amount": "100.00", "includes_recargo": False}, headers=auth("buyer"))
    assert r.status_code == 201
    body = r.json()
    assert body["cost"]["cost_with_recargo"] == "105.2000" and body["cost"]["cost_net"] == "100.0000" and body["cost"]["source"] == "manual"
    assert body["erp_link"] == "link_without_cost" and body["write_case"] == "missing_cost" and body["cost"]["status"] == "ok"


def test_entry_without_an_erp_link_keeps_the_cost_locally_and_marks_pending_link(client, engine):
    sid = seed(engine)
    r = client.post("/costs", json={"product_id": 1, "supplier_id": sid, "amount": "10", "includes_recargo": True}, headers=auth("buyer")).json()
    assert r["erp_link"] == "no_link" and r["write_case"] == "pending_link" and r["cost"]["cost_with_recargo"] == "10.0000"


def test_net_entry_with_unknown_vat_is_refused_but_a_gross_one_gets_a_warning(client, engine):
    sid = seed(engine, vat=None)
    bad = client.post("/costs", json={"product_id": 1, "supplier_id": sid, "amount": "10", "includes_recargo": False}, headers=auth("buyer"))
    assert bad.status_code == 422 and "vat_unknown" in bad.json()["detail"]
    ok = client.post("/costs", json={"product_id": 1, "supplier_id": sid, "amount": "10", "includes_recargo": True}, headers=auth("buyer"))
    assert ok.status_code == 201 and ok.json()["warnings"] == ["vat_unknown"]


def test_input_validation(client, engine):
    sid = seed(engine)
    for body in [{"product_id": 1, "supplier_id": "nope", "amount": "1", "includes_recargo": True},
                 {"product_id": 1, "supplier_id": sid, "amount": "-1", "includes_recargo": True},
                 {"product_id": 0, "supplier_id": sid, "amount": "1", "includes_recargo": True}]:
        assert client.post("/costs", json=body, headers=auth("buyer")).status_code == 422


def test_jump_blocks_then_confirm_and_verify_flow(client, engine):
    sid = seed(engine)
    mk = lambda amount: client.post("/costs", json={"product_id": 1, "supplier_id": sid, "amount": amount, "includes_recargo": True}, headers=auth("buyer")).json()  # noqa: E731
    mk("10")
    jump = mk("20")
    assert jump["warnings"] == ["abnormal_jump"] and jump["cost"]["status"] == "blocked_jump"
    issues = client.get("/costs?only_issues=true", headers=auth()).json()
    assert [c["id"] for c in issues] == [jump["cost"]["id"]]
    assert client.post(f"/costs/{jump['cost']['id']}/confirm-jump", headers=auth("buyer")).status_code == 204
    assert client.get("/costs?only_issues=true", headers=auth()).json() == []
    assert client.post(f"/costs/{jump['cost']['id']}/verify", headers=auth("buyer")).status_code == 204
    assert client.post("/costs/missing/verify", headers=auth("buyer")).status_code == 404
    assert client.get(f"/costs?product_id=1&supplier_id={sid}", headers=auth()).json()[0]["version"] == 2    # only the current version is listed
    assert client.get("/audit/verify", headers=auth()).json()["ok"] is True


def test_terms_are_versioned_and_validated(client, engine):
    sid = seed(engine)
    body = {"min_order_value": "150.00", "min_qty_for_delivery": 5, "free_delivery_threshold": "300", "delivery_charge": "9.5", "order_days": [1, 3], "delivery_schedule": "48 h"}
    assert client.put(f"/suppliers/{sid}/terms", json=body, headers=auth("buyer")).json() == {"version": 1}
    assert client.put(f"/suppliers/{sid}/terms", json={**body, "delivery_charge": "12"}, headers={**auth("buyer"), "If-Match": '"1"'}).json() == {"version": 2}
    s = client.get("/suppliers", headers=auth()).json()[0]
    assert s["terms"]["delivery_charge"] == "12.0000" and s["terms"]["order_days"] == [1, 3]
    for bad in [{**body, "order_days": [0]}, {**body, "order_days": [1, 1]}, {**body, "min_order_value": "-1"}, {**body, "free_delivery_threshold": "10"}]:
        assert client.put(f"/suppliers/{sid}/terms", json=bad, headers=auth("buyer")).status_code == 422
    assert client.put("/suppliers/unknown/terms", json=body, headers=auth("buyer")).status_code == 422


def test_price_list_upload_all_or_nothing(client, engine):
    sid = seed(engine)
    good = b"variant_id;cost;includes_recargo;pack_size;lead_time_days;min_order_qty\n10;100;no;12;3;6\n"
    r = client.post("/costs/import", data={"supplier_id": sid}, files={"file": ("lista.csv", io.BytesIO(good))}, headers=auth("buyer"))
    assert r.status_code == 200 and r.json()["applied"] == 1 and r.json()["errors"] == []
    bad = good + b"99;1;si;;;\n"
    r2 = client.post("/costs/import", data={"supplier_id": sid}, files={"file": ("lista.csv", io.BytesIO(bad))}, headers=auth("buyer")).json()
    assert r2["applied"] == 0 and r2["errors"] == [{"row": 3, "column": "variant_id", "code": "unknown_variant"}]
    assert len(client.get("/costs", headers=auth()).json()) == 1
    assert client.post("/costs/import", data={"supplier_id": sid}, files={"file": ("lista.pdf", io.BytesIO(b"x"))}, headers=auth("buyer")).status_code == 422
    assert client.post("/costs/import", data={"supplier_id": "nope"}, files={"file": ("lista.csv", io.BytesIO(good))}, headers=auth("buyer")).status_code == 422


def test_vat_is_buyer_maintained_per_product(client, engine):
    seed(engine, vat=None)
    assert client.put("/products/1/vat", json={"vat_rate": "10"}, headers=auth("viewer")).status_code == 403
    assert client.put("/products/1/vat", json={"vat_rate": "10"}, headers=auth("buyer")).json() == {"product_id": 1, "vat_rate": "10"}
    assert client.put("/products/1/vat", json={"vat_rate": "150"}, headers=auth("buyer")).status_code == 422
    assert client.put("/products/999/vat", json={"vat_rate": "10"}, headers=auth("buyer")).status_code == 404


def test_the_cost_list_carries_the_erp_link_details_and_matches_its_schema(client, engine):
    """Feature 022 (T066): reference, preferred mark and removal time come from the ERP link; the answer validates against cost_list.v1."""
    import json
    from datetime import UTC, datetime
    from pathlib import Path

    import jsonschema
    from db.tables import erp_supplier_links
    from sqlalchemy import insert

    with engine.begin() as c:
        sid = add_supplier(c)
        add_product(c, 5, 1, vat=Decimal("21"))
        add_product(c, 6, 2, vat=Decimal("21"))
        c.execute(insert(erp_supplier_links).values(product_id=1, supplier_id=sid, has_cost=True, last_seen_at=datetime(2026, 12, 20, tzinfo=UTC),
                                                    supplier_reference="REF-SYN-1", is_preferred=True))
        c.execute(insert(erp_supplier_links).values(product_id=2, supplier_id=sid, has_cost=True, last_seen_at=datetime(2026, 12, 20, tzinfo=UTC),
                                                    removed_at=datetime(2026, 12, 21, tzinfo=UTC)))
    for pid in (1, 2):
        assert client.post("/costs", json={"product_id": pid, "supplier_id": sid, "amount": "10", "includes_recargo": True}, headers=auth("buyer")).status_code == 201
    body = client.get("/costs", headers=auth()).json()
    schema = json.loads((Path(__file__).resolve().parents[3] / "packages/contracts/dto/cost_list.v1.schema.json").read_text())
    jsonschema.validate(body, schema, format_checker=jsonschema.FormatChecker())
    got = {r["product_id"]: (r["supplier_reference"], r["is_preferred"], r["link_removed_at"] is not None) for r in body}
    assert got == {1: ("REF-SYN-1", True, False), 2: (None, False, True)}


def test_links_without_a_cost_are_listed_as_missing(client, engine):
    """Feature 022 (T094, US3/AC2): an ERP link with no cost is a row with null costs; a link with a cost is not repeated."""
    import json
    from pathlib import Path

    import jsonschema
    from costs.recargo import load_table
    from costs.rules import load_rules
    from costs.siweb_import import import_supplier_rows
    from suppliers.links import list_links

    with engine.begin() as c:
        for pid in (1, 2, 3):
            add_product(c, pid + 4, pid, vat=Decimal("21"), sku=f"SYN-{pid}")
        row = {"contact_id": 9, "supplier_name": "Proveedor sint\u00e9tico", "supplier_reference": "REF-SYN-9", "lead_time_days": 4, "min_order_qty": 6}
        rows = [{**row, "product_id": 1, "purchase_cost": Decimal("10")}, {**row, "product_id": 2, "purchase_cost": None}, {**row, "product_id": 3, "purchase_cost": None}]
        import_supplier_rows(c, rows, load_rules(c), load_table(c), products_read=[1, 2, 3])
        import_supplier_rows(c, [], load_rules(c), load_table(c), products_read=[3])            # the ERP no longer lists product 3
    body = client.get("/costs", headers=auth()).json()
    schema = json.loads((Path(__file__).resolve().parents[3] / "packages/contracts/dto/cost_list.v1.schema.json").read_text())
    jsonschema.validate(body, schema, format_checker=jsonschema.FormatChecker())
    assert [(r["product_id"], r["status"]) for r in body] == [(1, "ok"), (2, "missing_cost")]
    missing = body[1]
    assert missing["cost_with_recargo"] is None and missing["id"] is None and missing["verified_at"] is None
    assert (missing["supplier_reference"], missing["lead_time_days"], missing["min_order_qty"]) == ("REF-SYN-9", 4, 6)
    sid = missing["supplier_id"]
    assert [r["product_id"] for r in client.get("/costs?only_issues=true", headers=auth()).json()] == [2]
    assert [r["product_id"] for r in client.get(f"/costs?product_id=2&supplier_id={sid}", headers=auth()).json()] == [2]
    assert client.get("/costs?product_id=2&supplier_id=other", headers=auth()).json() == []
    with engine.begin() as c:
        links = {x["sku"]: x for x in list_links(c, sid)}
    assert set(links) == {"SYN-1", "SYN-2"}
    assert (links["SYN-2"]["cost"], links["SYN-2"]["erp_link"], links["SYN-2"]["min_qty"]) == (None, "link_without_cost", 6)
