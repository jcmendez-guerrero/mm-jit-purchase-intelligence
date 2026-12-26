"""Feature 023 (T045): alerts, review, sync problems, portfolio and the products behind a figure, searched, sorted and paged over the complete list.
The expected rows are worked out here from the plain table below, never with the service's own functions. Synthetic data only."""

import json
from datetime import timedelta
from decimal import Decimal
from itertools import product as combos

import pytest
from conftest import auth
from contract_schema import check
from db.tables import (
    ALL_WAREHOUSES,
    lot_cost_projection,
    portfolio_aggregate,
    product_segments,
    products,
    stock_lots,
    stock_movements,
    stock_snapshots,
    sync_issues,
    variants,
    warehouses,
)
from demand.provenance import SURROGATE_BASE
from reference_dataset import NOW, TODAY, freeze_clock
from sqlalchemy import insert

N = 60
LOCAL = SURROGATE_BASE + 1


def table():
    out = []
    for i in range(1, N + 1):
        n = (i * 37) % N + 1                                  # ids and SKUs in different orders, so an order by id never passes for one by SKU
        out.append({"id": i, "sku": f"SYN-{n:03d}", "name": None if i == 7 else f"Champú {(i * 13) % 50}" if i % 3 == 0 else f"pienso {i}", "family": "Perros" if i % 2 else "Gatos",
                    "abc": "ABC"[i % 3], "critical": i % 10 == 0, "supplier": "sup-a" if i % 5 < 3 else "sup-b", "available": (0, 1, 50, 2, 70)[i % 5], "in_wh1": (50, 0, 2)[i % 3] if i % 4 else None,
                    "expiry": TODAY + timedelta(days=(-5, i % 60, 300, 400)[i % 4]), "qty": 1 + i % 4, "cost": Decimal(i % 9 + 1), "vat": None if i % 12 == 0 else 21})
    return out


T = table()
BY_SKU = {r["sku"]: r for r in T}


@pytest.fixture
def seeded(engine, monkeypatch):
    freeze_clock(monkeypatch)
    with engine.begin() as c:
        c.execute(insert(warehouses).values(external_id=1, name="Almacén sintético", is_unassigned=False))
        c.execute(insert(products), [{"external_id": r["id"], "name": "P", "status": "active", "missed_syncs": 0, "clinical_critical": r["critical"], "family": r["family"], "vat_rate": r["vat"]} for r in T])
        c.execute(insert(variants), [{"external_id": r["id"], "product_id": r["id"], "sku": r["sku"], "name": r["name"], "reorder_point": 2, "is_service": False, "is_infinite_stock": False} for r in T])
        c.execute(insert(variants), [{"external_id": LOCAL, "product_id": None, "sku": "EJ-1", "name": "Local", "reorder_point": 2, "is_service": False, "is_infinite_stock": False},
                                     {"external_id": 901, "product_id": None, "sku": "SYN-SERV", "name": "Servicio", "reorder_point": 2, "is_service": True, "is_infinite_stock": False},
                                     {"external_id": 902, "product_id": None, "sku": "SYN-ILIM", "name": "Ilimitado", "reorder_point": 2, "is_service": False, "is_infinite_stock": True}])
        stock = [(r["id"], ALL_WAREHOUSES, r["available"]) for r in T] + [(r["id"], 1, r["in_wh1"]) for r in T if r["in_wh1"] is not None] + [(LOCAL, ALL_WAREHOUSES, 0), (901, ALL_WAREHOUSES, 0), (902, ALL_WAREHOUSES, 0)]
        c.execute(insert(stock_snapshots), [{"variant_id": v, "warehouse_id": w, "snapshot_date": TODAY, "on_hand": a, "available": a, "reserved": 0} for v, w, a in stock])
        c.execute(insert(stock_lots), [{"variant_id": r["id"], "warehouse_id": 1 if r["id"] % 2 else 2, "batch_number": "L", "expiry_date": r["expiry"], "quantity": r["qty"], "seen_at": NOW} for r in T])
        c.execute(insert(lot_cost_projection), [{"variant_id": r["id"], "supplier_id": r["supplier"], "lot": "L", "unit_cost": r["cost"], "source": "confirmed_order", "updated_at": NOW} for r in T])
        c.execute(insert(product_segments), [{"variant_id": r["id"], "abc": r["abc"], "xyz": "X", "pattern": "smooth", "forecast_eligible": True, "reason": "", "metrics": {"value": r["id"] % 11}, "computed_at": NOW, "run_id": "r"} for r in T])
        c.execute(insert(portfolio_aggregate), [{"variant_id": v, "origin": o, "abc": "A", "xyz": "X", "pattern": "smooth", "intermittent": False, "eligibility": "pending"} for v, o in [(r["id"], "erp") for r in T] + [(LOCAL, "local_export")]])
        c.execute(insert(stock_movements), [{"external_id": 5000 + r["id"], "created_at_utc": None if r["id"] == 5 else NOW - timedelta(hours=r["id"] * 7 % 60), "created_at_raw": f"raw-{r['id']}", "variant_id": r["id"], "warehouse_id": 1,
                                             "quantity": -(r["id"] % 6), "reason": "unmapped_reason" if r["id"] % 2 else "sale_shipment", "quarantined": True, "quarantine_codes": "unreferenced_sale"} for r in T])
        c.execute(insert(sync_issues), [{"kind": "lots" if r["id"] % 3 else "variants", "entity": "variant", "external_id": str(r["id"]), "code": "stock_mismatch" if r["id"] % 2 else "missing_stock", "variant_id": r["id"],
                                         "first_seen_at": NOW - timedelta(days=r["id"] % 9), "last_seen_at": NOW - timedelta(minutes=r["id"] * 11 % 60), "confirmed_at": NOW} for r in T])
        c.execute(insert(sync_issues).values(kind="products", entity="product", external_id="-", code="malformed_record", variant_id=None, first_seen_at=NOW, last_seen_at=NOW, confirmed_at=NOW))
    return engine


