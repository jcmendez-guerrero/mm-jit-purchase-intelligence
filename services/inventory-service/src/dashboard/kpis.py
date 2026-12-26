"""T120 / T126 / T128: dashboard figures computed from stock, lots, the lot-cost projection, demand and (when available) the forecast.

* Inventory value (FR-041) = quantity per lot x that lot's acquisition cost. A lot with no recorded cost uses the latest known cost of the
  same variant, labelled as an estimate and counted; with no cost at all it is left out of the value and counted as unvalued. It is never
  valued at zero silently and never at the selling price (PVP).
* Coverage days = stock on hand / average daily demand: the forecast mean over the next 28 days when the variant is forecast-eligible, otherwise
  the actual average over the last 90 days; the basis is returned per variant count. No demand -> no number ("sin demanda").
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import batched
from typing import Any, Protocol

from businessday import business_today
from db.tables import (
    ALL_WAREHOUSES,
    agg_abc_xyz,
    agg_daily_kpis,
    demand_observations,
    lot_cost_projection,
    product_segments,
    products,
    stock_lots,
    stock_snapshots,
    variants,
    warehouses,
)
from risk.daily import evaluate_risks
from sqlalchemy import case, delete, func, insert, select
from sqlalchemy.engine import Connection

ACTUAL_DAYS = 90
log = logging.getLogger("mmi.inventory.dashboard")      # operational signals: counts, durations and kinds only, never a product, a filter value or a cell
LOCAL_ID_BASE = 9_000_000                  # ids assigned to locally loaded SKUs start here (feature 004, rule 5); the same value as the loader's SURROGATE_BASE
HISTORY_DAYS = 760                        # 25 months of daily history (feature 014): older rows are removed when a day is stored
EXPIRY_DAYS = 60
CATEGORIES = ("A", "B", "C", "critical")
ZERO = Decimal(0)


class ForecastMeans(Protocol):
    def daily_means(self) -> dict[int, float]:
        """variant_id -> forecast mean units per day over the next 28 days, for forecast-eligible variants only."""
        ...

    def daily_bands(self) -> dict[int, tuple[float, float | None, bool]]:
        """variant_id -> (daily mean, daily upper bound, rests on imported estimates) over the next 28 days, for forecast-eligible variants only."""
        ...


@dataclass
class Filters:
    warehouse_id: int | None = None
    category: str | None = None          # A / B / C / critical
    family: str | None = None            # ERP product family name, exactly as synchronised
    supplier_id: str | None = None       # supplier of the lot cost the stock is valued with (lot_cost_projection)


@dataclass
class Summary:
    day: date
    inventory_value: Decimal = ZERO
    valued_with_estimate: int = 0
    unvalued_lots: int = 0
    expiring_value: Decimal = ZERO
    stockout_risk: int = 0
    expiry_risk: int = 0
    coverage_days_avg: Decimal | None = None
    variants_without_demand: int = 0
    basis: dict[str, int] = field(default_factory=lambda: {"forecast": 0, "actual_90d": 0})
    variant_count: int = 0
    forecast_available: bool = False

    def as_json(self) -> dict[str, Any]:
        q = lambda v: None if v is None else str(v.quantize(Decimal("0.01")))  # noqa: E731
        return {"day": self.day.isoformat(), "inventory_value": q(self.inventory_value), "valued_with_estimate": self.valued_with_estimate, "unvalued_lots": self.unvalued_lots,
                "value_basis": "lot_acquisition_cost", "expiring_value": q(self.expiring_value), "stockout_risk": self.stockout_risk, "expiry_risk": self.expiry_risk,
                "coverage_days_avg": q(self.coverage_days_avg), "variants_without_demand": self.variants_without_demand, "coverage_basis": dict(self.basis),
                "variant_count": self.variant_count, "forecast_available": self.forecast_available}


def data_origin(conn: Connection) -> tuple[str, int]:
    """Where the products came from: ``("local_load", 0)`` when every product is a local load, otherwise ``("erp_sync", n)`` with ``n`` local products left out.
    A figure is never made of both (FR-018): with both kinds present the dashboard shows the ERP ones and counts the local ones."""
    base = variants.c.external_id
    counts = [conn.execute(select(func.count()).select_from(variants).where(cond, variants.c.is_service.is_(False), variants.c.is_infinite_stock.is_(False))).scalar_one() for cond in (base < LOCAL_ID_BASE, base >= LOCAL_ID_BASE)]
    erp, local = counts
    return ("local_load", 0) if local and not erp else ("erp_sync", int(local))


_scope_memo: ContextVar[dict[tuple[Any, ...], Any] | None] = ContextVar("scope_memo", default=None)


@contextmanager
def shared_scope() -> Iterator[None]:
    """Inside one request the scope for a filter set and the lot costs cannot change: charts that each ask for them share one calculation. Outside the block nothing is kept."""
    token = _scope_memo.set({})
    try:
        yield
    finally:
        _scope_memo.reset(token)


def variant_scope(conn: Connection, f: Filters, local: bool = False) -> set[int]:
    memo = _scope_memo.get()
    if memo is None:
        return _variant_scope(conn, f, local=True) if local else _variant_scope(conn, f)
    key = (id(conn), f.warehouse_id, f.category, f.family, f.supplier_id, local)
    if key not in memo:
        memo[key] = _variant_scope(conn, f, local=True) if local else _variant_scope(conn, f)
    return set(memo[key])                                                    # a copy: callers may narrow it


def _variant_scope(conn: Connection, f: Filters, local: bool = False) -> set[int]:
    ids = {r.external_id for r in conn.execute(select(variants.c.external_id).where(variants.c.is_service.is_(False), variants.c.is_infinite_stock.is_(False),   # no stock to measure
                                                                                    variants.c.status != "discontinued")).all()}   # nor when the ERP no longer lists it
    if local:
        ids = {i for i in ids if i >= LOCAL_ID_BASE}                        # the local-export view of the portfolio (feature 018): only locally loaded products, never ERP ones
    elif data_origin(conn)[0] == "erp_sync":
        ids = {i for i in ids if i < LOCAL_ID_BASE}                         # local loads are never added to ERP figures
    if f.family is not None:
        in_family = {r.external_id for r in conn.execute(select(variants.c.external_id).join(products, products.c.external_id == variants.c.product_id)
                                                         .where(products.c.family == f.family)).all()}
        ids &= in_family
    if f.supplier_id is not None:
        ids &= _supplier_variants(conn, f.supplier_id)
    if f.category is None:
        return ids
    if f.category == "critical":
        crit = {r.external_id for r in conn.execute(select(products.c.external_id).where(products.c.clinical_critical)).all()}
        return {r.external_id for r in conn.execute(select(variants.c.external_id, variants.c.product_id)).all() if r.product_id in crit}
    return {r.variant_id for r in conn.execute(select(product_segments.c.variant_id).where(product_segments.c.abc == f.category)).all()} & ids


def _supplier_variants(conn: Connection, supplier_id: str) -> set[int]:
    """Variants with stock in a lot whose cost (own or the labelled fallback) comes from this supplier: the same rule ``valued_lots`` applies, so every figure agrees."""
    by_lot, by_variant = _costs(conn)
    out: set[int] = set()
    for lot in conn.execute(select(stock_lots.c.variant_id, stock_lots.c.batch_number).where(stock_lots.c.quantity > 0)).all():
        found = by_lot.get((lot.variant_id, lot.batch_number or "")) or by_variant.get(lot.variant_id)
        if found is not None and found[1] == supplier_id:
            out.add(lot.variant_id)
    return out


def _costs(conn: Connection) -> tuple[dict[tuple[int, str], tuple[Decimal, str]], dict[int, tuple[Decimal, str]]]:
    """(variant, lot) -> (latest cost, its supplier), and variant -> (latest cost of any lot, its supplier) (the labelled fallback). Oldest first, so the latest one stays."""
    memo = _scope_memo.get()
    if memo is not None and ("costs", id(conn)) in memo:
        return memo["costs", id(conn)]                                           # type: ignore[no-any-return]
    c = lot_cost_projection.c
    by_lot: dict[tuple[int, str], tuple[Decimal, str]] = {}
    by_variant: dict[int, tuple[Decimal, str]] = {}
    for variant_id, lot, cost, supplier_id in conn.execute(select(c.variant_id, c.lot, c.unit_cost, c.supplier_id).order_by(c.updated_at)).all():
        by_lot[(variant_id, lot)] = by_variant[variant_id] = (Decimal(str(cost)), supplier_id)
    if memo is not None:
        memo["costs", id(conn)] = (by_lot, by_variant)
    return by_lot, by_variant


def valued_lots(conn: Connection, today: date, f: Filters, scope: set[int], summary: Summary | None = None) -> Iterator[tuple[int, Decimal, bool, bool]]:
    """(variant, value, estimated, expiring soon): ``valued_lots_dated`` with the expiry date reduced to the 60-day horizon the cards use."""
    horizon = today + timedelta(days=EXPIRY_DAYS)
    for vid, value, estimated, expiry in valued_lots_dated(conn, f, scope, summary):
        yield vid, value, estimated, expiry is not None and expiry <= horizon


def valued_lots_dated(conn: Connection, f: Filters, scope: set[int], summary: Summary | None = None) -> Iterator[tuple[int, Decimal, bool, date | None]]:
    """(variant, value, estimated, expiry date) for each lot in scope that has a cost. A lot with no cost at all is counted on ``summary`` (when
    given) and skipped, never valued at zero. One calculation serves both the KPI and the drill-down, so the rows always add up to the figure."""
    by_lot, by_variant = _costs(conn)
    lots = stock_lots.c
    q = select(lots.variant_id, lots.batch_number, lots.quantity, lots.expiry_date).where(lots.quantity > 0)
    if f.warehouse_id is not None:
        q = q.where(lots.warehouse_id == f.warehouse_id)
    for variant_id, batch_number, quantity, expiry_date in conn.execute(q).all():
        if variant_id not in scope:
            continue
        found = by_lot.get((variant_id, batch_number or ""))
        estimated = False
        if found is None:
            found, estimated = by_variant.get(variant_id), True
        if found is None:
            if summary is not None and f.supplier_id is None:    # a lot with no cost has no supplier: only the unfiltered view counts it
                summary.unvalued_lots += 1
            continue
        cost, supplier = found
        if f.supplier_id is not None and supplier != f.supplier_id:
            continue
        yield variant_id, cost * quantity, estimated, expiry_date


def compute_summary(conn: Connection, today: date, f: Filters | None = None, forecast: ForecastMeans | None = None) -> Summary:
    f = f or Filters()
    scope = variant_scope(conn, f)
    out = Summary(today, variant_count=len(scope))
    for _vid, value, estimated, expiring in valued_lots(conn, today, f, scope, out):
        out.inventory_value += value
        out.valued_with_estimate += 1 if estimated else 0
        if expiring:
            out.expiring_value += value
    risks = [r for r in evaluate_risks(conn, warehouse_id=f.warehouse_id, as_of=today, expiry_horizon_days=EXPIRY_DAYS) if r["variant_id"] in scope]
    out.stockout_risk = sum(1 for r in risks if r["risk_type"] == "stockout")
    out.expiry_risk = sum(1 for r in risks if r["risk_type"] == "expiry")
    _coverage(conn, today, f, scope, forecast, out)
    return out


def _on_hand(conn: Connection, today: date, warehouse_id: int | None) -> dict[int, int]:
    target = ALL_WAREHOUSES if warehouse_id is None else warehouse_id
    sub = (select(stock_snapshots.c.variant_id, func.max(stock_snapshots.c.snapshot_date).label("d")).where(stock_snapshots.c.warehouse_id == target, stock_snapshots.c.snapshot_date <= today)
           .group_by(stock_snapshots.c.variant_id).subquery())
    rows = conn.execute(select(stock_snapshots.c.variant_id, stock_snapshots.c.on_hand).join(sub, (stock_snapshots.c.variant_id == sub.c.variant_id) & (stock_snapshots.c.snapshot_date == sub.c.d))
                        .where(stock_snapshots.c.warehouse_id == target)).all()
    return {r.variant_id: r.on_hand for r in rows}


def read_means(forecast: ForecastMeans | None) -> dict[int, float] | None:
    """The forecast's daily means, or None when there is no source or it does not answer: coverage then uses actual demand and its basis says so."""
    if forecast is None:
        return None
    try:
        return forecast.daily_means()
    except Exception as exc:
        log.warning("FORECAST_UNAVAILABLE type=%s", type(exc).__name__)
        return None


