"""Durable user roles for the BFF (US1, FR-001).

A role change, its hash-chained audit event and its mirror-outbox row are written in ONE transaction, so a change can
never exist without its audit trail or without being queued for procurement (which decides approval eligibility).
Refusals of authenticated requests are audited as well; anonymous refusals are not stored (a flood must not grow the table).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from audit import ChainCheck, verify_chain
from audit import append as append_audit
from mmi_common.paging import PageQuery
from sqlalchemy import ColumnElement, delete, func, insert, or_, select, update
from sqlalchemy.engine import Connection, Engine

from .tables import audit_events, role_mirror_outbox, user_roles

ROLES = ("viewer", "buyer", "approver", "admin", "shop")    # shop: "Tienda", special orders only (feature 022)
BACKOFF_BASE_SECONDS = 30
BACKOFF_CAP_SECONDS = 3600


class RoleError(Exception):
    """Carries a stable error code (see packages/contracts/errors/error_codes.json)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RoleRecord:
    user_id: str
    roles: tuple[str, ...]
    active: bool
    revision: int
    updated_by: str
    updated_at: datetime


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def _record(r: Any) -> RoleRecord:
    return RoleRecord(r.user_id, tuple(r.roles), bool(r.active), int(r.revision), r.updated_by, _aware(r.updated_at))


def _holders(conn: Connection, role: str, exclude: str | None = None) -> int:
    rows = conn.execute(select(user_roles.c.user_id, user_roles.c.roles).where(user_roles.c.active)).all()
    return sum(1 for r in rows if role in r.roles and r.user_id != exclude)


def _audit_where(actor: str | None, action: str | None, outcome: str | None, ts_from: datetime | None, ts_to: datetime | None) -> list[ColumnElement[bool]]:
    a = audit_events.c
    refused = a.action.like("%.refused")
    return [*([a.actor == actor] if actor else []), *([a.action == action] if action else []),
            *([refused] if outcome == "refused" else [~refused] if outcome == "allowed" else []),
            *([a.ts >= ts_from] if ts_from else []), *([a.ts <= ts_to] if ts_to else [])]


def _audit_item(r: Any) -> dict[str, Any]:
    """Only identifiers, codes and times are returned; the before/after bodies never leave the database."""
    refused = r.action.endswith(".refused")
    return {"id": r.id, "ts": _aware(r.ts).isoformat(), "actor": r.actor, "action": r.action, "entity": r.entity, "entity_id": r.entity_id,
            "outcome": "refused" if refused else "allowed", "reason_code": (r.after or {}).get("reason") if refused else None}


class RoleStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ---- reads ----
    def get(self, user_id: str) -> RoleRecord | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(user_roles).where(user_roles.c.user_id == user_id)).first()
        return _record(row) if row else None

    def list(self) -> list[RoleRecord]:
        with self.engine.connect() as conn:
            return [_record(r) for r in conn.execute(select(user_roles).order_by(user_roles.c.user_id)).all()]

    def approver_count(self) -> int:
        with self.engine.connect() as conn:
            return _holders(conn, "approver")

    # ---- writes ----
    def set_roles(self, user_id: str, roles: list[str], actor: str, active: bool = True, now: datetime | None = None,
                  expected_revision: int | None = None) -> RoleRecord:
        if any(r not in ROLES for r in roles):
            raise RoleError("roles_invalid")
        new_roles = sorted(set(roles))
        now = now or datetime.now(UTC)
        with self.engine.begin() as conn:
            before = conn.execute(select(user_roles).where(user_roles.c.user_id == user_id)).first()
            if expected_revision is not None and expected_revision != (before.revision if before else 0):
                raise RoleError("roles_conflict")
            for role, code in (("approver", "approval_fewer_than_two_approvers"), ("admin", "roles_last_admin")):
                current, others = _holders(conn, role), _holders(conn, role, exclude=user_id)
                projected = others + (1 if (role in new_roles and active) else 0)
                floor = 2 if role == "approver" else 1
                if projected < floor and projected < current:     # only a change that REDUCES the holders below the floor is refused
                    raise RoleError(code)
            revision = (before.revision + 1) if before else 1
            values = {"roles": new_roles, "active": active, "revision": revision, "updated_by": actor, "updated_at": now}
            if before is None:
                conn.execute(insert(user_roles).values(user_id=user_id, **values))
            else:
                conn.execute(update(user_roles).where(user_roles.c.user_id == user_id).values(**values))
            append_audit(conn, actor, "roles.changed", "user_roles", user_id,
                         before=None if before is None else {"roles": list(before.roles), "active": bool(before.active), "revision": before.revision},
                         after={"roles": new_roles, "active": active, "revision": revision}, now=now)
            conn.execute(insert(role_mirror_outbox).values(user_id=user_id, roles_snapshot=new_roles, active=active, revision=revision, status="pending", attempts=0,
                                                           next_attempt_at=now, created_at=now))
            return RoleRecord(user_id, tuple(new_roles), active, revision, actor, now)

    def replace_all(self, users: dict[str, list[str]], actor: str = "system") -> None:
        """Seeding and tests: replaces the registry without audit or mirror rows. Refused anywhere but SQLite."""
        self._sqlite_only()
        now = datetime.now(UTC)
        with self.engine.begin() as conn:
            conn.execute(delete(user_roles))
            for uid, roles in users.items():
                conn.execute(insert(user_roles).values(user_id=uid, roles=sorted(set(roles)), active=True, revision=1, updated_by=actor, updated_at=now))

    def seed_if_empty(self, users: dict[str, list[str]], actor: str = "system") -> bool:
        """Development seed: used only when the registry has no users at all."""
        if self.list():
            return False
        now = datetime.now(UTC)
        for uid, roles in users.items():
            self.set_roles(uid, roles, actor=actor, now=now)
        return True

    def reset_for_tests(self) -> None:
        self._sqlite_only()
        with self.engine.begin() as conn:
            conn.execute(delete(role_mirror_outbox))
            conn.execute(delete(audit_events))

    def _sqlite_only(self) -> None:
        if self.engine.dialect.name != "sqlite":
            raise RuntimeError("only available on the local SQLite stand-in, never on the real database")

    # ---- audit ----
    def record_refusal(self, actor: str, action: str, subject: str, before: Any = None, after: Any = None, now: datetime | None = None) -> None:
        with self.engine.begin() as conn:
            append_audit(conn, actor, action, "access" if action == "access.refused" else "user_roles", subject[:60], before=before, after=after, now=now)

    def record_action(self, actor: str, action: str, subject: str, after: Any = None, now: datetime | None = None) -> None:
        """An admin operation that is not a role change (a job re-run), in the same hash-chained log."""
        with self.engine.begin() as conn:
            append_audit(conn, actor, action, "admin_action", subject[:60], after=after, now=now)

    def audit_view(self, limit: int | None = None) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(audit_events).order_by(audit_events.c.id)).all()
        out = []
        for r in rows:
            after, before = r.after or {}, r.before or {}
            ok = r.action == "roles.changed"
            out.append({
                "timestamp": _aware(r.ts).isoformat(), "actor": r.actor, "action": r.action, "target_user": r.entity_id,
                "old_roles": before.get("roles", []), "new_roles": after.get("roles", []), "success": ok,
                "refusal_reason": None if ok else after.get("reason"),
            })
        return out[-limit:] if limit else out

    def audit_page(self, actor: str | None = None, action: str | None = None, outcome: str | None = None, ts_from: datetime | None = None,
                   ts_to: datetime | None = None, cursor: int | None = None, limit: int = 50) -> tuple[list[dict[str, Any]], int | None]:
        """Newest first, by cursor."""
        q = select(audit_events).where(*_audit_where(actor, action, outcome, ts_from, ts_to)).order_by(audit_events.c.id.desc())
        if cursor:
            q = q.where(audit_events.c.id < cursor)
        with self.engine.connect() as conn:
            rows = conn.execute(q.limit(limit + 1)).all()
        page = rows[:limit]
        return [_audit_item(r) for r in page], (page[-1].id if len(rows) > limit and page else None)

    def audit_numbered_page(self, query: PageQuery, upto: int | None = None, **filters: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """One numbered page and its ``page_info.v1``, counted and cut in SQL. ``upto`` (the ``version`` of the first page) keeps out entries that arrived later, so no page shifts."""
        c, where = audit_events.c.id, _audit_where(**filters)
        with self.engine.connect() as conn:
            newest = conn.execute(select(func.max(c)).where(*where)).scalar() or 0
            top = newest if upto is None else upto
            total = conn.execute(select(func.count()).select_from(audit_events).where(*where, c <= top)).scalar_one()
            total_all = conn.execute(select(func.count()).select_from(audit_events)).scalar_one() if where else total
            page = min(query.page, max(1, -(-total // query.page_size)))
            rows = conn.execute(select(audit_events).where(*where, c <= top).order_by(c if query.order == "asc" else c.desc())
                                .limit(query.page_size).offset((page - 1) * query.page_size)).all()
        return [_audit_item(r) for r in rows], {"total": total, "total_all": total_all, "page": page, "page_size": query.page_size, "sort": query.sort, "order": query.order,
                                                "version": str(top), "changed": newest > top}

    def refusals(self, paths: tuple[str, ...], limit: int, since: datetime | None = None, until: datetime | None = None) -> tuple[list[dict[str, Any]], int]:
        """The newest refused requests to these paths, for the policy history, and how many there are. The subject is stored as ``METHOD /path``."""
        a = audit_events.c
        where = [a.action == "access.refused", or_(*(a.entity_id.contains(f" {p}", autoescape=True) for p in paths)),
                 *([a.ts >= since] if since else []), *([a.ts < until] if until else [])]
        with self.engine.connect() as conn:
            total = conn.execute(select(func.count()).select_from(audit_events).where(*where)).scalar_one()
            rows = conn.execute(select(audit_events).where(*where).order_by(a.id.desc()).limit(limit)).all()
        return [_audit_item(r) for r in rows], total

    def verify_audit(self) -> ChainCheck:
        with self.engine.connect() as conn:
            return verify_chain(conn)

    # ---- mirror outbox ----
    def due_mirrors(self, now: datetime, limit: int = 100) -> list[Any]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(role_mirror_outbox).where(role_mirror_outbox.c.status == "pending").order_by(role_mirror_outbox.c.id).limit(limit * 5)).all()
        return [r for r in rows if r.next_attempt_at is None or _aware(r.next_attempt_at) <= now][:limit]

    def mark_sent(self, outbox_id: int, now: datetime) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(role_mirror_outbox).where(role_mirror_outbox.c.id == outbox_id).values(status="sent", sent_at=now, last_error_key=None))

    def mark_attempt_failed(self, outbox_id: int, now: datetime, error_key: str, max_attempts: int) -> None:
        with self.engine.begin() as conn:
            attempts = (conn.execute(select(role_mirror_outbox.c.attempts).where(role_mirror_outbox.c.id == outbox_id)).scalar() or 0) + 1
            delay = min(BACKOFF_BASE_SECONDS * (2 ** (attempts - 1)), BACKOFF_CAP_SECONDS)
            conn.execute(update(role_mirror_outbox).where(role_mirror_outbox.c.id == outbox_id).values(
                attempts=attempts, last_error_key=error_key, status="failed" if attempts >= max_attempts else "pending",
                next_attempt_at=now + timedelta(seconds=delay)))

    def requeue_failed(self, now: datetime | None = None, item_id: int | None = None) -> int:
        now = now or datetime.now(UTC)
        with self.engine.begin() as conn:
            cond = role_mirror_outbox.c.status == "failed"
            if item_id is not None:
                cond = cond & (role_mirror_outbox.c.id == item_id)
            res = conn.execute(update(role_mirror_outbox).where(cond).values(status="pending", attempts=0, next_attempt_at=now))
            return int(res.rowcount)

    def mirror_status(self, now: datetime | None = None, item_limit: int = 20) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        with self.engine.connect() as conn:
            counts = dict(conn.execute(select(role_mirror_outbox.c.status, func.count()).group_by(role_mirror_outbox.c.status)).all())
            open_rows = conn.execute(select(role_mirror_outbox).where(role_mirror_outbox.c.status.in_(("pending", "failed"))).order_by(role_mirror_outbox.c.id)).all()
        oldest = min((_aware(r.created_at) for r in open_rows if r.status == "pending"), default=None)
        return {
            "pending": counts.get("pending", 0), "failed": counts.get("failed", 0), "sent": counts.get("sent", 0),
            "oldest_pending_seconds": int((now - oldest).total_seconds()) if oldest else 0,
            "items": [{"id": r.id, "user_id": r.user_id, "status": r.status, "attempts": r.attempts, "last_error_key": r.last_error_key} for r in open_rows[:item_limit]],
        }
