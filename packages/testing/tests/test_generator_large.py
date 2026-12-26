"""Feature 023 (T043): the large dataset has the sizes the scale tests need, is the same on every run and is visibly synthetic."""

import itertools
import re
from datetime import UTC, date, datetime, timedelta

import pytest
from generator.large import audit_entries, large_dataset


@pytest.fixture(scope="module")
def data():
    return large_dataset()


def test_ten_thousand_products_over_1096_days(data):
    assert len({v["sku"] for v in data.variants}) == len(data.variants) == 10_000
    days = {m["created_at"][:10] for m in data.movements}
    first, last = date.fromisoformat(min(days)), date.fromisoformat(max(days))
    assert last == date(2026, 11, 9) and (last - first).days + 1 == 1096
    assert len(days) > 900 and len(data.truth["demand"]) > 100_000                       # demand on every open day (closed on Sundays)


def test_the_catalogue_is_visibly_synthetic(data):
    assert all(re.fullmatch(r"SYN-\d{6}|0{4}\d{9}", v["sku"]) and v["name"].startswith("Variante Sintetica") for v in data.variants)
    assert all("Sintetico" in s["supplier_name"] for rows in data.suppliers.values() for s in rows)


def test_fifty_thousand_audit_entries_in_order_and_chained():
    rows = audit_entries()
    assert len(rows) == 50_000 and all(a["ts"] <= b["ts"] and b["prev_hash"] == a["hash"] for a, b in itertools.pairwise(rows))
    assert rows[-1]["ts"] - rows[0]["ts"] > timedelta(days=1090) and rows[-1]["ts"] < datetime(2026, 11, 10, tzinfo=UTC)
    assert all(r["actor"].startswith("user-synthetic-") and len(r["entity_id"]) <= 60 and len(r["action"]) <= 40 for r in rows)
    assert 0.25 < sum(r["action"] == "access.refused" for r in rows) / len(rows) < 0.35


def test_the_same_seed_gives_the_same_data_and_another_one_does_not():
    small = {"products": 200, "days": 60}
    assert large_dataset(**small).movements == large_dataset(**small).movements != large_dataset(**small, seed=1).movements
    assert audit_entries(500) == audit_entries(500) != audit_entries(500, seed=1)
