"""People use SKUs; the ERP variant id stays inside the platform (project rule 5). A SKU that matches no variant, or more than one (also by case or spacing), is refused."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from db.tables import variants
from demand.provenance import SURROGATE_BASE
from mmi_common.paging import fold
from sqlalchemy import func, select
from sqlalchemy.engine import Connection

SKU_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$"        # what an address may carry


class SkuError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def resolve_sku(conn: Connection, sku: str) -> tuple[int, int | None, str]:
    """Returns (variant id, product id, SKU as stored)."""
    key = (sku or "").strip().lower()
    if not key:
        raise SkuError("sku_unknown")
    rows = conn.execute(select(variants.c.external_id, variants.c.product_id, variants.c.sku).where(func.lower(func.trim(variants.c.sku)) == key)).all()
    if not rows:
        raise SkuError("sku_unknown")
    if len(rows) > 1:
        raise SkuError("sku_ambiguous")
    r = rows[0]
    return int(r.external_id), None if r.product_id is None else int(r.product_id), str(r.sku).strip()


def skus_of(conn: Connection, variant_ids: list[int]) -> dict[int, str]:
    """The SKU shown to people for each internal id (one query). An id with no catalogue row, or a NULL or blank SKU, has no entry."""
    wanted = sorted({int(v) for v in variant_ids})
    if not wanted:
        return {}
    rows = conn.execute(select(variants.c.external_id, variants.c.sku).where(variants.c.external_id.in_(wanted))).all()
    return {int(r.external_id): r.sku.strip() for r in rows if r.sku and r.sku.strip()}


def search_products(conn: Connection, text: str, limit: int = 20) -> dict[str, Any]:
    """Products by SKU or part of the name, ignoring case and accents: the exact SKU, then the SKUs that start with the text, then the rest by SKU. Locally loaded products are
    labelled and go after the ERP ones. Left out, because no product page can open them: services, products without a SKU or with one that an address cannot carry, a SKU that two
    products share, and the local copy of an ERP product."""
    needle, found = fold(text), []
    rows = conn.execute(select(variants.c.external_id, variants.c.sku, variants.c.name, variants.c.is_service).where(variants.c.sku.is_not(None))).all()
    shared = Counter((r.external_id >= SURROGATE_BASE, r.sku) for r in rows)
    for r in rows:
        local = r.external_id >= SURROGATE_BASE
        if r.is_service or not re.match(SKU_PATTERN, r.sku) or shared[local, r.sku] > 1 or (local and shared[False, r.sku]):
            continue
        key = fold(r.sku)
        if needle in key or needle in fold(r.name or ""):
            found.append((local, 0 if key == needle else 1 if key.startswith(needle) else 2, key, r.external_id, r))
    found.sort(key=lambda t: t[:4])
    return {"total": len(found), "products": [{"sku": r.sku, "name": r.name, "origin": "local_export" if local else "erp"} for local, _rank, _key, _id, r in found[:limit]]}
