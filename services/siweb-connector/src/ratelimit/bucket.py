"""Request budget for the shared Siweb limit: a sliding 60-minute allowance (default 500) plus a night window.

Feature 022 (research R8): the allowance is stored in ``rate_budget_log``, one row per minute, so retries, manual runs and
the hourly runs share one hour. Without an engine (tests) it is kept in memory with the same rule.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from datetime import time as dtime
from typing import Any
from zoneinfo import ZoneInfo

from db.tables import rate_budget_log
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.engine import Engine

WINDOW = timedelta(minutes=60)
MAX_WAIT_SECONDS = 900          # a run waits at most 15 minutes for allowance, then saves its position and exits
LOCK_ID = 5_000_022             # PostgreSQL advisory lock: two runs never count the same free request


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class SlidingAllowance:
    per_hour: int = 500
    engine: Engine | None = None
    clock: Callable[[], datetime] = _now
    used: int = 0
    denied: int = 0
    _memory: dict[datetime, int] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if self.engine is not None:
            with self.engine.begin() as conn:            # old rows are deleted when a run starts
                conn.execute(delete(rate_budget_log).where(rate_budget_log.c.hour_bucket < self._first()))

    def _minute(self) -> datetime:
        return self.clock().astimezone(UTC).replace(second=0, microsecond=0)

    def _first(self) -> datetime:
        # 61 minute rows: any real 60-minute interval touches at most 61 of them, so it never holds more than per_hour
        return self._minute() - WINDOW

    def free(self) -> int:
        """Requests still free in the current window (the check command needs all of its 44 before it starts)."""
        first = self._first()
        if self.engine is None:
            spent = sum(n for m, n in self._memory.items() if m >= first)
        else:
            with self.engine.connect() as conn:
                spent = conn.execute(select(func.coalesce(func.sum(rate_budget_log.c.used), 0)).where(rate_budget_log.c.hour_bucket >= first)).scalar_one()
        return max(self.per_hour - int(spent), 0)

    def try_acquire(self) -> bool:
        minute, first = self._minute(), self._first()
        if self.engine is None:
            ok = sum(n for m, n in self._memory.items() if m >= first) < self.per_hour
            if ok:
                self._memory[minute] = self._memory.get(minute, 0) + 1
        else:
            with self.engine.begin() as conn:
                if conn.dialect.name == "postgresql":
                    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_ID})
                spent = conn.execute(select(func.coalesce(func.sum(rate_budget_log.c.used), 0)).where(rate_budget_log.c.hour_bucket >= first)).scalar_one()
                ok = spent < self.per_hour
                self._count(conn, minute, "used" if ok else "denied")
        self.used += ok
        self.denied += not ok
        return ok

    @staticmethod
    def _count(conn: Any, minute: datetime, column: str) -> None:
        row = conn.execute(select(rate_budget_log.c.hour_bucket).where(rate_budget_log.c.hour_bucket == minute)).first()
        if row is None:
            conn.execute(insert(rate_budget_log).values(hour_bucket=minute, used=int(column == "used"), denied=int(column == "denied")))
        else:
            conn.execute(update(rate_budget_log).where(rate_budget_log.c.hour_bucket == minute).values({column: rate_budget_log.c[column] + 1}))

    def seconds_until_available(self) -> float:
        """Until the oldest counted minute leaves the window (another may be needed after it)."""
        first = self._first()
        if self.engine is None:
            oldest = min((m for m, n in self._memory.items() if m >= first and n), default=None)
        else:
            with self.engine.connect() as conn:
                oldest = conn.execute(select(func.min(rate_budget_log.c.hour_bucket)).where(rate_budget_log.c.hour_bucket >= first,
                                                                                            rate_budget_log.c.used > 0)).scalar()
        if oldest is None:
            return 0.0
        oldest = oldest if oldest.tzinfo else oldest.replace(tzinfo=UTC)
        return max((oldest + WINDOW + timedelta(minutes=1) - self.clock()).total_seconds(), 1.0)


@dataclass(frozen=True)
class NightWindow:
    """Heavy jobs run only inside this local-time window (default 01:00-06:00 Europe/Madrid)."""

    start: dtime = dtime(1, 0)
    end: dtime = dtime(6, 0)
    tz: str = "Europe/Madrid"

    def is_open(self, now: datetime) -> bool:
        local = now.astimezone(ZoneInfo(self.tz)).time()
        if self.start <= self.end:
            return self.start <= local < self.end
        return local >= self.start or local < self.end