def get(client, path, role="buyer", status=200, **params):
    r = client.get(path, params=params, headers=auth(role))
    assert r.status_code == status, r.text
    return r.json()


def everything(client, path, rows, role="buyer", **params):
    """All the rows, collected page by page."""
    out, page = [], 1
    while True:
        body = get(client, path, role, page=page, page_size=25, **params)
        out += body[rows]
        if page * 25 >= body["page_info"]["total"]:
            assert len(out) == body["page_info"]["total"]
            return out, body
        page += 1


# ---- alerts --------------------------------------------------------------------------------------------------

def alerts(warehouse_id=None, category=None, family=None, supplier_id=None):
    """(sku, type, severity, expiry) worked out from the table."""
    out = []
    for r in T:
        if (family and r["family"] != family) or (supplier_id and r["supplier"] != supplier_id) or (category == "critical" and not r["critical"]) or (category in ("A", "B", "C") and r["abc"] != category):
            continue
        have = r["available"] if warehouse_id is None else r["in_wh1"]
        if have is not None and have <= 2:
            out.append((r["sku"], "stockout", "out_of_stock" if have <= 0 else "below_reorder_point", None))
        if (warehouse_id is None or r["id"] % 2) and r["expiry"] <= TODAY + timedelta(days=60):
            out.append((r["sku"], "expiry", "expired" if r["expiry"] < TODAY else "near", r["expiry"].isoformat()))
        out.append((r["sku"], "data_quality", None, None))                      # every product has a movement in review
        if r["vat"] is None:
            out.append((r["sku"], "data_quality", None, None))
    return out


def shape(items):
    return [(i["sku"], i["risk_type"], i["severity"], i["expiry_date"]) for i in items]


GRAVITY = ("out_of_stock", "below_reorder_point")


def default_order(a):
    return (("stockout", "expiry", "data_quality").index(a[1]), GRAVITY.index(a[2]) if a[1] == "stockout" else 0, a[3] or "", a[0])


