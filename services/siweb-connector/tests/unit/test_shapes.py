"""Feature 022 (T067, research R9): a field changed in every row of a block is drift; a few bad rows are bad records."""

from contract.shapes import BLOCK, judge


def mv(i, **over):
    row = {"id": i, "created_at": "2026-12-01T10:00:00Z", "variant_id": 1, "quantity": -1, "reason": "sale_shipment"}
    row.update(over)
    return {k: v for k, v in row.items() if v is not ...}


def test_a_field_absent_in_every_row_of_a_block_is_drift():
    v = judge("movements", [[mv(i, reason=...) for i in range(BLOCK)]])
    assert v.drift == ["missing:reason"]


def test_a_field_of_the_wrong_type_in_every_row_of_a_block_is_drift():
    v = judge("movements", [[mv(i, quantity="tres") for i in range(BLOCK + 5)]])
    assert v.drift == ["type:quantity"]


def test_a_problem_in_some_rows_is_a_bad_record_not_drift():
    page = [mv(i) for i in range(BLOCK)] + [mv(100 + i, reason=...) for i in range(5)]
    v = judge("movements", [page])
    assert v.drift == [] and v.bad == list(range(BLOCK, BLOCK + 5))


def test_rows_with_different_problems_are_not_drift():
    v = judge("movements", [[mv(i, reason=...) if i % 2 else mv(i, quantity=None) for i in range(BLOCK)]])
    assert v.drift == [] and len(v.bad) == BLOCK


def test_a_last_block_under_20_is_only_bad_records():
    v = judge("movements", [[mv(i) for i in range(BLOCK)], [mv(100 + i, reason=...) for i in range(BLOCK - 1)]])
    assert v.drift == [] and len(v.bad) == BLOCK - 1


def test_short_pages_are_joined_into_one_block():
    v = judge("movements", [[mv(5 * p + i, reason=...) for i in range(5)] for p in range(4)])
    assert v.drift == ["missing:reason"]


def test_a_complete_list_without_a_usable_row_is_drift_at_any_size():
    assert judge("warehouses", [[{"id": 1}]], complete=True).drift == ["missing:name"]
    assert judge("warehouses", [[]], complete=True).drift == ["no_rows"]
    assert judge("warehouses", [[{"id": 1}]]).drift == []                     # an unfinished list is not judged as a whole
    assert judge("warehouses", [[{"id": 1}, {"id": 2, "name": "Almacén"}]], complete=True).drift == []


def test_an_unknown_extra_field_is_ignored_and_a_required_nullable_field_may_be_null():
    variant = {"id": 1, "product_id": 1, "sku": None, "total_on_hand": None, "is_infinite_stock": False, "new_field": "x"}
    v = judge("variants", [[variant] * BLOCK])
    assert v.drift == [] and v.bad == []
