"""T092 (SC-003, plan: scale): the main dashboard operations stay under 2 seconds at about 20,000 variants.

Each variant has one costed lot; a tenth of them have 60 days of demand; two suppliers share the stock evenly. Budgets are for this in-memory database on a development machine,
so a failure means the work grew, not that the machine is slow.
"""

import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from dashboard.drilldown import drilldown
from dashboard.kpis import Filters, compute_summary, demand_summary, demand_trend, forecast_summary
from db.tables import (
    ALL_WAREHOUSES,
    demand_observations,
    lot_cost_projection,
    products,
    stock_lots,
    stock_snapshots,
    variants,
)
from sqlalchemy import insert

TODAY = date(2026, 11, 9)
NOW = datetime(2026, 11, 9, 8, tzinfo=UTC)
VARIANTS = 20_000
SELLERS = 2_000
BUDGET_SECONDS = 2.0


class Means:
    def __init__(self, m):
        self.m = m

    def daily_means(self):
        return self.m


@pytest.fixture
def big(engine):
    ids = range(1, VARIANTS + 1)
    with engine.begin() as c:
        c.execute(insert(products), [{"external_id": 1, "name": "P", "status": "active", "missed_syncs": 0, "clinical_critical": False}])
        c.execute(insert(variants), [{"external_id": i, "product_id": 1, "sku": f"SYN-{i:05d}", "name": f"V{i}", "pack_size": 1, "uom": "u", "reorder_point": 2, "price": 5} for i in ids])
        c.execute(insert(stock_lots), [{"variant_id": i, "warehouse_id": 1, "batch_number": "L", "expiry_date": TODAY + timedelta(days=30 * (i % 20)), "quantity": 5, "seen_at": NOW} for i in ids])
        c.execute(insert(lot_cost_projection), [{"variant_id": i, "supplier_id": "sup-a" if i % 2 else "sup-b", "lot": "L", "unit_cost": Decimal("2.00"), "source": "confirmed_order",
                                                 "updated_at": NOW} for i in ids])
        c.execute(insert(stock_snapshots), [{"variant_id": i, "warehouse_id": ALL_WAREHOUSES, "snapshot_date": TODAY, "on_hand": 5, "available": 5, "reserved": 0} for i in ids])
        c.execute(insert(demand_observations), [{"variant_id": i, "warehouse_id": 1, "day": TODAY - timedelta(days=d), "demand_qty": 1, "censored": False, "lineage": "m"}
                                                for i in range(1, SELLERS + 1) for d in range(60)])
    if engine.dialect.name == "postgresql":                   # after a bulk load the planner needs fresh statistics, as it gets in production from autovacuum
        with engine.begin() as c:
            c.exec_driver_sql("ANALYZE")
    return engine


def timed(engine, fn):
    t0 = time.perf_counter()
    with engine.connect() as c:
        out = fn(c)
    return out, time.perf_counter() - t0


def test_the_summary_demand_forecast_supplier_filter_and_first_drill_page_each_stay_under_two_seconds(big):
    means = Means({i: 1.0 for i in range(1, SELLERS + 1)})
    results = {
        "summary": timed(big, lambda c: compute_summary(c, TODAY)),
        "demand": timed(big, lambda c: demand_summary(c, TODAY, 60, Filters())),
        "forecast": timed(big, lambda c: forecast_summary(c, TODAY, Filters(), means)),
        "supplier": timed(big, lambda c: compute_summary(c, TODAY, Filters(supplier_id="sup-a"))),
        "drill": timed(big, lambda c: drilldown(c, "inventory_value", TODAY, Filters(), limit=50)),
    }
    slow = {k: round(t, 2) for k, (_out, t) in results.items() if t >= BUDGET_SECONDS}
    print("scale timings (s):", {k: round(t, 2) for k, (_out, t) in results.items()})        # visible with -s, to see the margin
    assert slow == {}, f"over {BUDGET_SECONDS}s: {slow}"
    # the answers are right at this size too
    assert results["summary"][0].inventory_value == Decimal("200000.00")
    assert results["demand"][0]["units"] == SELLERS * 60
    assert results["forecast"][0]["units"] == str((Decimal(SELLERS) * 28).quantize(Decimal("0.01")))
    assert results["supplier"][0].inventory_value == Decimal("100000.00")
    assert results["drill"][0]["total"] == VARIANTS and len(results["drill"][0]["rows"]) == 50