def coverage_by_variant(conn: Connection, today: date, f: Filters, scope: set[int], means: dict[int, float] | None) -> tuple[dict[int, tuple[Decimal, str]], int]:
    """variant -> (days of cover, basis) for the variants with demand, and the number of variants in scope without any demand."""
    means = means or {}
    since = today - timedelta(days=ACTUAL_DAYS)
    dq = select(demand_observations.c.variant_id, func.sum(demand_observations.c.demand_qty).label("q")).where(demand_observations.c.day > since, demand_observations.c.day <= today)
    if f.warehouse_id is not None:
        dq = dq.where(demand_observations.c.warehouse_id == f.warehouse_id)
    actual = {r.variant_id: Decimal(str(r.q)) / ACTUAL_DAYS for r in conn.execute(dq.group_by(demand_observations.c.variant_id)).all()}
    out: dict[int, tuple[Decimal, str]] = {}
    without = 0
    for vid, on_hand in _on_hand(conn, today, f.warehouse_id).items():
        if vid not in scope:
            continue
        rate, basis = (Decimal(str(means[vid])), "forecast") if vid in means else (actual.get(vid, ZERO), "actual_90d")
        if rate <= 0:
            without += 1
            continue
        out[vid] = (Decimal(max(on_hand, 0)) / rate, basis)
    return out, without


