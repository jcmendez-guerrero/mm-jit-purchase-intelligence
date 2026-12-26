"""Search, sort and page over the rows a service has already built (feature 023, research R5 and R8). One set of rules for every list:

records with a value first, then records without one, then unlimited stock, in both directions; ties by SKU, then by an internal key that is never returned.
shortcut: works in memory, move the search and sort of a list to SQL when it misses one second on the large dataset (tests/test_paging_scale.py).
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Query

PAGE_SIZES = (25, 50, 100, 200)
UNLIMITED = object()          # returned by a sort key for unlimited stock: goes after the records without a value



@dataclass(frozen=True)
class PageQuery:
    q: str | None = None
    sort: str | None = None
    order: str | None = None
    page: int = 1
    page_size: int = 50
    version: str | None = None

    def params(self) -> dict[str, str | int]:
        """The query to forward to another service."""
        return {k: v for k, v in vars(self).items() if v is not None}


def _invalid() -> HTTPException:
    return HTTPException(422, "request_invalid")


def checked(q: str | None, sort: str | None, order: str | None, page: int, page_size: int, version: str | None) -> PageQuery:
    q = None if q is None else q.strip()
    if q is not None and not (2 <= len(q) <= 60 and q.isprintable()):
        raise _invalid()
    if order not in (None, "asc", "desc") or (order is not None and sort is None) or page < 1 or page_size not in PAGE_SIZES:
        raise _invalid()
    return PageQuery(q, sort, (order or "asc") if sort else None, page, page_size, version)


def page_query(q: str | None = Query(None, max_length=80), sort: str | None = Query(None, max_length=20), order: str | None = Query(None, max_length=4),
               page: int = Query(1, ge=1, le=1_000_000), page_size: int = Query(50), version: str | None = Query(None, max_length=40)) -> PageQuery:
    """FastAPI dependency of the ``/page`` endpoints."""
    return checked(q, sort, order, page, page_size, version)


def optional_page_query(q: str | None = Query(None, max_length=80), sort: str | None = Query(None, max_length=20), order: str | None = Query(None, max_length=4),
                        page: int | None = Query(None, ge=1, le=1_000_000), page_size: int = Query(50), version: str | None = Query(None, max_length=40)) -> PageQuery | None:
    """For the endpoints that answer as before unless ``page`` is present."""
    return None if page is None else checked(q, sort, order, page, page_size, version)


def fold(text: Any) -> str:
    """Lower case without accents, for searching and ordering."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c)).casefold()


def paginate[Row](rows: Iterable[Row], query: PageQuery, *, key: Callable[[Row], Any], sku: Callable[[Row], str | None] = lambda _r: None,
             search: Callable[[Row], Iterable[str | None]] | None = None, sorts: Mapping[str, Callable[[Row], Any]] | None = None,
             keep: Callable[[Row], bool] | None = None) -> tuple[list[Row], dict[str, Any]]:
    """The rows of one page and its ``page_info.v1``. Without ``sort`` the order of ``rows`` stays. ``sorts`` holds only the keys this role may use."""
    every = list(rows)
    if query.sort is not None and query.sort not in (sorts or {}):
        raise _invalid()
    found = [r for r in every if keep(r)] if keep else every
    if query.q is not None:
        if search is None:
            raise _invalid()
        needle = fold(query.q)
        found = [r for r in found if any(needle in fold(t) for t in search(r) if t)]
    if query.sort is not None and sorts is not None:
        value = sorts[query.sort]
        keyed = sorted(((value(r), r) for r in found), key=lambda p: (fold(sku(p[1]) or ""), key(p[1])))
        some = [p for p in keyed if p[0] is not None and p[0] is not UNLIMITED]
        some.sort(key=lambda p: fold(p[0]) if isinstance(p[0], str) else p[0], reverse=query.order == "desc")       # stable: ties keep the SKU order
        found = [r for _v, r in (*some, *(p for p in keyed if p[0] is None), *(p for p in keyed if p[0] is UNLIMITED))]
    version = hashlib.sha256("\n".join(str(key(r)) for r in found).encode()).hexdigest()[:16]
    page = min(query.page, max(1, -(-len(found) // query.page_size)))
    start = (page - 1) * query.page_size
    return found[start:start + query.page_size], {
        "total": len(found), "total_all": len(every), "page": page, "page_size": query.page_size, "sort": query.sort, "order": query.order,
        "version": version, "changed": query.version is not None and query.version != version}
