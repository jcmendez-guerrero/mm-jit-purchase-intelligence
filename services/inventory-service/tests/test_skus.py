"""MMI-13 (spec 019, research R2): `skus_of` gives no entry for a variant without a usable SKU, so callers see None, never "None" or ""."""

from db.tables import variants
from skus import skus_of
from sqlalchemy import insert


def test_only_usable_skus_are_returned_trimmed(engine):
    with engine.begin() as c:
        c.execute(insert(variants).values(external_id=1, sku=" SYN-2 "))
        c.execute(insert(variants).values(external_id=2, sku=None))
        c.execute(insert(variants).values(external_id=3, sku="  "))
    with engine.connect() as c:
        assert skus_of(c, [1, 2, 3, 4]) == {1: "SYN-2"}
        assert skus_of(c, []) == {}