@pytest.mark.parametrize("filters", [{}, {"warehouse_id": 1}, {"category": "A"}, {"category": "critical"}, {"family": "Gatos"}, {"supplier_id": "sup-b"}, {"warehouse_id": 1, "category": "B", "family": "Perros", "supplier_id": "sup-a"}])
def test_the_alerts_follow_every_panel_filter_in_the_default_order(client, seeded, filters):
    expected = sorted(alerts(**filters), key=default_order)
    items, body = everything(client, "/risk/page", "items", **filters)
    check("risk_page.v1", body)
    assert shape(items) == expected
    assert body["severities"] == {"out_of_stock": sum(a[2] == "out_of_stock" for a in expected), "imminent": 0, "below_reorder_point": sum(a[2] == "below_reorder_point" for a in expected)}
    assert body["page_info"]["sort"] is None and body["page_info"]["total_all"] == len(expected)


def test_the_stockout_card_the_severity_counts_the_figure_and_the_list_agree_for_every_filter(client, seeded):
    for wh, cat, fam, sup in combos((None, 1), (None, "A", "critical"), (None, "Gatos", "Nada"), (None, "sup-a", "sup-x")):
        f = {k: v for k, v in (("warehouse_id", wh), ("category", cat), ("family", fam), ("supplier_id", sup)) if v is not None}
        body = get(client, "/risk/page", type="stockout", page_size=200, **f)
        n = len({i["sku"] for i in body["items"]})
        assert n == body["page_info"]["total"] == sum(body["severities"].values()) == get(client, "/dashboard/summary", **f)["stockout_risk"], f
        assert n == get(client, "/dashboard/drilldown", kind="stockout_risk", page=1, **f)["page_info"]["total"], f


def test_type_severity_and_search_narrow_the_list_but_not_the_counts_by_severity(client, seeded):
    whole = get(client, "/risk/page")
    every = alerts()
    for params, keep in (({"type": "expiry"}, lambda a: a[1] == "expiry"), ({"severity": "below_reorder_point"}, lambda a: a[2] == "below_reorder_point"),
                         ({"severity": "near", "type": "stockout"}, lambda a: False), ({"q": "champu"}, lambda a: (BY_SKU[a[0]]["name"] or "").startswith("Champú")),
                         ({"q": "syn-01", "type": "stockout"}, lambda a: a[0].startswith("SYN-01") and a[1] == "stockout")):
        items, body = everything(client, "/risk/page", "items", **params)
        assert shape(items) == sorted(filter(keep, every), key=default_order), params
        assert body["severities"] == whole["severities"] and body["page_info"]["total_all"] == len(every)


def test_alerts_sort_by_gravity_name_stock_and_date_with_missing_values_last_both_ways(client, seeded):
    gravity = {"near": 1, "expired": 2, "below_reorder_point": 3, "out_of_stock": 5}
    fold = lambda s: s.lower().replace("ú", "u")  # noqa: E731
    value = {"severity": lambda a: gravity.get(a[2]), "name": lambda a: BY_SKU[a[0]]["name"] and fold(BY_SKU[a[0]]["name"]), "available": lambda a: BY_SKU[a[0]]["available"] if a[1] == "stockout" else None,
             "expiry": lambda a: a[3], "sku": lambda a: a[0]}
    for (sort, of), order in combos(value.items(), ("asc", "desc")):
        items, body = everything(client, "/risk/page", "items", sort=sort, order=order)
        got = [of(a) for a in shape(items)]
        some = [v for v in got if v is not None]
        assert got == sorted(some, reverse=order == "desc") + [None] * (len(got) - len(some)), (sort, order)
        for a, b in zip(shape(items), shape(items)[1:], strict=False):
            assert of(a) != of(b) or a[0] <= b[0], (sort, order)                 # ties by SKU ascending
        assert sorted(shape(items), key=str) == sorted(alerts(), key=str) and (body["page_info"]["sort"], body["page_info"]["order"]) == (sort, order)


def test_alerts_refuse_unknown_values_and_the_old_answer_is_unchanged(client, seeded):
    for bad in ({"type": "x"}, {"severity": "x"}, {"sort": "variant_id"}, {"order": "asc"}, {"page_size": 30}, {"q": "a"}, {"category": "Z"}, {"supplier_id": "a b"}):
        assert get(client, "/risk/page", status=422, **bad)["detail"] == "request_invalid", bad
    old = client.get("/risk", headers=auth()).json()
    assert isinstance(old, list) and {k for r in old for k in r} == {"variant_id", "risk_type", "explanation_key", "params", "sku"} and "EJ-1" in {r["sku"] for r in old}
    assert client.get("/risk/page").status_code == 401


