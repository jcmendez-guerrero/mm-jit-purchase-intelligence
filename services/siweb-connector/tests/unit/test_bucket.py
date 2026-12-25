from datetime import UTC, datetime, timedelta

import pytest
from client.reader import BudgetExhaustedError, ReaderClient
from db.tables import metadata, rate_budget_log
from ratelimit.bucket import MAX_WAIT_SECONDS, NightWindow, SlidingAllowance
from sqlalchemy import create_engine, func, select

T0 = datetime(2026, 12, 20, 1, 0, 30, tzinfo=UTC)


class Clock:
    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'b.db'}")
    metadata.create_all(eng)
    return eng


def take(allowance, n):
    return sum(allowance.try_acquire() for _ in range(n))


def test_default_budget_is_500_per_hour():
    assert SlidingAllowance().per_hour == 500


def test_the_hour_is_shared_by_two_processes_and_survives_a_restart(engine):
    clock = Clock()
    a, b = SlidingAllowance(500, engine, clock), SlidingAllowance(500, engine, clock)
    assert take(a, 300) == 300 and take(b, 300) == 200
    assert take(SlidingAllowance(500, engine, clock), 1) == 0                 # a retried job starts with nothing new
    with engine.connect() as c:
        assert c.execute(select(func.sum(rate_budget_log.c.used))).scalar_one() == 500


def test_never_more_than_500_in_any_60_minute_window(engine):
    clock, sent = Clock(), []
    allowance = SlidingAllowance(500, engine, clock)
    for _ in range(4 * 60 * 6):                                               # four hours, a try every 10 seconds, 8 at a time
        for _ in range(8):
            if allowance.try_acquire():
                sent.append(clock.now)
        clock.sleep(10)
    assert len(sent) > 1000
    for i, t in enumerate(sent):
        inside = [s for s in sent[i:] if s < t + timedelta(minutes=60)]
        assert len(inside) <= 500


def test_old_rows_are_deleted_when_a_run_starts(engine):
    clock = Clock()
    take(SlidingAllowance(500, engine, clock), 10)
    clock.sleep(3 * 3600)
    SlidingAllowance(500, engine, clock)
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(rate_budget_log)).scalar_one() == 0


def test_a_run_waits_at_most_15_minutes_then_reports_the_budget_as_exhausted(engine):
    clock = Clock()
    allowance = SlidingAllowance(500, engine, clock)
    take(allowance, 500)
    reader = ReaderClient(http=None, base_url="https://erp.example.test", allowlist=None, bucket=allowance, tokens=None,  # type: ignore[arg-type]
                          sleep=clock.sleep, wait_for_budget=True)
    with pytest.raises(BudgetExhaustedError):
        reader._take_budget()
    assert MAX_WAIT_SECONDS == 900 and clock.now - T0 <= timedelta(seconds=MAX_WAIT_SECONDS + 60)


def test_a_short_wait_is_waited_out(engine):
    clock = Clock(T0 + timedelta(minutes=50))
    early = SlidingAllowance(500, engine, Clock(T0))
    take(early, 500)                                                           # spent 50 minutes ago
    reader = ReaderClient(http=None, base_url="https://erp.example.test", allowlist=None, bucket=SlidingAllowance(500, engine, clock),  # type: ignore[arg-type]
                          tokens=None, sleep=clock.sleep, wait_for_budget=True)
    reader._take_budget()
    assert timedelta(minutes=10) <= clock.now - (T0 + timedelta(minutes=50)) <= timedelta(minutes=15)


def test_night_window_uses_madrid_local_time():
    w = NightWindow()
    assert w.is_open(datetime(2026, 11, 4, 2, 0, tzinfo=UTC))   # 03:00 CET
    assert not w.is_open(datetime(2026, 11, 4, 13, 0, tzinfo=UTC))
    assert w.is_open(datetime(2026, 11, 4, 0, 30, tzinfo=UTC))      # 01:30 CET
    assert not w.is_open(datetime(2026, 11, 4, 23, 30, tzinfo=UTC))  # 00:30 CET, before the window
    assert w.is_open(datetime(2026, 7, 4, 23, 30, tzinfo=UTC))      # 01:30 CEST, summer
    assert not w.is_open(datetime(2026, 7, 4, 4, 30, tzinfo=UTC))   # 06:30 CEST