def _coverage(conn: Connection, today: date, f: Filters, scope: set[int], forecast: ForecastMeans | None, out: Summary) -> None:
    means = read_means(forecast)
    out.forecast_available = means is not None
    per, out.variants_without_demand = coverage_by_variant(conn, today, f, scope, means)
    for _days, basis in per.values():
        out.basis[basis] += 1
    days = [d for d, _b in per.values()]
    out.coverage_days_avg = sum(days, ZERO) / len(days) if days else None


def refresh_aggregates(conn: Connection, today: date | None = None, forecast: ForecastMeans | None = None, now: datetime | None = None) -> int:
    """Stores today's figures for the company, each warehouse and each category (the worker runs this after each sync). Returns rows written."""
    started = time.monotonic()
    today = today or business_today()
    now = now or datetime.now(UTC)
    conn.execute(delete(agg_daily_kpis).where(agg_daily_kpis.c.day == today))
    conn.execute(delete(agg_daily_kpis).where(agg_daily_kpis.c.day < today - timedelta(days=HISTORY_DAYS)))
    conn.execute(delete(agg_abc_xyz).where(agg_abc_xyz.c.day == today))
    wh = [None, *[r.external_id for r in conn.execute(select(warehouses.c.external_id).where(warehouses.c.is_unassigned.is_(False))).all()]]
    rows = []
    for w in wh:
        for cat in (None, *CATEGORIES):
            s = compute_summary(conn, today, Filters(w, cat), forecast)
            rows.append({"day": today, "warehouse_id": w, "category_id": cat, "supplier_id": None, "inventory_value": s.inventory_value, "valued_with_estimate_count": s.valued_with_estimate,
                         "coverage_days_avg": s.coverage_days_avg, "stockout_risk_count": s.stockout_risk, "expiring_value": s.expiring_value, "refreshed_at": now})
    conn.execute(insert(agg_daily_kpis), rows)
    dist = abc_xyz_distribution(conn)
    if dist:
        conn.execute(insert(agg_abc_xyz), [{"day": today, **d} for d in dist])
    written = len(rows) + len(dist)
    log.info("dashboard_refresh day=%s rows=%d seconds=%.3f", today.isoformat(), written, time.monotonic() - started)
    return written