def test_no_alert_names_an_internal_id_or_mixes_local_products_with_erp_ones(client, seeded):
    items, _ = everything(client, "/risk/page", "items")
    assert "variant_id" not in json.dumps(items) and not {"EJ-1", "SYN-SERV", "SYN-ILIM"} & {i["sku"] for i in items}


# ---- review and sync problems ----------------------------------------------------------------------------------

def test_the_review_list_is_paged_only_when_asked(client, seeded):
    old = get(client, "/review", reason="nada", sort="nada", q="x")                       # without a page nothing new applies
    check("data_quality_review.v1", old)
    assert "page_info" not in old and old["count"] == N and [i["id"] for i in old["items"]] == [5000 + r["id"] for r in T]
    items, body = everything(client, "/review", "items")
    check("data_quality_review.v1", body)
    assert items == old["items"]


def test_the_review_list_sorts_filters_and_searches_the_complete_list(client, seeded):
    of = {"sku": lambda r: r["sku"], "quantity": lambda r: -(r["id"] % 6), "reason": lambda r: "unmapped_reason" if r["id"] % 2 else "sale_shipment", "created": lambda r: None if r["id"] == 5 else -(r["id"] * 7 % 60)}
    for (sort, val), desc in combos(of.items(), (False, True)):
        some = sorted((r for r in T if val(r) is not None), key=lambda r: r["sku"])
        expected = [r["sku"] for r in sorted(some, key=val, reverse=desc)] + [r["sku"] for r in T if val(r) is None]
        assert [i["sku"] for i in everything(client, "/review", "items", sort=sort, order="desc" if desc else "asc")[0]] == expected, sort
    odd, body = everything(client, "/review", "items", reason="unmapped_reason", q="pienso")
    assert {i["sku"] for i in odd} == {r["sku"] for r in T if r["id"] % 2 and (r["name"] or "").startswith("pienso")} and body["count"] == len(odd) and body["page_info"]["total_all"] == N
    assert get(client, "/review", status=422, page=1, sort="variant_id")["detail"] == "request_invalid"


def test_the_sync_problems_are_paged_filtered_and_sorted(client, seeded):
    old = get(client, "/sync-issues", limit=200, q="x", kind="nada")
    assert "page_info" not in old and old["total"] == N + 1
    items, body = everything(client, "/sync-issues", "items")
    check("sync_issues_page.v1", body)
    assert items == old["items"]
    assert get(client, "/sync-issues", limit=10, offset=5)["items"] == old["items"][5:15]
    lots, body = everything(client, "/sync-issues", "items", kind="lots", q="champu")
    assert lots == [] and body["total"] == 0
    lots, _ = everything(client, "/sync-issues", "items", kind="lots", sort="first_seen", order="desc")
    assert [i["sku"] for i in lots] == [r["sku"] for r in sorted((r for r in T if r["id"] % 3), key=lambda r: (r["id"] % 9, r["sku"]))]
    for sort, field in (("sku", "sku"), ("kind", "kind"), ("code", "code"), ("last_seen", "last_seen_at")):
        got = [i[field] for i in everything(client, "/sync-issues", "items", sort=sort, order="desc")[0] if i[field] is not None]
        assert got == sorted(got, reverse=True), sort
    assert everything(client, "/sync-issues", "items", sort="sku", order="desc")[0][-1]["sku"] is None          # no product: last both ways
    for bad in ({"kind": "nada"}, {"sort": "external_id"}):
        assert get(client, "/sync-issues", status=422, page=1, **bad)["detail"] == "request_invalid"


# ---- portfolio --------------------------------------------------------------------------------------------------

def test_the_portfolio_group_is_paged_searched_and_never_mixes_origins(client, seeded):
    base = {"bucket": "class", "key": "AX"}
    old = get(client, "/quality/portfolio/products", limit=200, **base)
    skus = sorted(r["sku"] for r in T)
    assert old == {**base, "total": N, "skus": skus}
    got, body = everything(client, "/quality/portfolio/products", "skus", **base)
    assert got == skus and body["total"] == N
    assert everything(client, "/quality/portfolio/products", "skus", sort="sku", order="desc", **base)[0] == skus[::-1]
    assert everything(client, "/quality/portfolio/products", "skus", q="CHAMPÚ", **base)[0] == sorted(r["sku"] for r in T if (r["name"] or "").startswith("Champú"))
    assert everything(client, "/quality/portfolio/products", "skus", origin="local_export", **base)[0] == ["EJ-1"]
    assert get(client, "/quality/portfolio/products", status=422, page=1, sort="name", **base)["detail"] == "request_invalid"


