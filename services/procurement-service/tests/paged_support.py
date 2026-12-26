"""Synthetic data and helpers for the paged-list tests (feature 023, T046 and T070)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import jsonschema
from api import costs, policies, proposals, scenarios, special_orders, suppliers
from db.tables import (
    cost_write_requests,
    erp_supplier_links,
    product_refs,
    proposal_lines,
    scenario_results,
    special_order_lines,
    supplier_costs,
    supplier_order_groups,
    supplier_review_items,
    supplier_terms,
)
from db.tables import proposals as proposals_table
from db.tables import scenarios as scenarios_table
from db.tables import special_orders as orders_table
from db.tables import suppliers as suppliers_table
from fastapi.testclient import TestClient
from mmi_common.service import create_service_app
from proposal_support import Validator, h
from referencing import Registry, Resource
from sqlalchemy import insert

D = Decimal
NOW = datetime.now(UTC).replace(microsecond=0)
LOCAL = 9_000_000                                  # first id of the products loaded from local exports
WORDS = ("Champú", "arena", "Pienso", "ÁRBOL", "collar", "Ñandú")
DTO = Path(__file__).resolve().parents[3] / "packages" / "contracts" / "dto"
REG = Registry().with_resources((f"mmi/dto/{p.name}", Resource.from_contents(json.loads(p.read_text()))) for p in DTO.glob("*.schema.json"))


def check(name, body):
    schema = json.loads((DTO / f"{name}.v1.schema.json").read_text())
    jsonschema.Draft202012Validator(schema, registry=REG, format_checker=jsonschema.FormatChecker()).validate(body)
    return body


def client_for(engine):
    app = create_service_app("procurement-service", validator=Validator())
    for module in (costs, proposals, policies, scenarios, suppliers, special_orders):
        app.include_router(module.build_router(app))
    app.dependency_overrides[costs.get_engine] = lambda: engine
    return TestClient(app)


def supplier_id(i):
    return f"sup-{i:05d}"


def uid(prefix, i):
    return f"{prefix}-{i:06d}"


def seed(engine, n, n_suppliers=6):
    """``n`` products with one cost, update, proposal line, scenario line and special order each. Product 3 has no SKU, every seventh cost is missing and every
    tenth product comes from a local load, with the same name style and its own reserved id."""
    pid = lambda i: LOCAL + i if i % 10 == 0 else i  # noqa: E731
    missing = lambda i: i % 7 == 0 and i % 10 != 0  # noqa: E731
    amount = lambda i: D((i * 37) % 1000) / 8 + D("0.5")  # noqa: E731 - 9.5 against 10.5: text order would differ
    sid = lambda i: supplier_id(1 + i % min(n_suppliers, 6))  # noqa: E731
    at = lambda i: NOW - timedelta(minutes=(i * 13) % 997)  # noqa: E731
    r = range(1, n + 1)
    with engine.begin() as c:
        c.execute(insert(suppliers_table), [{
            "id": supplier_id(i), "external_contact_id": i, "name": f"{('Ágora', 'beta', 'Zeta', 'delta')[i % 4]} sintético {i}", "status": "deactivated" if i % 5 == 0 else "active",
            "classification": ("purchasing", "non_purchasing", "unclassified")[i % 3], "erp_link_state": "linked", "created_at": NOW, "updated_at": NOW} for i in range(1, n_suppliers + 1)])
        c.execute(insert(supplier_terms), [{"supplier_id": supplier_id(i), "order_days": [1], "valid_from": NOW - timedelta(days=30 - 10 * v), "changed_by": "t", "version": v,
                                            "delivery_weekdays": [], "lead_time_days": v} for i in range(1, n_suppliers + 1) if i % 2 for v in (1, 2, 4)])      # version 4 has not started
        c.execute(insert(product_refs), [{"variant_id": pid(i), "product_id": pid(i), "sku": None if i == 3 else f"SYN-{(i * 7919) % 100003:06d}", "name": f"{WORDS[i % 6]} {i}"} for i in r])
        c.execute(insert(supplier_costs), [{
            "id": uid("cost", i), "product_id": pid(i), "supplier_id": sid(i), "variant_id": pid(i) if i % 4 == 0 else None, "version": 1, "cost_net": amount(i), "cost_with_recargo": amount(i),
            "entered_includes_recargo": True, "source": "inventory_export" if i % 10 == 0 else "manual" if i % 3 == 0 else "siweb_product_supplier",
            "verified_at": at(i) - timedelta(days=400 if i % 11 == 0 else 0), "created_at": NOW, "created_by": "t", "jump_flag": i % 13 == 0} for i in r if not missing(i)])
        c.execute(insert(erp_supplier_links), [{"product_id": pid(i), "supplier_id": sid(i), "has_cost": not missing(i), "last_seen_at": NOW} for i in r if i % 10])
        c.execute(insert(cost_write_requests), [{
            "id": uid("write", i), "cost_id": uid("cost", i), "product_id": pid(i), "supplier_id": sid(i), "trigger": "buyer_entry", "proposed_value": amount(i),
            "status": "pending_link" if i % 10 == 0 else "failed" if i % 4 == 0 else "pending_review", "requested_by": "t", "idempotency_key": str(i), "created_at": at(i), "updated_at": NOW,
            "median_lot_refs": []} for i in r])
        c.execute(insert(supplier_review_items), [{
            "id": uid("item", i), "kind": ("link_no_match", "possible_duplicate", "vat_conflict")[i % 3], "supplier_id": sid(i) if i % 2 else None, "detail": f"Producto SYN-{i}",
            "status": "resolved" if i % 9 == 0 else "open", "created_at": at(i)} for i in r])
        c.execute(insert(proposals_table), [{"id": "prop", "week": "2026-W45", "status": "draft", "created_by": "user-buyer", "last_edited_by": "user-buyer", "version": 1, "inputs_hash": "x" * 64,
                                             "rule_versions": {}, "solver_status": "optimal", "flags": {"notes": ["no_eligible_supplier:1"]}, "created_at": NOW, "updated_at": NOW}])
        c.execute(insert(proposal_lines), [{
            "id": uid("line", i), "proposal_id": "prop", "variant_id": pid(i), "product_id": pid(i), "supplier_id": sid(i), "qty": 1 + i % 23, "unit_cost_with_recargo": amount(i),
            "line_total": amount(i) * (1 + i % 23), "forecast_or_policy": "minmax", "safety_stock": 1, "constraints_applied": [], "risk": ("low", "medium", "high")[i % 3], "confidence": "high",
            "explanation": {}, "alternatives_compared": [], "manual_override": i % 5 == 0} for i in r])
        c.execute(insert(supplier_order_groups), [{
            "proposal_id": "prop", "supplier_id": supplier_id(k), "subtotal": D("10"), "discount": D(0), "delivery_charge": D(0), "total_cost": D("10"), "minimum_status": "met",
            "free_delivery": False, "shortfall_options": []} for k in range(1, 4)])
        c.execute(insert(scenarios_table), [{"id": "scen", "name": "Sintético", "parameters": {}, "status": "ready", "input_versions": {}, "idempotency_key": "k", "created_by": "t",
                                             "created_at": NOW, "summary": {"delta_total": "1.00"}}])
        for k in range(1, min(n_suppliers, 6) + 1):
            c.execute(insert(scenario_results).values(scenario_id="scen", supplier_id=supplier_id(k), order_total=D("10"), subtotal=D("10"), delivery_charge=D(0), discount=D(0),
                                                      free_delivery=False, binding_constraints=[], lines=[
                {"variant_id": pid(i), "qty": 1 + i % 23, "unit_cost": str(amount(i)), "line_total": str(amount(i) * (1 + i % 23)), "clinical_critical": False} for i in r if sid(i) == supplier_id(k)]))
        c.execute(insert(orders_table), [{
            "id": uid("order", i), "version": 1, "registered_by": "shop-1", "registered_at": at(i), "date_needed": None if i % 4 == 0 else date(2026, 1, 1) + timedelta(days=i % 50),
            "customer_ref": i, "customer_name": f"Cliente Bloqueado {i}" if i % 3 == 0 else f"Cliente Abierto {i}", "customer_state": "blocked" if i % 3 == 0 else "active",
            "updated_by": "t", "updated_at": NOW, "closed_at": NOW if i % 3 == 0 else None} for i in r])
        c.execute(insert(special_order_lines), [{
            "id": uid("ol", i), "order_id": uid("order", i), "variant_id": pid(i), "description": None, "qty": 1, "state": "handed_over" if i % 3 == 0 else ("pending", "received")[i % 2],
            "ordered_qty": 0, "received_qty": 0, "handed_over_qty": 0, "flags": [], "state_changed_by": "t", "state_changed_at": NOW} for i in r])
    if engine.dialect.name == "postgresql":       # as inventory does: an autovacuum during the load counts no rows, and the plans stay slow until the next one
        with engine.begin() as c:
            c.exec_driver_sql("ANALYZE")


def walk(client, path, key="items", role="viewer", **params):
    """Every row of a list, page by page, with the information of the last page."""
    rows, page, info = [], 1, None
    while info is None or len(rows) < info["total"]:
        r = client.get(path, params={"page": page, "page_size": 50, **params}, headers=h(role))
        assert r.status_code == 200, r.text
        info = r.json()["page_info"]
        assert info["page"] == page and r.json()[key], (path, page)
        rows += r.json()[key]
        page += 1
        if info["total"] == 0:
            break
    return rows, info
