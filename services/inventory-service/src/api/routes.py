"""T057: inventory API (variant detail, review list and decisions). Called by api-bff with a service identity."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

from businessday import business_today
from classification.criticality import CriticalityError, set_critical
from classification.run import load_series
from classification.service_levels import effective_target, history
from dashboard.filters import FilterError, FilterSet
from db.tables import (
    ALL_WAREHOUSES,
    demand_observations,
    flow_series,
    is_sold,
    product_segments,
    products,
    stock_history,
    stock_lots,
    stock_movements,
    stock_snapshots,
    sync_issues,
    variants,
)
from demand.provenance import SURROGATE_BASE, provenance
from demand.rebuild import rebuild
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from mmi_common.errors import error_code
from mmi_common.paging import PageQuery, optional_page_query, page_query, paginate
from projections.rules import rule_versions
from pydantic import BaseModel, Field
from quality.overlay import excluded_days
from quality.review import ReviewError, decide, list_open
from risk.daily import evaluate_risks
from risk.page import GRAVITY, TYPES, risk_page
from skus import SkuError, resolve_sku, search_products, skus_of
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import Connection, Engine

SYNC_KINDS = ("warehouses", "products", "variants", "movements", "lots", "supplier_costs")      # the kinds of sync_issues_page.v1
_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(os.environ["MMI_DATABASE_URL"], pool_pre_ping=True)
    return _engine


class CriticalityBody(BaseModel):
    critical: bool


class DecisionBody(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    decision: str


def build_router(app: FastAPI, history_days: int = 90) -> APIRouter:
    require: Callable[..., Any] = app.state.require_roles
    router = APIRouter()

    def conn_dep(engine: Engine = Depends(get_engine)) -> Iterator[Connection]:
        with engine.begin() as conn:
            yield conn

    @router.get("/risk")
    def list_risks(warehouse_id: int | None = None, conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> list[dict[str, Any]]:
        return evaluate_risks(conn, warehouse_id=warehouse_id)

    @router.get("/risk/page")
    def list_risks_page(warehouse_id: int | None = None, category: str | None = None, family: str | None = None, supplier_id: str | None = None,
                        risk_type: str | None = Query(None, alias="type"), severity: str | None = None, query: PageQuery = Depends(page_query),
                        conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        """Feature 023: the alerts under every Panel filter, paged, with the stockout counts by severity."""
        today = business_today()
        try:
            f = FilterSet.parse(today, warehouse_id=warehouse_id, supplier_id=supplier_id, category=category, family=family).to_filters()
        except FilterError as exc:
            raise HTTPException(422, "request_invalid") from exc
        if risk_type not in (None, *TYPES) or severity not in (None, *GRAVITY):
            raise HTTPException(422, "request_invalid")
        return risk_page(conn, today, f, query, risk_type, severity)

    @router.get("/products/search")
    def product_search(q: str = "", conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        q = q.strip()
        if not 3 <= len(q) <= 60 or not q.isprintable():
            raise HTTPException(422, "request_invalid")
        return search_products(conn, q)

    def _sku_variant(conn: Connection, sku: str) -> int:
        try:
            return resolve_sku(conn, sku)[0]
        except SkuError as exc:
            raise HTTPException(409 if exc.code == "sku_ambiguous" else 404, "sku_ambiguous" if exc.code == "sku_ambiguous" else "sku_not_found") from exc

    @router.get("/skus/{sku}/variant")
    def sku_variant(sku: str, conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        """The gateway's only way from a SKU to the internal id (machine-to-machine; the browser never sees the id)."""
        vid = _sku_variant(conn, sku)
        v = conn.execute(select(variants.c.sku, variants.c.name, variants.c.product_id).where(variants.c.external_id == vid)).first()
        return {"id": vid, "product_id": None if v.product_id is None else int(v.product_id), "sku": str(v.sku).strip(), "name": v.name}

    @router.get("/skus/{sku}")
    def sku_detail_page(sku: str, conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        out = variant_detail(_sku_variant(conn, sku), conn, _p)
        v = out["variant"]                  # the browser's page names the product by SKU only: no variant or product id (FR-008a)
        out["variant"] = {k: val for k, val in v.items() if k != "id"} | {"product": {"status": v["product"]["status"]}}
        return out

    @router.get("/variants/{variant_id}")
    def variant_detail(variant_id: int, conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        v = conn.execute(select(variants).where(variants.c.external_id == variant_id)).first()
        if v is None:
            raise HTTPException(404, "unknown_variant")
        prod = conn.execute(select(products).where(products.c.external_id == v.product_id)).first()
        snap = conn.execute(select(stock_snapshots).where(stock_snapshots.c.variant_id == variant_id, stock_snapshots.c.warehouse_id == ALL_WAREHOUSES)
                            .order_by(stock_snapshots.c.snapshot_date.desc()).limit(1)).first()
        last = conn.execute(select(stock_history.c.day).where(stock_history.c.variant_id == variant_id).order_by(stock_history.c.day.desc()).limit(1)).scalar()
        since = (last or business_today()) - timedelta(days=history_days)
        dem = conn.execute(select(demand_observations).where(demand_observations.c.variant_id == variant_id, demand_observations.c.day >= since)
                           .order_by(demand_observations.c.day)).all()
        flows = conn.execute(select(flow_series).where(flow_series.c.variant_id == variant_id, flow_series.c.day >= since)
                             .order_by(flow_series.c.day, flow_series.c.flow)).all()
        hist = conn.execute(select(stock_history).where(stock_history.c.variant_id == variant_id, stock_history.c.day >= since)
                            .order_by(stock_history.c.day)).all()
        seg = conn.execute(select(product_segments).where(product_segments.c.variant_id == variant_id)).first()
        return {
            "segment": {"abc": seg.abc, "xyz": seg.xyz, "pattern": seg.pattern, "forecast_eligible": seg.forecast_eligible,
                        "reasons": [r for r in seg.reason.split(",") if r], "metrics": seg.metrics, "computed_at": seg.computed_at.isoformat()} if seg else None,
            "variant": {"id": v.external_id, "sku": v.sku, "name": v.name, "pack_size": v.pack_size, "uom": v.uom, "is_infinite_stock": bool(v.is_infinite_stock),
                        "origin": "local_export" if v.external_id >= SURROGATE_BASE else "erp",
                        "product": {"id": v.product_id, "status": prod.status if prod else None}},
            "stock": {"on_hand": snap.on_hand, "available": snap.available, "reserved": snap.reserved, "as_of": snap.snapshot_date.isoformat()}
            if snap and not v.is_infinite_stock else None,                     # feature 022: unlimited stock has no figure
            "demand": [{"day": r.day.isoformat(), "warehouse_id": r.warehouse_id, "qty": r.demand_qty, "censored": r.censored} for r in dem],
            "flows": [{"day": r.day.isoformat(), "warehouse_id": r.warehouse_id, "flow": r.flow, "qty": r.qty} for r in flows],
            "history": [{"day": r.day.isoformat(), "on_hand": r.on_hand_reconstructed, "censored": r.censored} for r in hist],
            "history_reconciled": all(r.reconciled_ok for r in hist) if hist else None,
            "risks": [{"risk_type": r["risk_type"], "explanation_key": r["explanation_key"], "params": r.get("params") or {}}
                      for r in evaluate_risks(conn) if r["variant_id"] == variant_id],
        }

    @router.get("/review")
    def review_list(reason: str | None = Query(None, max_length=40), query: PageQuery | None = Depends(optional_page_query), conn: Connection = Depends(conn_dep),
                    _p: Any = Depends(require())) -> dict[str, Any]:
        """Every open item, or, with ``page`` (feature 023), the ones that match, sorted and paged; ``count`` is then the number of matches."""
        items = list_open(conn)
        shown = skus_of(conn, [i.variant_id for i in items])
        count, paged = len(items), {}
        if query is not None:
            names = {r.external_id: r.name for r in conn.execute(select(variants.c.external_id, variants.c.name)).all()}
            items, info = paginate(items, query, key=lambda i: i.external_id, sku=lambda i: shown.get(i.variant_id), search=lambda i: (shown.get(i.variant_id), names.get(i.variant_id)),
                                   keep=lambda i: reason in (None, i.reason),
                                   sorts={"sku": lambda i: shown.get(i.variant_id), "reason": lambda i: i.reason, "quantity": lambda i: i.quantity, "created": lambda i: i.created_at})
            count, paged = info["total"], {"page_info": info}
        return {"count": count, **paged, "items": [
            {"id": i.external_id, "variant_id": i.variant_id, "sku": shown.get(i.variant_id), "reason": i.reason, "quantity": i.quantity,
             "created_at": i.created_at_raw, "codes": i.codes} for i in items]}

    @router.post("/review/decisions")
    def review_decide(body: DecisionBody, conn: Connection = Depends(conn_dep), principal: Any = Depends(require("buyer"))) -> dict[str, Any]:
        try:
            n = decide(conn, body.ids, body.decision, principal.subject)
        except ReviewError as exc:
            raise HTTPException(409, error_code(exc)) from exc
        rebuild(conn)  # released movements enter the series immediately; ignored ones stay out
        return {"decided": n}

    @router.put("/products/{sku}/criticality")
    def criticality(sku: str, body: CriticalityBody, conn: Connection = Depends(conn_dep), principal: Any = Depends(require("buyer"))) -> dict[str, Any]:
        try:
            _vid, product_id, shown = resolve_sku(conn, sku)          # people use the SKU; the product id stays inside
            if product_id is None:
                raise SkuError("sku_unknown")
            changed = set_critical(conn, product_id, body.critical, principal.subject)
        except SkuError as exc:
            raise HTTPException(422, exc.code) from exc
        except CriticalityError as exc:
            raise HTTPException(404, error_code(exc)) from exc
        return {"sku": shown, "clinical_critical": body.critical, "changed": changed}

    @router.get("/service-levels")
    def service_levels(conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        return {"history": history(conn)}

    @router.get("/export/series")
    def export_series(through_day: date | None = None, conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        """Per-variant daily demand with segment and service-level target: the forecast job's only input."""
        series = load_series(conn, through_day)
        segs = {r.variant_id: r for r in conn.execute(select(product_segments)).all()}
        prod = {r.external_id: r for r in conn.execute(select(variants.c.external_id, variants.c.product_id, variants.c.sku)).all()}
        crit = {r.external_id for r in conn.execute(select(products.c.external_id).where(products.c.clinical_critical)).all()}
        now = datetime.now(UTC)
        excluded = excluded_days(conn)
        out = []
        for s in series:
            seg = segs.get(s.variant_id)
            pid = prod[s.variant_id].product_id if s.variant_id in prod else None
            out.append({
                "variant_id": s.variant_id, "sku": prod[s.variant_id].sku if s.variant_id in prod else None,   # additive (MMI-7): seed import resolves SKU here
                "product_id": pid, "price": str(s.price), "start_day": s.days[0].isoformat(),
                "demand": s.demand, "censored": s.censored,
                "provenance": provenance("erp_sync", s.variant_id),   # feature 018: only ERP-collected demand under a real id is observed
                "anomaly_excluded_days": len(excluded.get(s.variant_id, ())),
                "segment": {"abc": seg.abc, "xyz": seg.xyz, "pattern": seg.pattern, "forecast_eligible": seg.forecast_eligible,
                            "reasons": [r for r in seg.reason.split(",") if r], "config_version_id": seg.config_version_id} if seg else None,
                "service_level": str(effective_target(conn, pid or 0, seg.abc if seg else "C", seg.pattern if seg else "intermittent", pid in crit, now)),
                "clinical_critical": pid in crit})
        return {"through_day": series[0].days[-1].isoformat() if series else None, "count": len(out), "series": out, "rule_versions": rule_versions(conn)}

    @router.get("/export/stock")
    def export_stock(conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        """Per-variant stock, lots, classification and service-level target: the proposal inputs procurement-service cannot read directly."""
        now = datetime.now(UTC)
        newest = (select(stock_snapshots.c.variant_id, func.max(stock_snapshots.c.snapshot_date).label("day"))
                  .where(stock_snapshots.c.warehouse_id == ALL_WAREHOUSES).group_by(stock_snapshots.c.variant_id).subquery())
        snaps = {r.variant_id: r for r in conn.execute(select(stock_snapshots).join(newest, (newest.c.variant_id == stock_snapshots.c.variant_id)
                                                                                   & (newest.c.day == stock_snapshots.c.snapshot_date))
                                                         .where(stock_snapshots.c.warehouse_id == ALL_WAREHOUSES)).all()}   # each variant's own latest
        latest = max((s.snapshot_date for s in snaps.values()), default=None)
        segs = {r.variant_id: r for r in conn.execute(select(product_segments)).all()}
        crit = {r.external_id for r in conn.execute(select(products.c.external_id).where(products.c.clinical_critical)).all()}
        lots: dict[int, list[dict[str, Any]]] = {}
        for r in conn.execute(select(stock_lots).where(stock_lots.c.quantity > 0).order_by(stock_lots.c.variant_id, stock_lots.c.expiry_date)).all():
            lots.setdefault(r.variant_id, []).append({"warehouse_id": r.warehouse_id, "batch_number": r.batch_number, "quantity": r.quantity,
                                                      "expiry_date": r.expiry_date.isoformat() if r.expiry_date else None})
        out = []
        for v in conn.execute(select(variants, is_sold().label("sold")).where(variants.c.is_service.is_(False), variants.c.is_infinite_stock.is_(False))
                              .order_by(variants.c.external_id)).all():
            seg, snap = segs.get(v.external_id), snaps.get(v.external_id)
            if snap is None:                                   # never measured: left out, never reported as 0
                continue
            pid = v.product_id or 0
            out.append({
                "variant_id": v.external_id, "product_id": v.product_id, "sku": v.sku, "name": v.name, "pack_size": v.pack_size,
                "status": "active" if v.sold else "discontinued", "on_hand": snap.on_hand, "available": snap.available, "as_of": snap.snapshot_date.isoformat(),
                "lots": lots.get(v.external_id, []),
                "segment": None if seg is None else {"abc": seg.abc, "pattern": seg.pattern, "forecast_eligible": seg.forecast_eligible},
                "clinical_critical": v.product_id in crit,
                "service_level": str(effective_target(conn, pid, seg.abc if seg else "C", seg.pattern if seg else "intermittent", v.product_id in crit, now))})
        return {"snapshot_date": latest.isoformat() if latest else None, "count": len(out), "variants": out}

    @router.get("/sync-issues")
    def list_sync_issues(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), kind: str | None = Query(None, max_length=20),
                         query: PageQuery | None = Depends(optional_page_query), conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        """Feature 022: open, confirmed catalogue and stock problems, newest first; products named by SKU, never by id. With ``page`` (feature 023) searched, sorted and paged."""
        where = (sync_issues.c.resolved_at.is_(None), sync_issues.c.confirmed_at.is_not(None))
        total = conn.execute(select(func.count()).select_from(sync_issues).where(*where)).scalar_one()
        listed = (select(sync_issues, variants.c.sku, variants.c.name).outerjoin(variants, variants.c.external_id == sync_issues.c.variant_id).where(*where)
                  .order_by(sync_issues.c.last_seen_at.desc(), sync_issues.c.kind, sync_issues.c.entity, sync_issues.c.external_id, sync_issues.c.code))
        paged: dict[str, Any] = {}
        if query is None:
            rows = conn.execute(listed.limit(limit).offset(offset)).all()
        elif kind not in (None, *SYNC_KINDS):
            raise HTTPException(422, "request_invalid")
        else:
            rows, info = paginate(conn.execute(listed).all(), query, key=lambda r: (r.kind, r.entity, r.external_id, r.code), sku=lambda r: r.sku, search=lambda r: (r.sku, r.name),
                                  keep=lambda r: kind in (None, r.kind), sorts={"sku": lambda r: r.sku, "kind": lambda r: r.kind, "code": lambda r: r.code,
                                                                               "first_seen": lambda r: r.first_seen_at, "last_seen": lambda r: r.last_seen_at})
            total, paged = info["total"], {"page_info": info}
        iso = lambda dt: (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()   # noqa: E731
        return {"total": total, **paged, "items": [{"sku": r.sku, "kind": r.kind, "entity": r.entity, "code": r.code,
                                           "first_seen_at": iso(r.first_seen_at), "last_seen_at": iso(r.last_seen_at)} for r in rows]}

    @router.get("/receipts")
    def receipts(after_id: int = 0, limit: int = 1000, conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        """Supplier receipts (purchase_receipt movements) after a movement id, oldest first, for order reconciliation."""
        rows = conn.execute(select(stock_movements).where(stock_movements.c.reason == "purchase_receipt", stock_movements.c.quantity > 0,
                                                          stock_movements.c.external_id > after_id, stock_movements.c.quarantined.is_(False))
                            .order_by(stock_movements.c.external_id).limit(min(limit, 5000))).all()
        return {"receipts": [{"movement_id": r.external_id, "variant_id": r.variant_id, "qty": r.quantity,
                              "reference": r.reference_number if r.reference_number is not None else r.reference_id,
                              "batch_number": r.batch_number} for r in rows]}

    from api.dashboard import build_dashboard_router
    from api.demand_rules import build_rules_router
    from api.lots import build_lots_router
    from api.quality import build_quality_router
    from api.status import build_status_router

    router.include_router(build_dashboard_router(app, conn_dep))
    router.include_router(build_lots_router(app, conn_dep))
    router.include_router(build_rules_router(app, conn_dep))
    router.include_router(build_quality_router(app, conn_dep))
    router.include_router(build_status_router(app, conn_dep))
    return router
