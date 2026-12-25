"""Feature 022 (T051, SC-006): eight simulated nights of hourly runs with a catalogue inside the capacity formula.

The runs are those of the schedule `0 23,0-4 * * *` UTC (the 23:00 run falls outside the Madrid window in winter). The
allowance is small on purpose, so the work of one night spreads over several runs.
"""

import functools
import itertools
from datetime import UTC, date, datetime, timedelta

import job
import pytest
from db.tables import metadata, sync_runs
from fastapi.testclient import TestClient
from generator import GenerationConfig, generate
from siweb_mock.app import create_app
from siweb_mock.state import TOKEN
from sqlalchemy import create_engine, select

PER_HOUR = 150
FIRST_NIGHT = date(2026, 11, 4)            # the synthetic history ends the day before
NIGHTS = 8
HOURLY = (23, 0, 1, 2, 3, 4)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 3, 23, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def simulation(monkeypatch, tmp_path):
    data = generate(GenerationConfig(n_variants=200))
    app, clock, reads = create_app(data), Clock(), []
    db = tmp_path / "fresh.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)
    for k, v in {"MMI_SIWEB_BASE_URL": "http://mock.test", "MMI_ALLOW_HTTP": "1", "MMI_DATABASE_URL": f"sqlite:///{db}",
                 "MMI_BLOB_ROOT": str(tmp_path / "b"), "MMI_SIWEB_TOKEN": TOKEN, "MMI_SIWEB_REQUESTS_PER_HOUR": str(PER_HOUR)}.items():
        monkeypatch.setenv(k, v)
    for k in ("MMI_QUEUE_URL", "MMI_QUEUE_CONNECTION_STRING", "MMI_IGNORE_NIGHT_WINDOW"):
        monkeypatch.delenv(k, raising=False)

    def client(**kw):
        tc = TestClient(app, base_url="http://mock.test")
        original = tc.get

        def get(url, **g):
            reads.append((clock.now, str(url)))
            return original(url, **g)
        tc.get = get  # type: ignore[method-assign]
        return tc

    monkeypatch.setattr(job.httpx, "Client", client)
    monkeypatch.setattr(job, "ReaderClient", functools.partial(job.ReaderClient, sleep=clock.sleep))
    monkeypatch.setattr(job, "SlidingAllowance", functools.partial(job.SlidingAllowance, clock=clock))
    for name in ("MovementSync", "PerItemSync", "SnapshotSync"):
        monkeypatch.setattr(job, name, functools.partial(getattr(job, name), clock=clock))
    return eng, clock, reads, data


def last_success(eng, kind):
    with eng.connect() as c:
        rows = c.execute(select(sync_runs.c.finished_at).where(sync_runs.c.kind == kind, sync_runs.c.status == "committed")).scalars().all()
    return max((r if r.tzinfo else r.replace(tzinfo=UTC) for r in rows), default=None)


@pytest.mark.parametrize("per_hour", [PER_HOUR, 41])          # 41: about one night for all the details, so the two per-item kinds compete
def test_eight_nights_keep_every_kind_fresh_and_reread_each_detail_within_a_week(simulation, monkeypatch, per_hour):
    eng, clock, reads, data = simulation
    nights = NIGHTS if per_hour == PER_HOUR else 12
    if per_hour != PER_HOUR:
        monkeypatch.setenv("MMI_SIWEB_REQUESTS_PER_HOUR", "2000")               # the first load is over after one night
    for night in range(nights):
        if night == 1:
            monkeypatch.setenv("MMI_SIWEB_REQUESTS_PER_HOUR", str(per_hour))
        day = FIRST_NIGHT + timedelta(days=night)
        for hour in HOURLY:
            clock.now = datetime.combine(day - timedelta(days=1) if hour == 23 else day, datetime.min.time(), UTC).replace(hour=hour)
            assert job.run(list(job.KINDS), now=clock.now) == 0
        clock.now = datetime.combine(day, datetime.min.time(), UTC).replace(hour=5)
        if night == 0:
            continue                                                        # the first night loads the history
        for kind in ("warehouses", "products", "variants", "movements"):
            done = last_success(eng, kind)
            assert done is not None and clock.now - done <= timedelta(hours=30), (night, kind)
        with eng.connect() as c:
            frozen = c.execute(select(sync_runs.c.frozen_date_to).where(sync_runs.c.kind == "movements", sync_runs.c.status == "committed")
                               .order_by(sync_runs.c.started_at.desc())).scalars().first()
        assert frozen == (day - timedelta(days=1)).isoformat()             # movements reach the end of the previous day

    end = clock.now
    details, links = {}, {}
    for at, url in reads:
        path = url.split("?")[0]
        if "/inventory/variants/" in path and path.rstrip("/").split("/")[-1].isdigit():
            details.setdefault(int(path.rstrip("/").split("/")[-1]), []).append(at)
        if path.endswith("/suppliers"):
            links.setdefault(int(path.split("/")[-2]), []).append(at)
    assert set(details) == {v["id"] for v in data.variants}
    assert set(links) == {p["id"] for p in data.products if p["status"] == "active"}
    for vid, times in [*details.items(), *links.items()]:
        times = sorted(times)
        gaps = [b - a for a, b in itertools.pairwise(times)]
        assert all(g <= timedelta(days=7) for g in gaps) and end - times[-1] <= timedelta(days=7), vid
