"""Feature 022: open, confirm and resolve rows of ``sync_issues`` (data problems that are not movements).

Rules are in specs/022-siweb-api-data-extraction/data-model.md. Rows hold identifiers and fixed codes only.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from db.tables import sync_issues
from sqlalchemy import and_, insert, select, update
from sqlalchemy.engine import Connection


def _key(kind: str, entity: str, external_id: str, code: str) -> Any:
    c = sync_issues.c
    return and_(c.kind == kind, c.entity == entity, c.external_id == external_id, c.code == code)


def open_issue(conn: Connection, kind: str, entity: str, external_id: Any, code: str, variant_id: int | None = None,
               at: datetime | None = None, confirmed: bool = True) -> None:
    """Open (or reopen) an issue; ``confirmed=False`` leaves a new row hidden until a second consecutive sighting."""
    at, ext = at or datetime.now(UTC), str(external_id)
    row = conn.execute(select(sync_issues).where(_key(kind, entity, ext, code))).first()
    if row is None:
        conn.execute(insert(sync_issues).values(kind=kind, entity=entity, external_id=ext, code=code, variant_id=variant_id,
                                                first_seen_at=at, last_seen_at=at, confirmed_at=at if confirmed else None))
        return
    reopened = row.resolved_at is not None
    values: dict[str, Any] = {"last_seen_at": max(_aware(row.last_seen_at), at), "resolved_at": None, "variant_id": variant_id or row.variant_id}
    if reopened:
        values.update(first_seen_at=at, confirmed_at=at if confirmed else None)
    elif row.confirmed_at is None:
        values["confirmed_at"] = at                        # the second consecutive sighting confirms it
    conn.execute(update(sync_issues).where(_key(kind, entity, ext, code)).values(**values))


def resolve(conn: Connection, *where: Any, at: datetime | None = None) -> int:
    return conn.execute(update(sync_issues).where(sync_issues.c.resolved_at.is_(None), *where).values(resolved_at=at or datetime.now(UTC))).rowcount


def resolve_item(conn: Connection, kind: str, external_id: Any, codes: Iterable[str], at: datetime | None = None) -> int:
    """The next good record of the same item arrived."""
    c = sync_issues.c
    return resolve(conn, c.kind == kind, c.external_id == str(external_id), c.code.in_(list(codes)), at=at)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
