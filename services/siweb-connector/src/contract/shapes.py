"""ERP fields the connector depends on (feature 022, contracts/erp-read-shapes.md). GET only; shapes version 1.

``REQUIRED`` fields must be present; a type ending in ``?`` may be null. ``OPTIONAL`` fields are used when present and
type-checked only when not null. Anything else is dropped before storage (see ``keep``). ``MAX_TEXT`` holds the longest text the services can
store (their column sizes): one longer value would make PostgreSQL refuse the whole payload, so that record goes to review.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

SHAPES_VERSION = "1"
BASE = "/api/public/inventory"

PATHS = {
    "warehouses": "/warehouses",
    "products": "/products",
    "variants": "/variants",
    "lots": "/variants/{id}",
    "supplier_costs": "/products/{id}/suppliers",
    "movements": "/movements",
}

REQUIRED: dict[str, dict[str, str]] = {
    "warehouses": {"id": "int", "name": "str"},
    "products": {"id": "int", "name": "str", "product_type": "str"},
    "variants": {"id": "int", "product_id": "int", "sku": "str?", "total_on_hand": "whole?", "is_infinite_stock": "bool"},
    "lots": {"id": "int", "product_id": "int", "stock_levels": "list"},
    "stock_levels": {"warehouse_id": "int?", "on_hand": "number"},
    "supplier_costs": {"contact_id": "int", "supplier_name": "str", "purchase_cost_cents": "money?"},
    "movements": {"id": "int", "created_at": "str", "variant_id": "int", "quantity": "whole", "reason": "str"},
}

OPTIONAL: dict[str, dict[str, str]] = {
    "warehouses": {"is_active": "bool"},
    "products": {"unit_of_measure": "str", "brand": "str", "category": "str"},
    "variants": {"is_active": "bool", "name": "str", "product_name": "str", "category": "str", "price_cents": "money", "reorder_point": "whole",
                 "total_reserved": "whole", "total_allocated": "whole", "total_available": "whole"},
    "lots": {"sku": "str", "name": "str", "total_on_hand": "number", "price_tax_rate": "money", "cost_tax_rate": "money", "is_infinite_stock": "bool"},
    "stock_levels": {"batch_number": "str", "expiry_date": "str", "reserved": "number", "allocated": "number", "available": "number"},
    "supplier_costs": {"supplier_reference": "str", "currency": "str", "lead_time_days": "whole", "min_order_qty": "whole", "is_preferred": "bool"},
    "movements": {"product_id": "int", "warehouse_id": "int", "movement_type": "str", "reference_type": "str", "reference_id": "str",
                  "reference_number": "str", "batch_number": "str", "expiry_date": "str", "unit_cost_cents": "money"},
}

MAX_TEXT: dict[str, dict[str, int]] = {
    "warehouses": {"name": 120},
    "products": {"name": 200},
    "variants": {"sku": 60, "name": 200, "product_name": 200},
    "lots": {"sku": 60, "name": 200},
    "stock_levels": {"batch_number": 60},
    "supplier_costs": {"supplier_name": 200, "supplier_reference": 80, "currency": 3},
    "movements": {"created_at": 40, "movement_type": 40, "reason": 40, "reference_type": 40, "reference_id": 60, "reference_number": 60, "batch_number": 60},
}
MAX_INT, MAX_BIGINT, MAX_MONEY, MAX_RATE = 2**31 - 1, 2**63 - 1, 10**12, 100
RATES = frozenset({"price_tax_rate", "cost_tax_rate"})


def whole(value: Any) -> bool:
    """An integer, also when sent as 3.0; a fraction is a bad record, never rounded."""
    return not isinstance(value, bool) and (isinstance(value, int) or (isinstance(value, float) and value.is_integer()))


def _is(value: Any, kind: str) -> bool:
    if isinstance(value, bool):
        return kind == "bool"
    if kind == "int":
        return isinstance(value, int)
    if kind == "whole":
        return whole(value)
    if kind == "number":
        return isinstance(value, int | float)
    if kind == "money":                      # a number, or a number sent as text
        try:
            return isinstance(value, int | float | str) and Decimal(str(value)).is_finite()
        except InvalidOperation:
            return False
    return isinstance(value, {"str": str, "list": list, "bool": bool}[kind])


def _fits(kind: str, name: str, value: Any, kind_: str) -> bool:
    """The value has the right type; can the services store it?"""
    if kind_ == "str":
        try:
            value.encode()                                  # an unpaired surrogate cannot be stored
        except UnicodeEncodeError:
            return False
        return "\0" not in value and len(value) <= MAX_TEXT[kind].get(name, len(value))
    if kind_ in ("int", "whole", "number"):
        return abs(value) <= (MAX_BIGINT if (kind, name) == ("movements", "id") else MAX_INT)
    if kind_ == "money":
        amount = Decimal(str(value))
        return 0 <= amount <= MAX_RATE if name in RATES else abs(amount) < MAX_MONEY
    return True


def problems(kind: str, record: Any) -> list[str]:
    """Fixed codes naming the field that breaks the shape; never the value."""
    if not isinstance(record, dict):
        return ["not_an_object"]
    out = []
    for name, kind_ in REQUIRED[kind].items():
        nullable = kind_.endswith("?")
        if name not in record:
            out.append(f"missing:{name}")
        elif record[name] is None:
            if not nullable:
                out.append(f"null:{name}")
        elif not _is(record[name], kind_.rstrip("?")):
            out.append(f"type:{name}")
        elif not _fits(kind, name, record[name], kind_.rstrip("?")):
            out.append(f"size:{name}")
    for name, kind_ in OPTIONAL[kind].items():
        if record.get(name) is not None and not _is(record[name], kind_):
            out.append(f"type:{name}")
        elif record.get(name) is not None and not _fits(kind, name, record[name], kind_):
            out.append(f"size:{name}")
    if kind == "lots" and isinstance(record.get("stock_levels"), list):
        for level in record["stock_levels"]:
            out += [f"stock_levels.{p}" for p in problems("stock_levels", level)]
    return out


def keep(kind: str, record: dict[str, Any]) -> dict[str, Any]:
    """Only the fields of the table: everything else (supplier_cif, notes, description, attributes...) is dropped."""
    allowed = REQUIRED[kind].keys() | OPTIONAL[kind].keys()
    out = {k: v for k, v in record.items() if k in allowed}
    if kind == "lots" and isinstance(out.get("stock_levels"), list):
        out["stock_levels"] = [keep("stock_levels", lv) if isinstance(lv, dict) else lv for lv in out["stock_levels"]]
    return out


BLOCK = 20          # research R9: rows are judged in blocks of at least this many


@dataclass(frozen=True)
class Verdict:
    drift: list[str]          # problem codes shared by every row of a block: the ERP changed, the kind stops
    bad: list[int]            # positions, in reading order, of rows with a problem: bad records for review


def levels_of(detail: Any) -> list[Any]:
    levels = detail.get("stock_levels") if isinstance(detail, dict) else None
    return levels if isinstance(levels, list) else []


class Judge:
    """Judges rows as they are read, so a kind stops at the first changed block and not after its last request.

    Pages are given in reading order; short pages (and single details) are joined until a block reaches ``BLOCK`` rows.
    A problem shared by every row of a block is drift; anything else is a bad record, also a value that is too large to store
    (``size:``): it says nothing about the fields. Stock levels are judged as rows of their own: a variant without levels says nothing about theirs.
    """

    def __init__(self, kind: str) -> None:
        self.kind, self.drift = kind, set[str]()
        self._codes: list[set[str]] = []
        self._pending: list[set[str]] = []
        self._levels = Judge("stock_levels") if kind == "lots" else None

    def add(self, page: list[Any]) -> bool:
        """True once the answers read so far hold a changed block."""
        codes = [set(problems(self.kind, r)) for r in page]
        self._codes += codes
        self._pending += codes
        if len(self._pending) >= BLOCK:
            self.drift |= {c for c in set.intersection(*self._pending) if not c.startswith(("stock_levels.", "size:"))}
            self._pending = []
        if self._levels is not None and self._levels.add([lv for r in page for lv in levels_of(r)]):
            self.drift |= {f"stock_levels.{p}" for p in self._levels.drift}
        return bool(self.drift)

    def verdict(self, complete: bool = False) -> Verdict:
        """With ``complete`` (the whole list of a reference kind was read) a list without a single usable row is drift whatever its size:
        announcing it would empty the catalogue."""
        bad = [i for i, c in enumerate(self._codes) if c]
        drift = set(self.drift)
        if complete and len(bad) == len(self._codes):
            drift |= set().union(*self._codes) or {"no_rows"}
        return Verdict(sorted(drift), bad)


def judge(kind: str, pages: list[list[Any]], complete: bool = False) -> Verdict:
    j = Judge(kind)
    for page in pages:
        j.add(page)
    return j.verdict(complete)
