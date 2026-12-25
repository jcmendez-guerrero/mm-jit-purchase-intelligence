"""Feature 022 (research R10): ``python -m job check`` compares a small sample of the ERP's answers with the shapes table.

At most ``LIMIT`` requests (the first page of each list, up to 20 stock details and 20 supplier lists), never waits for the
allowance, ends within ``MAX_SECONDS``, and stores one result per kind in ``contract_checks``. Findings name fields, problems
and type names only, never a value. Exit codes: 0 all match or accepted, 1 a kind differs or access was rejected,
3 a kind could not be verified, 4 not run (allowance).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from client.reader import AuthExpiredError, BudgetExhaustedError, ReaderClient, SiwebError, siweb_total
from db.tables import contract_checks
from sqlalchemy import delete, insert, select
from sqlalchemy.engine import Engine

from contract.shapes import BASE, OPTIONAL, PATHS, REQUIRED, SHAPES_VERSION, levels_of, problems

log = logging.getLogger("siweb-connector.check")
LIMIT = 44
DETAILS = 20
MAX_SECONDS = 270
LISTS = ("warehouses", "products", "variants", "movements")
CHECK_KINDS = (*LISTS, "lots", "supplier_costs")


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    return {bool: "bool", int: "int", float: "number", str: "str", list: "list", dict: "object"}.get(type(value), "other")


def _expected(kind: str, name: str) -> str:
    return (REQUIRED[kind].get(name) or OPTIONAL[kind].get(name) or "").rstrip("?")


def _shared(kind: str, rows: list[Any]) -> list[dict[str, str]]:
    common = set.intersection(*(set(problems(kind, r)) for r in rows)) if rows else set()
    out = []
    for code in sorted(c for c in common if not c.startswith(("stock_levels.", "size:"))):
        problem, _, field = code.partition(":")
        if problem == "not_an_object":
            out.append({"field": "*", "problem": problem, "expected": "object", "found": _type_name(rows[0])})
        else:
            out.append({"field": field, "problem": problem, "expected": _expected(kind, field),
                        "found": "absent" if problem == "missing" else _type_name(rows[0].get(field))})
    return out


def findings(kind: str, rows: list[Any]) -> list[dict[str, str]]:
    """Problems shared by every row read: a few bad rows are bad records, not a changed answer. Stock levels are rows of their own."""
    out = _shared(kind, rows)
    if kind == "lots":
        out += [{**f, "field": f"stock_levels.{f['field']}"} for f in _shared("stock_levels", [lv for r in rows for lv in levels_of(r)])]
    return out


def _save(engine: Engine, kind: str, result: str, found: list[dict[str, str]], now: datetime) -> None:
    with engine.begin() as c:
        c.execute(delete(contract_checks).where(contract_checks.c.kind == kind))
        c.execute(insert(contract_checks).values(kind=kind, shapes_version=SHAPES_VERSION, result=result, findings=found, checked_at=now))


def run_check(reader: ReaderClient, engine: Engine, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> int:
    if reader.bucket.free() < LIMIT:                              # never waits: earlier results stay as they are
        log.warning("CHECK_NOT_RUN reason=budget")
        return 4
    reader.wait_for_budget = False
    reader.max_retries = 0                                         # a retry would be a request beyond the 44 counted above
    start = clock()
    slowest = 0.0
    rows: dict[str, list[Any]] = {}
    totals: dict[str, int | None] = {}
    incomplete = False
    no_list: dict[str, Any] = {}                                    # kinds whose list answer came without its list

    def get(path: str, params: dict[str, Any] | None = None) -> Any:
        nonlocal slowest
        if (clock() - start).total_seconds() + slowest > MAX_SECONDS:   # the next answer could pass the limit
            raise TimeoutError
        before = clock()
        try:
            body = reader.get(path, params)
            if params is not None and path.endswith(("/variants", "/products")):
                totals[path.rsplit("/", 1)[-1]] = siweb_total(body)
            return body.get("data")
        finally:
            slowest = max(slowest, (clock() - before).total_seconds())

    try:
        for kind in LISTS:
            data = get(BASE + PATHS[kind], {"page": 1, "limit": 50})
            rows[kind] = data if isinstance(data, list) else []
            if not isinstance(data, list):
                no_list[kind] = data
        listed = [r for r in rows["variants"] if isinstance(r, dict) and isinstance(r.get("id"), int)]
        listed.sort(key=lambda r: not (isinstance(r.get("total_on_hand"), int | float) and r["total_on_hand"] > 0))   # stock first
        variant_ids = [r["id"] for r in listed][:DETAILS]
        lots: list[Any] = []
        for vid in variant_ids:
            detail = get(BASE + PATHS["lots"].format(id=vid))
            lots.append(detail)
            if isinstance(detail, dict) and detail.get("stock_levels"):
                break                                            # one detail with stock levels is the example needed
        rows["lots"] = lots
        product_ids = [r["id"] for r in rows["products"] if isinstance(r, dict) and isinstance(r.get("id"), int)][:DETAILS]
        links: list[Any] = []
        for pid in product_ids:
            data = get(BASE + PATHS["supplier_costs"].format(id=pid))
            if not isinstance(data, list):
                no_list["supplier_costs"] = data
                break
            links += data
            if links:
                break
        rows["supplier_costs"] = links
    except AuthExpiredError:
        log.error("CHECK_NOT_RUN reason=token_rejected")
        return 1
    except (TimeoutError, BudgetExhaustedError, SiwebError) as exc:
        reason = "time" if isinstance(exc, TimeoutError) else ("budget" if isinstance(exc, BudgetExhaustedError) else "erp_error")
        log.warning("CHECK_INCOMPLETE reason=%s kinds_checked=%s", reason, len(rows))
        incomplete = True   # kinds not reached keep their earlier result
    # research R5/R10: what one full cycle costs, so the owner can compare it with the nightly capacity before the first load
    log.info("CHECK_TOTALS variants=%s products=%s", totals.get("variants"), totals.get("products"))
    now = clock()
    code = 3 if incomplete else 0                                  # kinds not reached are not verified by this run
    for kind in CHECK_KINDS:
        if kind not in rows:
            continue
        sample = rows[kind]
        found = findings(kind, sample)
        if kind in no_list:
            data = no_list[kind]
            found = [{"field": "data", "problem": "missing" if data is None else "type", "expected": "list",
                      "found": "absent" if data is None else _type_name(data)}]
        no_example = not sample or (kind == "lots" and not any(isinstance(d, dict) and d.get("stock_levels") for d in sample))
        if found:
            _save(engine, kind, "differs", found, now)
            for f in found:
                log.error("CHECK_DIFFERS kind=%s field=%s problem=%s", kind, f["field"], f["problem"])
            code = 1
        elif no_example:
            _save(engine, kind, "not_verifiable", [], now)
            log.warning("CHECK_NOT_VERIFIABLE kind=%s", kind)
            code = code or 3
        else:
            _save(engine, kind, "match", [], now)
            log.info("CHECK_OK kind=%s", kind)
    return code


def accept(engine: Engine, kind: str, now: datetime | None = None) -> int:
    """The owner accepts a kind that could not be verified; a kind that matches or differs cannot be accepted."""
    with engine.begin() as c:
        row = c.execute(select(contract_checks).where(contract_checks.c.kind == kind)).first()
        if row is None or row.result != "not_verifiable":
            log.error("CHECK_ACCEPT_REFUSED kind=%s", kind)
            return 1
        c.execute(contract_checks.update().where(contract_checks.c.kind == kind).values(result="accepted", checked_at=now or datetime.now(UTC)))
    log.info("CHECK_ACCEPTED kind=%s", kind)
    return 0


def blocked_kinds(engine: Engine, kinds: list[str]) -> set[str]:
    """Kinds without a passing check for the current shapes version: no collection request is sent for them."""
    with engine.connect() as c:
        ok = {r.kind for r in c.execute(select(contract_checks)).all() if r.shapes_version == SHAPES_VERSION and r.result in ("match", "accepted")}
    return {k for k in kinds if k in CHECK_KINDS and k not in ok}