def test_the_charts_indicators_sku_page_and_exports_added_in_feature_014_stay_under_two_seconds(big):
    """T062 (feature 014, SC-007): the same 20,000-variant database; the new operations answer within the same budget."""
    from dashboard.export import ExportTooLarge, build_export, to_csv
    from dashboard.filters import FilterSet
    from dashboard.indicators import build_indicators
    from dashboard.series import CHART_KEYS, build_charts
    from dashboard.sku import sku_detail

    fs = FilterSet.parse(TODAY)
    supplier = FilterSet.parse(TODAY, supplier_id="sup-a")
    means = Means({i: 1.0 for i in range(1, SELLERS + 1)})
    results = {
        "indicators": timed(big, lambda c: build_indicators(c, TODAY, fs, means, ["buyer"], None, NOW)),
        "charts": timed(big, lambda c: build_charts(c, list(CHART_KEYS), TODAY, fs, means, True)),
        "charts_supplier": timed(big, lambda c: build_charts(c, list(CHART_KEYS), TODAY, supplier, means, True)),
        "sku": timed(big, lambda c: sku_detail(c, "SYN-00001", TODAY, means, True)),
        "export_cards": timed(big, lambda c: to_csv(build_export(c, "cards", TODAY, fs, means, now=NOW))),
        "export_chart": timed(big, lambda c: to_csv(build_export(c, "chart", TODAY, fs, means, chart="expiry_bands", now=NOW))),
    }
    print("scale timings, feature 014 (s):", {k: round(t, 2) for k, (_out, t) in results.items()})
    slow = {k: round(t, 2) for k, (_out, t) in results.items() if t >= BUDGET_SECONDS}
    assert slow == {}, f"over {BUDGET_SECONDS}s: {slow}"
    states = {c["key"]: c["state"] for c in results["charts"][0]}
    assert {k: states[k] for k in ("demand_forecast", "expiry_bands", "coverage_buckets", "capital_by_group")} == dict.fromkeys(("demand_forecast", "expiry_bands", "coverage_buckets", "capital_by_group"), "ok")
    assert states["abc_xyz"] == "no_data"                                          # this dataset has no segments: said, not drawn as zero
    with big.connect() as c, pytest.raises(ExportTooLarge):                      # the whole stock of 20,000 products is refused, never cut off
        build_export(c, "drilldown", TODAY, fs, means, drill_kind="inventory_value", now=NOW)


def test_three_years_of_days_stay_under_two_seconds(big):
    """Feature 023 (T080, SC-005): 10,000 products that each sell about once in twenty days over 1,096 days (548,000 rows), plus the 60 days above."""
    from dashboard.filters import MAX_SPAN_DAYS, FilterSet
    from dashboard.indicators import build_indicators
    from dashboard.series import build_charts

    rows = [{"variant_id": i, "warehouse_id": 2, "day": TODAY - timedelta(days=d), "demand_qty": 1, "censored": False, "lineage": "m"} for i in range(1, 10_001) for d in range(i % 20, MAX_SPAN_DAYS, 20)]
    with big.begin() as c:
        for at in range(0, len(rows), 100_000):
            c.execute(insert(demand_observations), rows[at:at + 100_000])
    if big.dialect.name == "postgresql":
        with big.begin() as c:
            c.exec_driver_sql("ANALYZE")
    fs, supplier = FilterSet.parse(TODAY, TODAY - timedelta(days=MAX_SPAN_DAYS - 1)), FilterSet.parse(TODAY, TODAY - timedelta(days=MAX_SPAN_DAYS - 1), supplier_id="sup-a")
    results = {
        "trend": timed(big, lambda c: demand_trend(c, TODAY, MAX_SPAN_DAYS, Filters())),
        "trend_one": timed(big, lambda c: demand_trend(c, TODAY, MAX_SPAN_DAYS, Filters(), {1})),
        "chart_supplier": timed(big, lambda c: build_charts(c, ["demand_forecast"], TODAY, supplier, None, True)),
        "indicators": timed(big, lambda c: build_indicators(c, TODAY, fs, None, ["buyer"], None, NOW)),
        "drill": timed(big, lambda c: drilldown(c, "demand", TODAY, Filters(), days=MAX_SPAN_DAYS)),
    }
    print("scale timings, 1,096 days (s):", {k: round(t, 2) for k, (_out, t) in results.items()})
    slow = {k: round(t, 2) for k, (_out, t) in results.items() if t >= BUDGET_SECONDS}
    assert slow == {}, f"over {BUDGET_SECONDS}s: {slow}"
    trend = results["trend"][0]
    assert len(trend) == MAX_SPAN_DAYS and sum(p["actual"] for p in trend) == len(rows) + SELLERS * 60 == int(results["drill"][0]["sum"])
    assert next(i["value"] for i in results["indicators"][0]["indicators"] if i["key"] == "demand") == str(len(rows) + SELLERS * 60)
