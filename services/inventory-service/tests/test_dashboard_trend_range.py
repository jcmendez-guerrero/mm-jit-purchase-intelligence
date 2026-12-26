"""T031 (feature 006): the demand trend follows a date range (`date_from`, `date_to`) with the same validation as every other figure; the forecast is left out
when the range ends before today, because it describes the days after today. Synthetic reference dataset (TOTALS.md): SYN-001 sells 3 a day, SYN-002 1 a day.
"""

from datetime import timedelta

import pytest
from conftest import auth
from dashboard.kpis import Filters, demand_trend, variant_scope
from db.tables import demand_observations, variants
from reference_dataset import TODAY, freeze_clock, seed_reference
from sqlalchemy import insert, select


def trend(client, query):
    return client.get(f"/dashboard/demand-trend?{query}", headers=auth("viewer"))


def test_a_past_range_returns_exactly_its_days_and_no_forecast(client, engine):
    seed_reference(engine)
    body = trend(client, "date_from=2026-10-10&date_to=2026-10-19").json()
    assert body["from"] == "2026-10-10" and body["to"] == "2026-10-19"
    assert [p["day"] for p in body["series"]] == [f"2026-10-{d}" for d in range(10, 20)]
    assert sum(p["actual"] for p in body["series"]) == 10 * (3 + 1)
    assert body["estimated"] == [] and body["estimated_basis"]["reason"] == "range_in_past"


def test_without_dates_the_last_days_behave_as_before(client, engine):
    seed_reference(engine)
    body = trend(client, "days=7").json()
    assert len(body["series"]) <= 7 and body["to"] >= body["from"]


def test_a_bad_range_is_refused_like_every_other_filter(client, engine):
    seed_reference(engine)
    for q in ("date_from=2026-10-19&date_to=2026-10-10", "date_from=2026-10-10&date_to=2026-10-12", "date_from=2020-01-01&date_to=2026-10-12", "date_from=nope", "date_to=2026-13-40"):
        assert trend(client, q).status_code == 422, q


def test_three_years_are_accepted_and_one_more_day_is_refused(client, engine, monkeypatch):
    freeze_clock(monkeypatch)
    seed_reference(engine)
    for url in ("/dashboard/demand-trend?", "/dashboard/indicators?", "/dashboard/charts?", "/dashboard/drilldown?kind=demand&"):
        for days, status in ((1096, 200), (1097, 422)):
            assert client.get(f"{url}date_from={TODAY - timedelta(days=days - 1)}&date_to={TODAY}", headers=auth()).status_code == status, (url, days)


@pytest.mark.parametrize("f", [Filters(), Filters(warehouse_id=2), Filters(category="A"), Filters(supplier_id="sup-b"), Filters(family="none")])
def test_the_query_grouped_by_day_equals_the_sum_of_the_rows(engine, f):
    """More products than one block of ids, two warehouses, censored days, and products outside the scope (a service and a discontinued one)."""
    seed_reference(engine)
    extra = [{"external_id": i, "product_id": 5, "sku": f"SYN-X{i}", "is_service": i == 101, "status": "discontinued" if i == 102 else "active"} for i in range(100, 2400)]
    with engine.begin() as c:
        c.execute(insert(variants), extra)
        c.execute(insert(demand_observations), [{"variant_id": v["external_id"], "warehouse_id": 1 + v["external_id"] % 2, "day": TODAY - timedelta(days=v["external_id"] % 40), "demand_qty": v["external_id"] % 7,
                                                 "censored": v["external_id"] % 5 == 0, "lineage": "m"} for v in extra])
    with engine.connect() as c:
        scope, expected = variant_scope(c, f), {}
        for r in c.execute(select(demand_observations)).all():
            if r.variant_id in scope and TODAY - timedelta(days=30) < r.day <= TODAY and f.warehouse_id in (None, r.warehouse_id):
                day = expected.setdefault(r.day.isoformat(), [0, 0])
                day[0] += r.demand_qty
                day[1] += r.censored
        out = demand_trend(c, TODAY, 30, f)
    assert out == [{"day": d, "actual": v[0], "censored_rows": v[1], "kind": "actual_erp"} for d, v in sorted(expected.items())]