# ---- products behind a figure -------------------------------------------------------------------------------------

MONEY_KINDS = [("inventory_value", {}), ("capital", {}), ("abc_xyz", {"abc": "A", "xyz": "X"}), ("expiry_band", {"band": "expired"})]


def test_the_products_behind_a_figure_are_searched_sorted_and_paged(client, seeded):
    value = {r["sku"]: r["cost"] * r["qty"] for r in T}
    old = get(client, "/dashboard/drilldown", kind="inventory_value", limit=200, q="x")
    assert "page_info" not in old and [r["sku"] for r in old["rows"]] == sorted(value, key=lambda s: (-value[s], s))
    rows, body = everything(client, "/dashboard/drilldown", "rows", kind="inventory_value")
    check("dashboard_drilldown.v1", body)
    assert rows == old["rows"] and body["sum"] == old["sum"] == f"{sum(value.values()):.2f}" and body["truncated"] is False and body["offset"] == 50
    rows, _ = everything(client, "/dashboard/drilldown", "rows", kind="inventory_value", sort="figure", order="asc", q="pienso")
    assert [r["sku"] for r in rows] == sorted((s for s in value if (BY_SKU[s]["name"] or "").startswith("pienso")), key=lambda s: (value[s], s))
    risk, _ = everything(client, "/dashboard/drilldown", "rows", kind="stockout_risk")
    assert [r["sku"] for r in risk] == sorted(a[0] for a in alerts() if a[1] == "stockout")
    assert get(client, "/dashboard/drilldown", status=422, kind="inventory_value", page=1, sort="variant_id")["detail"] == "request_invalid"


@pytest.mark.parametrize("kind,extra", MONEY_KINDS)
def test_a_role_without_cost_access_gets_no_amount_and_no_order_that_follows_one(client, seeded, kind, extra):
    seen = [r["sku"] for r in get(client, "/dashboard/drilldown", kind=kind, limit=200, **extra)["rows"]]
    assert seen != sorted(seen)                                                    # the buyer's order does follow the amount
    plain = get(client, "/dashboard/drilldown", "viewer", kind=kind, limit=200, **extra)
    rows, paged = everything(client, "/dashboard/drilldown", "rows", role="viewer", kind=kind, **extra)
    for body, got in ((plain, plain["rows"]), (paged, rows)):
        check("dashboard_drilldown.v1", body)
        assert [r["sku"] for r in got] == sorted(seen) and body["sum"] is None and {r["figure"] for r in got} == {None}
    for page in ({}, {"page": 1}):
        assert get(client, "/dashboard/drilldown", "viewer", 403, kind=kind, sort="figure", **extra, **page)["detail"] == "role_not_allowed"
        assert get(client, "/dashboard/drilldown", "buyer", kind=kind, sort="figure", **extra, **page)["rows"]
    assert get(client, "/dashboard/drilldown", "viewer", kind=kind, sort="name", page=1, **extra)["rows"]


def test_a_role_without_cost_access_still_sorts_the_figures_that_are_not_money(client, seeded):
    assert get(client, "/dashboard/drilldown", "viewer", kind="coverage", sort="figure")["kind"] == "coverage"


def test_a_page_past_the_end_is_the_last_and_a_changed_list_is_reported(client, seeded):
    first = get(client, "/risk/page", type="stockout")["page_info"]
    assert not first["changed"] and get(client, "/risk/page", type="stockout", page=99)["page_info"]["page"] == 1
    assert not get(client, "/risk/page", type="stockout", version=first["version"])["page_info"]["changed"]
    with seeded.begin() as c:
        c.execute(stock_snapshots.update().where(stock_snapshots.c.variant_id == 5).values(available=40))
    assert get(client, "/risk/page", type="stockout", version=first["version"])["page_info"]["changed"]