def abc_xyz_distribution(conn: Connection, f: Filters | None = None) -> list[dict[str, Any]]:
    """Segments follow category, family and supplier; the segmentation is company-wide, so a warehouse or date range cannot apply (the route names them)."""
    scope = variant_scope(conn, f or Filters())
    out: dict[tuple[str, str], list[Any]] = {}
    for r in conn.execute(select(product_segments)).all():
        if scope is not None and r.variant_id not in scope:
            continue
        c = out.setdefault((r.abc, r.xyz), [0, ZERO])
        c[0] += 1
        c[1] += Decimal(str((r.metrics or {}).get("value", 0)))
    return [{"abc": a, "xyz": x, "variant_count": n, "value": v} for (a, x), (n, v) in sorted(out.items())]


def demand_trend(conn: Connection, today: date, days: int, f: Filters, scope: set[int] | None = None) -> list[dict[str, Any]]:
    """Units and censored rows per day; ``scope`` replaces the products of the filters (one product's page)."""
    scope = variant_scope(conn, f) if scope is None else scope
    t = demand_observations.c
    q = select(t.day, func.sum(t.demand_qty).label("units"), func.sum(case((t.censored, 1), else_=0)).label("censored")).where(t.day > today - timedelta(days=days), t.day <= today).group_by(t.day)
    if f.warehouse_id is not None:
        q = q.where(t.warehouse_id == f.warehouse_id)
    by_day: dict[date, list[int]] = {}
    for ids in batched(sorted(scope), 1000):                                 # the database adds up each block (the primary key starts with the variant), never one list with every id
        for r in conn.execute(q.where(t.variant_id.in_(ids))).all():
            c = by_day.setdefault(r.day, [0, 0])
            c[0] += int(r.units)
            c[1] += int(r.censored)
    return [{"day": d.isoformat(), "actual": v[0], "censored_rows": v[1], "kind": "actual_erp"} for d, v in sorted(by_day.items())]


