"""T105: proposal, order and cost-write endpoints (contracts/bff-api.openapi.yaml). Called by api-bff on behalf of the user."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Protocol

from approvals.workflow import ApprovalError, UserDirectory, decide, is_approval_valid, submit
from audit.chain import record_refusal
from costs.margin import evaluate
from costs.writes import (
    OPEN_STATES,
    WriteError,
    approve_write,
    awaiting_other_buyer,
    cancel_write,
    list_visible,
    set_override,
    writer_view,
)
from db.tables import (
    approvals,
    inbound_orders,
    product_refs,
    proposal_lines,
    proposals,
    supplier_order_groups,
    suppliers,
)
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from mmi_common.errors import error_code
from mmi_common.paging import PageQuery, page_query, paginate
from mmi_common.time import get_correlation_id, set_correlation_id
from orders.confirm import ConfirmLine, OrderError, confirm_order
from proposals.edit import ConcurrencyError, EditError, LineConflictError, ProposalStateError, edit_line
from proposals.export import ExportError, export_proposal
from proposals.generate import ProposalConflictError, generate, store
from proposals.inputs import InputsUnavailableError
from proposals.model import ProposalInputs
from proposals.publisher import BlobWriter, proposal_generated
from pydantic import BaseModel, Field
from sku_labels import refs_by_product, shown, with_skus
from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine
from users.directory import DirectoryError, set_roles

from api.costs import get_engine


class InputsProvider(Protocol):
    def build(self, conn: Connection, today: date) -> ProposalInputs: ...


class LineEdit(BaseModel):
    qty: int | None = Field(default=None, ge=0)
    supplier_id: str | None = None


class ConfirmLineBody(BaseModel):
    line_id: str = Field(min_length=1, max_length=36)        # the proposal line: the browser never sends a Siweb id
    qty: int = Field(ge=0)
    cost_with_recargo: Decimal = Field(ge=0)


class OrderConfirmation(BaseModel):
    lines: list[ConfirmLineBody] = Field(min_length=1)
    erp_purchase_ref: int | None = None


USER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@:+-]{0,119}")


class RolesBody(BaseModel):
    roles: list[str] = Field(max_length=8)
    active: bool = True
    revision: int | None = Field(default=None, ge=0)        # the BFF role revision; stale mirrors are ignored


class OverrideBody(BaseModel):
    value: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    reason: str = Field(min_length=1, max_length=500)


class WriteApproval(BaseModel):
    acknowledge_variant_conflict: bool = False


RISK_GRAVITY = {"low": 0, "medium": 1, "high": 2}
EXPORT_ROLES = frozenset({"buyer", "approver", "admin"})


def _iso_week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _need(app: FastAPI, name: str) -> Any:
    obj = getattr(app.state, name, None)
    if obj is None:
        raise HTTPException(503, "not_configured")
    return obj


def _version(if_match: str | None, current: int) -> int:
    if if_match is None:
        return current
    try:
        return int(if_match.strip('"'))
    except ValueError as exc:
        raise HTTPException(400, "invalid_if_match") from exc


def _flags_view(flags: Any, names: dict[int, tuple[Any, Any]], supplier_names: dict[str, Any]) -> Any:
    """The proposal flags as people see them: a deferred line by SKU and product name (never the ERP ids), and the caps that bound by what they are, a supplier by name."""
    if not isinstance(flags, dict) or not flags.get("deferred"):
        return flags

    def cap(raw: str) -> dict[str, Any]:
        if raw.startswith("supplier:"):
            return {"kind": "supplier", "supplier_name": supplier_names.get(raw.removeprefix("supplier:"))}
        return {"kind": raw}

    deferred = [{"sku": names.get(int(d["variant_id"]), (None, None))[0], "product_name": names.get(int(d["variant_id"]), (None, None))[1],
                 "needed_qty": d.get("needed_qty"), "estimated_cost": d.get("estimated_cost"), "reason": d.get("reason"), "bound_by": [cap(b) for b in d.get("bound_by", [])]}
                for d in flags["deferred"]]
    notes = [n if not n.startswith("budget_bound:supplier:") else f"budget_bound:supplier:{supplier_names.get(n.removeprefix('budget_bound:supplier:'), '')}" for n in flags.get("notes", [])]
    return {**flags, "deferred": deferred, "notes": notes}


def _review_notes(p: Any, names: dict[int, tuple[Any, Any]]) -> list[dict[str, Any]]:
    """FR-014: the needed variants the plan could not source, with the SKU the user sees (never dropped silently)."""
    out = []
    for n in (p.flags or {}).get("notes") or []:
        if isinstance(n, str) and n.startswith("no_eligible_supplier:") and n.split(":", 1)[1].isdigit():
            vid = int(n.split(":", 1)[1])
            sku, name = names.get(vid, (None, None))
            out.append({"code": "no_eligible_supplier", "variant_id": vid, "sku": sku, "product_name": name})
    return out


def _lines(conn: Connection, proposal_id: str) -> list[Any]:
    return list(conn.execute(select(proposal_lines).where(proposal_lines.c.proposal_id == proposal_id).order_by(proposal_lines.c.variant_id)).all())


def _names(conn: Connection) -> tuple[dict[int, tuple[Any, Any]], dict[str, Any]]:
    """SKU and name by variant, and supplier names."""
    return ({r.variant_id: (r.sku, r.name) for r in conn.execute(select(product_refs.c.variant_id, product_refs.c.sku, product_refs.c.name)).all()},
            {r.id: r.name for r in conn.execute(select(suppliers.c.id, suppliers.c.name)).all()})


def line_json(r: Any, names: dict[int, tuple[Any, Any]], supplier_names: dict[str, Any]) -> dict[str, Any]:
    s = lambda v: str(Decimal(str(v)))  # noqa: E731
    return {"id": r.id, "variant_id": r.variant_id, "product_id": r.product_id, "supplier_id": r.supplier_id, "qty": r.qty,
            "sku": names.get(r.variant_id, (None, None))[0], "product_name": names.get(r.variant_id, (None, None))[1],
            "supplier_name": supplier_names.get(r.supplier_id),
            "unit_cost_with_recargo": s(r.unit_cost_with_recargo), "line_total": s(r.line_total), "forecast_or_policy": r.forecast_or_policy,
            "safety_stock": r.safety_stock, "constraints_applied": r.constraints_applied, "risk": r.risk, "confidence": r.confidence,
            "explanation": r.explanation, "alternatives_compared": r.alternatives_compared, "manual_override": r.manual_override, "topup": r.topup,
            "special_order_qty": r.special_order_qty}


def supplier_counts(supplier_ids: Iterable[str], supplier_names: dict[str, Any]) -> list[dict[str, Any]]:
    """How many lines each supplier has in the whole proposal or scenario, whatever the search and filters."""
    return [{"supplier_id": sid, "supplier_name": supplier_names.get(sid), "count": n} for sid, n in sorted(Counter(supplier_ids).items())]


def proposal_json(conn: Connection, p: Any, with_lines: bool = True) -> dict[str, Any]:
    lines = _lines(conn, p.id) if with_lines else []
    groups = conn.execute(select(supplier_order_groups).where(supplier_order_groups.c.proposal_id == p.id).order_by(supplier_order_groups.c.supplier_id)).all()
    last = conn.execute(select(approvals).where(approvals.c.proposal_id == p.id).order_by(approvals.c.id.desc()).limit(1)).first()
    confirmed = {r.supplier_id: r.confirmed_at for r in conn.execute(select(inbound_orders).where(inbound_orders.c.proposal_id == p.id)).all()}
    s = lambda v: str(Decimal(str(v)))  # noqa: E731
    names, supplier_names = _names(conn)
    return {
        "id": p.id, "week": p.week, "status": p.status, "version": p.version, "created_by": p.created_by, "last_edited_by": p.last_edited_by,
        "inputs_hash": p.inputs_hash, "rule_versions": p.rule_versions, "solver_status": p.solver_status, "flags": _flags_view(p.flags, names, supplier_names),
        "approval": None if last is None else {"approver": last.approver_id, "decision": last.decision, "version": last.proposal_version, "valid": is_approval_valid(conn, p.id)},
        "lines": [line_json(r, names, supplier_names) for r in lines],
        "review_notes": _review_notes(p, names),
        "terms_version_ids": p.terms_version_ids, "policy_version_ids": p.policy_version_ids, "dataset_version_id": p.dataset_version_id, "forecast_run_id": p.forecast_run_id,
        "total_cost": str(sum((Decimal(str(g.total_cost)) for g in groups), Decimal(0))),
        "supplier_groups": [{"supplier_id": g.supplier_id, "supplier_name": supplier_names.get(g.supplier_id), "subtotal": s(g.subtotal),
                             "discount": s(g.discount), "delivery_charge": s(g.delivery_charge), "total_cost": s(g.total_cost),
                             "expected_delivery_date": g.expected_delivery_date.isoformat() if g.expected_delivery_date else None, "minimum_status": g.minimum_status,
                             "free_delivery": g.free_delivery, "shortfall_options": g.shortfall_options,
                             "confirmed_at": confirmed[g.supplier_id].isoformat() if g.supplier_id in confirmed else None} for g in groups],
    }


def build_router(app: FastAPI) -> APIRouter:
    require: Callable[..., Any] = app.state.require_roles
    router = APIRouter()

    def conn_dep(engine: Engine = Depends(get_engine)) -> Iterator[Connection]:
        with engine.begin() as conn:
            yield conn

    def get_proposal(conn: Connection, proposal_id: str) -> Any:
        p = conn.execute(select(proposals).where(proposals.c.id == proposal_id)).first()
        if p is None:
            raise HTTPException(404, "unknown_proposal")
        return p

    @router.get("/proposals")
    def list_proposals(conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> list[dict[str, Any]]:
        return [{"id": p.id, "week": p.week, "status": p.status, "version": p.version, "created_by": p.created_by, "updated_at": p.updated_at.isoformat()}
                for p in conn.execute(select(proposals).order_by(proposals.c.created_at.desc())).all()]

    @router.post("/proposals", status_code=202)
    def generate_proposal(conn: Connection = Depends(conn_dep), principal: Any = Depends(require("buyer"))) -> dict[str, Any]:
        provider: InputsProvider = _need(app, "inputs_provider")
        writer: BlobWriter = _need(app, "blob_writer")
        today = datetime.now(UTC).date()
        try:
            inputs = provider.build(conn, today)
        except InputsUnavailableError as exc:
            raise HTTPException(503, exc.code) from exc
        try:
            pid = store(conn, generate(inputs), principal.subject, _iso_week(today), inputs.budget)
        except ProposalConflictError as exc:
            raise HTTPException(409, error_code(exc)) from exc
        p = get_proposal(conn, pid)
        proposal_generated(conn, writer, pid, p.week, p.version, get_correlation_id() or set_correlation_id())
        return {"id": pid, "status": p.status, "version": p.version}

    @router.get("/proposals/{proposal_id}")
    def read_proposal(proposal_id: str, lines: str | None = Query(default=None, pattern="^none$"), conn: Connection = Depends(conn_dep),
                      _p: Any = Depends(require())) -> dict[str, Any]:
        return proposal_json(conn, get_proposal(conn, proposal_id), with_lines=lines is None)

    @router.get("/proposals/{proposal_id}/lines")
    def lines_page(proposal_id: str, supplier_id: str | None = Query(default=None, max_length=36), risk: str | None = Query(default=None, pattern="^(low|medium|high)$"),
                   modified: bool | None = None, sku: str | None = Query(default=None, max_length=60), query: PageQuery = Depends(page_query), conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        lines = _lines(conn, get_proposal(conn, proposal_id).id)
        names, supplier_names = _names(conn)
        label = lambda r: names.get(r.variant_id, (None, None))  # noqa: E731
        rows, info = paginate(
            lines, query, key=lambda r: r.id, sku=lambda r: label(r)[0], search=label,
            sorts={"sku": lambda r: label(r)[0] or None, "name": lambda r: label(r)[1] or None, "qty": lambda r: r.qty, "unit_cost": lambda r: r.unit_cost_with_recargo,
                   "total": lambda r: r.line_total, "risk": lambda r: RISK_GRAVITY.get(r.risk)},
            keep=lambda r: (supplier_id is None or r.supplier_id == supplier_id) and (risk is None or r.risk == risk) and (modified is None or bool(r.manual_override) == modified)
            and (sku is None or label(r)[0] == sku))
        return {"page_info": info, "items": [line_json(r, names, supplier_names) for r in rows], "supplier_counts": supplier_counts((r.supplier_id for r in lines), supplier_names)}

    @router.patch("/proposals/{proposal_id}/lines/{line_id}")
    def patch_line(proposal_id: str, line_id: str, body: LineEdit, lines: str | None = Query(default=None, pattern="^none$"), if_match: str | None = Header(default=None), conn: Connection = Depends(conn_dep),
                   principal: Any = Depends(require("buyer"))) -> dict[str, Any]:
        p = get_proposal(conn, proposal_id)
        line = conn.execute(select(proposal_lines).where(proposal_lines.c.id == line_id, proposal_lines.c.proposal_id == proposal_id)).first()
        if line is None:
            raise HTTPException(404, "unknown_line")
        try:
            res = edit_line(conn, proposal_id, line.variant_id, _version(if_match, p.version), principal.subject, qty=body.qty, supplier_id=body.supplier_id)
        except LineConflictError as exc:                 # T008: recorded and answered (not raised), so the refusal survives the request's transaction
            record_refusal(conn, principal.subject, "proposal.refused", "proposal", proposal_id, error_code(exc), 409)
            return JSONResponse(status_code=409, content={"detail": error_code(exc)})
        except (ConcurrencyError, ProposalStateError) as exc:
            raise HTTPException(409, error_code(exc)) from exc
        except EditError as exc:
            raise HTTPException(422, exc.code) from exc
        out = proposal_json(conn, get_proposal(conn, proposal_id), with_lines=lines is None)
        out["warnings"] = res.warnings
        if res.uncovered:
            out["uncovered_special_orders"] = [{"order_id": u["order_id"], "qty": u["qty"], "registered_at": u["registered_at"]} for u in res.uncovered]
        return out

    @router.post("/proposals/{proposal_id}/submit")
    def submit_proposal(proposal_id: str, if_match: str | None = Header(default=None), conn: Connection = Depends(conn_dep),
                        principal: Any = Depends(require("buyer"))) -> dict[str, Any]:
        directory = _need(app, "user_directory")
        users: UserDirectory = directory.bind(conn) if hasattr(directory, "bind") else directory
        p = get_proposal(conn, proposal_id)
        try:
            submit(conn, proposal_id, principal.subject, _version(if_match, p.version), users)
        except (ConcurrencyError, ProposalStateError) as exc:
            raise HTTPException(409, error_code(exc)) from exc
        except ApprovalError as exc:
            raise HTTPException(409, exc.code) from exc
        return {"status": "submitted"}

    @router.post("/proposals/{proposal_id}/approve")
    def approve_proposal(proposal_id: str, if_match: str | None = Header(default=None), conn: Connection = Depends(conn_dep),
                         principal: Any = Depends(require("approver"))) -> dict[str, Any]:
        p = get_proposal(conn, proposal_id)
        try:
            decide(conn, proposal_id, principal, _version(if_match, p.version))
        except (ConcurrencyError, ProposalStateError) as exc:
            raise HTTPException(409, error_code(exc)) from exc
        except ApprovalError as exc:
            raise HTTPException(409 if exc.code == "proposal_has_deactivated_supplier" else 403, exc.code) from exc   # a state conflict, not a permission
        return {"status": "approved"}

    @router.get("/proposals/{proposal_id}/export")
    def export(proposal_id: str, format: str = Query(pattern="^(csv|xlsx)$"), supplier_id: str | None = None, conn: Connection = Depends(conn_dep),
              principal: Any = Depends(require())) -> Response:
        if not EXPORT_ROLES & set(principal.roles):      # T026 (FR-010): a viewer cannot export; the refusal is recorded and answered so it is kept
            record_refusal(conn, principal.subject, "proposal.refused", "proposal", proposal_id[:60], "auth_forbidden_role", 403)      # entity_id is 60 characters wide
            return JSONResponse(status_code=403, content={"detail": "auth_forbidden_role"})
        try:
            data = export_proposal(conn, proposal_id, format, principal.subject, supplier_id)
        except ExportError as exc:
            raise HTTPException(409 if exc.code in ("proposal_not_approved", "proposal_superseded") else 404, exc.code) from exc
        media = "text/csv; charset=utf-8" if format == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="pedido-{proposal_id[:8]}.{format}"'})

    @router.post("/proposals/{proposal_id}/orders/{supplier_id}/confirm", status_code=201)
    def confirm(proposal_id: str, supplier_id: str, body: OrderConfirmation, conn: Connection = Depends(conn_dep),
                principal: Any = Depends(require("buyer"))) -> dict[str, Any]:
        writer: BlobWriter = _need(app, "blob_writer")
        variants = {r.id: int(r.variant_id) for r in conn.execute(select(proposal_lines.c.id, proposal_lines.c.variant_id).where(
            proposal_lines.c.proposal_id == proposal_id, proposal_lines.c.supplier_id == supplier_id)).all()}
        if any(x.line_id not in variants for x in body.lines):
            raise HTTPException(409, "line_not_in_proposal")
        try:
            res = confirm_order(conn, proposal_id, supplier_id, [ConfirmLine(variants[x.line_id], x.qty, x.cost_with_recargo) for x in body.lines],
                                principal.subject, writer, erp_purchase_ref=body.erp_purchase_ref)
        except (OrderError, ProposalStateError) as exc:
            raise HTTPException(409, error_code(exc)) from exc
        return {"order_id": res.order_id, "warnings": res.warnings,
                "cost_writes": [{"id": w.request.id, "status": w.status, "warnings": w.warnings} for w in res.cost_writes if w.request is not None]}

    def tips_for(r: Any) -> dict[str, Any] | None:
        """Explanatory tips for the admin (FR-044): the cost that yields exactly 15 % and the cap, and the cap that applies."""
        if r.pvp_used is None:
            return None
        ev = evaluate(Decimal(str(r.proposed_value)), None if r.previous_siweb_value is None else Decimal(str(r.previous_siweb_value)), Decimal(str(r.pvp_used)))
        q = lambda v: str(v.quantize(Decimal("0.01")))  # noqa: E731
        return {"cap": str(ev.cap), "cost_at_minimum": q(ev.cost_at_minimum), "cost_at_cap": q(ev.cost_at_cap)}  # type: ignore[arg-type]

    def write_json(r: Any) -> dict[str, Any]:
        return {"id": r.id, "cost_id": r.cost_id, "product_id": r.product_id, "supplier_id": r.supplier_id, "trigger": r.trigger,
                "proposed_value": str(Decimal(str(r.proposed_value))), "previous_siweb_value": None if r.previous_siweb_value is None else str(Decimal(str(r.previous_siweb_value))),
                "status": r.status, "attempts": r.attempts, "last_error": r.last_error,
                "median_cost": None if r.median_cost is None else str(Decimal(str(r.median_cost)).quantize(Decimal("0.01"))), "lots": r.median_lot_refs or [],
                "pvp_used": None if r.pvp_used is None else str(Decimal(str(r.pvp_used)).quantize(Decimal("0.01"))), "pvp_source": "variant_price", "pvp_age_days": r.pvp_age_days,
                "margin_before": None if r.margin_before is None else str(Decimal(str(r.margin_before))),
                "margin_after": None if r.margin_after is None else str(Decimal(str(r.margin_after))), "rule_flags": r.rule_flags or [],
                "tips": tips_for(r), "override": None if r.override_value is None else {
                    "value": str(Decimal(str(r.override_value)).quantize(Decimal("0.01"))), "reason": r.override_reason, "by": r.override_by,
                    "at": r.override_at.isoformat() if r.override_at else None}}

    @router.get("/cost-writes")
    def cost_writes(conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> list[dict[str, Any]]:
        return with_skus(conn, [write_json(r) for r in list_visible(conn)])

    @router.get("/cost-writes/page")
    def cost_writes_page(status: str | None = Query(default=None, pattern=f"^({'|'.join(OPEN_STATES)})$"), query: PageQuery = Depends(page_query),
                         conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        requests = list_visible(conn)
        refs = refs_by_product(conn, (r.product_id for r in requests))
        supplier_names = {r.id: r.name for r in conn.execute(select(suppliers.c.id, suppliers.c.name)).all()}

        def label(r: Any) -> tuple[str | None, str | None]:
            ref = refs.get(r.product_id, [None])[0]
            return (None, None) if ref is None else (shown(ref.sku), shown(ref.name))

        rows, info = paginate(
            requests, query, key=lambda r: r.id, sku=lambda r: label(r)[0], search=label,
            sorts={"sku": lambda r: label(r)[0], "supplier": lambda r: supplier_names.get(r.supplier_id), "value": lambda r: r.proposed_value, "status": lambda r: r.status,
                   "created": lambda r: r.created_at}, keep=lambda r: status is None or r.status == status)
        return {"page_info": info, "items": with_skus(conn, [
            {**write_json(r), "sku": label(r)[0], "product_name": label(r)[1], "supplier_name": supplier_names.get(r.supplier_id),
             "created_at": (r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=UTC)).isoformat()} for r in rows])}

    @router.post("/cost-writes/{request_id}/approve", status_code=202)
    def approve_cost_write(request_id: str, body: WriteApproval | None = None, conn: Connection = Depends(conn_dep),
                           principal: Any = Depends(require("buyer"))) -> dict[str, Any]:
        writer: BlobWriter = _need(app, "blob_writer")
        try:
            r = approve_write(conn, request_id, principal, writer, bool(body and body.acknowledge_variant_conflict))
        except WriteError as exc:
            raise HTTPException(403 if exc.code in ("mfa_required", "not_a_buyer", "override_release_same_person") else 409, exc.code) from exc
        return write_json(r)

    @router.post("/cost-writes/{request_id}/override")
    def override_cost_write(request_id: str, body: OverrideBody, conn: Connection = Depends(conn_dep), principal: Any = Depends(require("admin"))) -> dict[str, Any]:
        try:
            r = set_override(conn, request_id, principal, body.value, body.reason)
        except WriteError as exc:
            raise HTTPException(404 if exc.code == "unknown_request" else 409 if exc.code.startswith("cannot_") else 422, exc.code) from exc
        return {**write_json(r), "awaiting_other_buyer": awaiting_other_buyer(conn, request_id)}

    @router.post("/cost-writes/{request_id}/cancel", status_code=204)
    def cancel(request_id: str, conn: Connection = Depends(conn_dep), principal: Any = Depends(require("buyer"))) -> None:
        try:
            cancel_write(conn, request_id, principal.subject)
        except WriteError as exc:
            raise HTTPException(409, exc.code) from exc

    @router.get("/internal/cost-writes/{request_id}")
    def internal_write(request_id: str, conn: Connection = Depends(conn_dep), _p: Any = Depends(require("cost-writer"))) -> dict[str, Any]:
        view = writer_view(conn, request_id)
        if view is None:
            raise HTTPException(404, "write_request_not_released")
        return view

    @router.put("/internal/users/{user_id}/roles")
    def mirror_roles(user_id: str, body: RolesBody, conn: Connection = Depends(conn_dep), principal: Any = Depends(require("bff"))) -> dict[str, Any]:
        if not USER_ID.fullmatch(user_id):
            raise HTTPException(422, "invalid_user_id")
        try:
            applied = set_roles(conn, user_id, body.roles, principal.subject, body.active, revision=body.revision)
        except DirectoryError as exc:
            raise HTTPException(422, "unknown_role") from exc
        return {"user_id": user_id, "roles": sorted(set(body.roles)), "active": body.active, "applied": applied}

    return router
