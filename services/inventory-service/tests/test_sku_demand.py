"""Feature 023 (T013): the daily demand of one product. Synthetic reference dataset: SYN-001 sells 3 a day, SYN-002 1 a day and is censored today, SYN-004 never sells."""

import json
from datetime import timedelta

import pytest
from conftest import auth
from contract_schema import check
from reference_dataset import TODAY, freeze_clock, seed_reference


class Means:
    def daily_means(self):
        return {1: 2.5, 2: 9.0}


@pytest.fixture
def seeded(engine, monkeypatch):
    freeze_clock(monkeypatch)
    seed_reference(engine)
    return engine


def get(client, sku, query=""):
    return client.get(f"/dashboard/skus/{sku}/demand?{query}", headers=auth())


def test_the_series_of_one_product_equals_its_own_rows_and_has_no_internal_id(client, seeded):
    body = get(client, "SYN-001", "date_from=2026-10-10&date_to=2026-10-19").json()
    check("sku_demand.v1", body)
    assert body["sku"] == "SYN-001" and (body["from"], body["to"]) == ("2026-10-10", "2026-10-19")
    assert [(p["day"], p["actual"]) for p in body["series"]] == [(f"2026-10-{d}", 3) for d in range(10, 20)]
    assert body["estimated"] == [] and body["estimated_basis"]["reason"] == "range_in_past"
    assert "variant" not in json.dumps(body).replace('"variants"', "") and "external_id" not in json.dumps(body)


def test_a_censored_day_is_counted_on_its_day_only(client, seeded):
    series = {p["day"]: p["censored_rows"] for p in get(client, "SYN-002").json()["series"]}
    assert series.pop(TODAY.isoformat()) == 1 and set(series.values()) == {0}


def test_a_product_without_sales_has_an_empty_series_and_never_a_zero(client, seeded):
    body = get(client, "SYN-004").json()
    check("sku_demand.v1", body)
    assert body["series"] == []


def test_the_forecast_is_the_one_of_this_product_only(client, seeded):
    client.app.state.forecast_means = Means()
    body = get(client, "SYN-001").json()
    check("sku_demand.v1", body)
    assert body["estimated_basis"]["variants"] == 1 and len(body["estimated"]) == 28 and {p["mean"] for p in body["estimated"]} == {"2.50"}
    assert get(client, "SYN-004").json()["estimated_basis"]["reason"] == "no_forecast"


def test_an_unknown_or_malformed_sku_is_refused_like_the_product_page(client, seeded):
    r = get(client, "NOPE-1")
    assert (r.status_code, r.json()["detail"]) == (404, "sku_not_found")
    assert get(client, "bad sku;drop").status_code == 422
    assert client.get("/dashboard/skus/SYN-001/demand").status_code == 401


@pytest.mark.parametrize("days,status", [(6, 422), (7, 200), (1096, 200), (1097, 422)])
def test_the_range_follows_the_rules_of_every_filter(client, seeded, days, status):
    assert get(client, "SYN-001", f"date_from={TODAY - timedelta(days=days - 1)}&date_to={TODAY}").status_code == status
    assert get(client, "SYN-001", "days=6").status_code == 422