FORECAST_DAYS = 28


def forecast_series(conn: Connection, today: date, f: Filters, forecast: ForecastMeans | None, days: int = FORECAST_DAYS, scope: set[int] | None = None) -> dict[str, Any]:
    """The forecast for the coming days, kept apart from actual ERP demand (FR-005, FR-008). The mean is the sum of the forecast-eligible variants' daily
    means; ``upper`` is the sum of their upper bounds (a conservative figure: the bound of a sum is below the sum of the bounds). The forecast is
    company-wide, so with a warehouse filter it is left out rather than guessed."""
    empty = {"points": [], "variants": 0, "seed_assisted": 0}
    if forecast is None:
        return {**empty, "reason": "no_forecast"}
    if f.warehouse_id is not None:
        return {**empty, "reason": "company_wide_only"}
    try:
        bands = forecast.daily_bands() if hasattr(forecast, "daily_bands") else {v: (m, None, False) for v, m in forecast.daily_means().items()}
    except Exception:
        return {**empty, "reason": "no_forecast"}
    scope = variant_scope(conn, f) if scope is None else scope
    use = {v: b for v, b in bands.items() if v in scope}
    if not use:
        return {**empty, "reason": "no_forecast"}
    mean = sum((Decimal(str(b[0])) for b in use.values()), ZERO)
    upper = sum((max(Decimal(str(b[1] if b[1] is not None else b[0])), Decimal(str(b[0]))) for b in use.values()), ZERO)       # never below the mean
    pts = [{"day": (today + timedelta(days=i)).isoformat(), "mean": str(mean.quantize(Decimal("0.01"))), "upper": str(upper.quantize(Decimal("0.01"))), "kind": "forecast"}
           for i in range(1, days + 1)]
    return {"points": pts, "variants": len(use), "seed_assisted": sum(1 for b in use.values() if b[2]), "reason": None}


