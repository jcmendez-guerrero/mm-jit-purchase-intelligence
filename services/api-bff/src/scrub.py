"""People and the browser use the SKU; the ERP variant id stays between services (project rule 5, feature 014 FR-008a).

Pure transport filters: they remove keys at any depth from a JSON value and do nothing else.
"""

from __future__ import annotations

from typing import Any


def without_variant_ids(value: Any, keys: tuple[str, ...] = ("variant_id",)) -> Any:
    if isinstance(value, dict):
        return {k: without_variant_ids(v, keys) for k, v in value.items() if k not in keys}
    if isinstance(value, list):
        return [without_variant_ids(v, keys) for v in value]
    return value


def without_erp_ids(value: Any) -> Any:
    """The paged lists (feature 023) name products by SKU only: the ERP product id goes too."""
    return without_variant_ids(value, ("variant_id", "product_id"))