def demand_summary(conn: Connection, today: date, days: int, f: Filters) -> dict[str, Any]:
    """Units sold in the last ``days`` days (today included): real ERP sales only. Censored rows (days when the product was out of stock, so demand was not
    observed) are left out and counted. Nothing to count gives ``no_data``, never zero."""
    scope = variant_scope(conn, f)
    q = select(demand_observations.c.variant_id, demand_observations.c.censored, func.sum(demand_observations.c.demand_qty).label("units"), func.count().label("n")).where(
        demand_observations.c.day > today - timedelta(days=days), demand_observations.c.day <= today).group_by(demand_observations.c.variant_id, demand_observations.c.censored)
    if f.warehouse_id is not None:
        q = q.where(demand_observations.c.warehouse_id == f.warehouse_id)
    units, censored, sellers = 0, 0, set()
    for r in conn.execute(q).all():
        if r.variant_id not in scope:
            continue
        if r.censored:
            censored += r.n
            continue
        units += int(r.units)
        sellers.add(r.variant_id)
    if not sellers:
        return {"state": "no_data", "units": None, "daily_average": None, "censored_rows": censored, "variants_with_demand": 0, "days": days}
    return {"state": "ok", "units": units, "daily_average": str((Decimal(units) / Decimal(days)).quantize(Decimal("0.01"))), "censored_rows": censored,
            "variants_with_demand": len(sellers), "days": days}


def forecast_summary(conn: Connection, today: date, f: Filters, forecast: ForecastMeans | None, days: int = FORECAST_DAYS) -> dict[str, Any]:
    """Forecast units for the next ``days`` days: the sum of the same daily points the trend chart draws, so the card and the chart agree. Variants in scope that
    have no forecast are counted in ``incomplete``, never valued at zero. Without a forecast, or with a warehouse filter (the forecast is company-wide),
    the state is ``no_data`` and ``reason`` says why."""
    fs = forecast_series(conn, today, f, forecast, days)
    if fs["reason"] is not None:
        return {"state": "no_data", "units": None, "upper": None, "variants": 0, "incomplete": None, "seed_assisted": 0, "days": days, "reason": fs["reason"]}
    units = sum((Decimal(p["mean"]) for p in fs["points"]), ZERO)
    upper = sum((Decimal(p["upper"]) for p in fs["points"]), ZERO)
    return {"state": "ok", "units": str(units.quantize(Decimal("0.01"))), "upper": str(upper.quantize(Decimal("0.01"))), "variants": fs["variants"],
            "incomplete": len(variant_scope(conn, f)) - fs["variants"], "seed_assisted": fs["seed_assisted"], "days": days, "reason": None}


def filter_options(conn: Connection) -> dict[str, Any]:
    whs = [{"id": r.external_id, "name": r.name} for r in conn.execute(select(warehouses).where(warehouses.c.is_unassigned.is_(False)).order_by(warehouses.c.name)).all()]
    present = {r.abc for r in conn.execute(select(product_segments.c.abc).distinct()).all()}
    cats = [{"id": c, "kind": "demand_group"} for c in ("A", "B", "C") if c in present]
    if conn.execute(select(func.count()).select_from(products).where(products.c.clinical_critical)).scalar():
        cats.append({"id": "critical", "kind": "clinical_critical"})
    fams = [r.family for r in conn.execute(select(products.c.family).where(products.c.family.is_not(None)).distinct().order_by(products.c.family)).all()]
    sups = sorted({r.supplier_id for r in conn.execute(select(lot_cost_projection.c.supplier_id).distinct()).all() if r.supplier_id})
    first, last = conn.execute(select(func.min(demand_observations.c.day), func.max(demand_observations.c.day))).one()
    return {"warehouses": whs, "categories": cats, "families": [{"id": f} for f in fams], "family_available": bool(fams), "suppliers": [{"id": x} for x in sups],
            "data_range": None if first is None else {"from": first.isoformat(), "to": last.isoformat()}}
