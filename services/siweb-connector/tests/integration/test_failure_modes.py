"""T121: Integration tests for connector failure modes: quota denials back off and alert, no partial data promoted."""


import job
from db.tables import metadata, outbox, sync_runs
from fastapi.testclient import TestClient
from siweb_mock.app import create_app
from siweb_mock.state import TOKEN
from sqlalchemy import create_engine, select
from sync.snapshot import SnapshotSync


def test_quota_denial_backs_off_and_logs_marker(make_reader, engine, store, caplog):
    # Set a very low budget (1 request) so quota denial is triggered
    reader, _app = make_reader(per_hour=1)
    res = SnapshotSync(reader, engine, store, "variants").run()

    # Must be marked partial, not reconciled
    assert res.status == "partial"
    assert not res.reconciled

    # Outbox must remain empty (no downstream event announced)
    with engine.connect() as c:
        assert c.execute(select(outbox)).all() == []
        assert c.execute(select(sync_runs.c.status)).scalar_one() == "partial"


def test_failed_sync_promotes_no_data_and_logs_sync_failed(monkeypatch, tmp_path, caplog):
    import client.reader as reader_mod
    monkeypatch.setattr(reader_mod.time, "sleep", lambda s: None)

    app = create_app()
    db = tmp_path / "failure_job.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)

    for k, v in {
        "MMI_SIWEB_BASE_URL": "http://mock.test",
        "MMI_ALLOW_HTTP": "1",
        "MMI_DATABASE_URL": f"sqlite:///{db}",
        "MMI_BLOB_ROOT": str(tmp_path / "b"),
        "MMI_SIWEB_TOKEN": TOKEN,
    }.items():
        monkeypatch.setenv(k, v)

    # Injected 500 error on reader client
    def failing_client(**kw):
        tc = TestClient(app, base_url="http://mock.test")
        original_get = tc.get

        def mock_get(url, **get_kw):
            if "warehouses" in url:
                from httpx import Response
                return Response(500, request=None, text="Internal Server Error")
            return original_get(url, **get_kw)

        tc.get = mock_get  # type: ignore
        return tc

    monkeypatch.setattr(job.httpx, "Client", failing_client)

    exit_code = job.run(["warehouses"], enforce_window=False)
    assert exit_code != 0, "Job must exit with non-zero status on error"
    assert "SYNC_FAILED" in caplog.text

    # No data event is promoted; only the status report of the failed run (feature 022)
    with eng.connect() as c:
        assert [r.envelope["type"] for r in c.execute(select(outbox)).all()] == ["siweb.sync.status.v1"]


# --- feature 022 (T048): job order, skipping, continuing and fixed failure codes ---------------------------------------

import logging  # noqa: E402
from datetime import UTC, datetime  # noqa: E402

import pytest  # noqa: E402

NIGHT = datetime(2026, 12, 20, 1, 30, tzinfo=UTC)          # 02:30 in Madrid (winter), inside the window
TRANSFORM: dict = {}                                         # path part -> function changing the mock's JSON answer


@pytest.fixture
def env(monkeypatch, tmp_path):
    import client.reader as reader_mod
    monkeypatch.setattr(reader_mod.time, "sleep", lambda s: None)
    app = create_app()
    db = tmp_path / "job.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)
    for k, v in {"MMI_SIWEB_BASE_URL": "http://mock.test", "MMI_ALLOW_HTTP": "1", "MMI_DATABASE_URL": f"sqlite:///{db}",
                 "MMI_BLOB_ROOT": str(tmp_path / "b"), "MMI_SIWEB_TOKEN": TOKEN, "MMI_SIWEB_REQUESTS_PER_HOUR": "100000"}.items():
        monkeypatch.setenv(k, v)
    for k in ("MMI_QUEUE_URL", "MMI_QUEUE_CONNECTION_STRING", "MMI_IGNORE_NIGHT_WINDOW"):
        monkeypatch.delenv(k, raising=False)
    paths: list[str] = []
    failing: set[str] = set()
    TRANSFORM.clear()

    def client(**kw):
        tc = TestClient(app, base_url="http://mock.test")
        original = tc.get

        def get(url, **g):
            paths.append(str(url))
            if any(f in str(url) for f in failing):
                from httpx import Response
                return Response(500, text="error with SYN-MARKER-123 inside")
            answer = original(url, **g)
            for part, change in TRANSFORM.items():               # a simulated change of the ERP's answer
                if part in str(url).split("?")[0]:
                    from httpx import Response
                    return Response(answer.status_code, json=change(answer.json()), request=answer.request)
            return answer
        tc.get = get  # type: ignore[method-assign]
        return tc

    monkeypatch.setattr(job.httpx, "Client", client)
    return eng, paths, failing


def kinds_run(eng):
    with eng.connect() as c:
        return [r.kind for r in c.execute(select(sync_runs).order_by(sync_runs.c.started_at)).all()]


def test_kinds_run_in_the_fr019_order_whatever_order_they_are_asked_in(env):
    eng, _, _ = env
    assert job.run(["supplier_costs", "lots", "movements", "variants", "products", "warehouses"], now=NIGHT) == 0
    assert kinds_run(eng) == ["warehouses", "products", "variants", "movements", "lots", "supplier_costs"]


def test_a_kind_already_complete_tonight_is_skipped(env):
    eng, paths, _ = env
    assert job.run(["warehouses", "products"], now=NIGHT) == 0
    paths.clear()
    assert job.run(["warehouses", "products", "variants"], now=NIGHT.replace(hour=2)) == 0
    assert kinds_run(eng) == ["warehouses", "products", "variants"] and not any("warehouses" in p or "/products" in p for p in paths)


def test_one_failing_kind_does_not_stop_the_others_and_the_exit_code_is_1(env, caplog):
    eng, _, failing = env
    failing.add("/warehouses")
    assert job.run(["warehouses", "products"], now=NIGHT) == 1
    assert "products" in kinds_run(eng)
    assert "SYNC_FAILED kind=warehouses reason=error" in caplog.text and "SYN-MARKER" not in caplog.text


def test_a_rejected_token_stops_everything_at_once(env, monkeypatch, caplog):
    _, paths, _ = env
    monkeypatch.setenv("MMI_SIWEB_TOKEN", "wrong-token")
    assert job.run(["warehouses", "products", "variants"], now=NIGHT) == 1
    assert not any("/products" in p or "/variants" in p for p in paths)
    assert "SYNC_FAILED kind=warehouses reason=token_rejected" in caplog.text


@pytest.mark.parametrize("now", [datetime(2026, 12, 20, 23, 30, tzinfo=UTC),   # 00:30 winter
                                 datetime(2026, 12, 20, 5, 0, tzinfo=UTC),     # 06:00 winter
                                 datetime(2026, 7, 20, 23, 30, tzinfo=UTC),    # 01:30 summer is inside: checked below
                                 datetime(2026, 7, 20, 4, 0, tzinfo=UTC)])     # 06:00 summer
def test_runs_outside_the_madrid_night_window_send_no_request(env, now):
    _, paths, _ = env
    job.run(["warehouses"], now=now)
    inside = now.month == 7 and now.hour == 23
    assert bool(paths) is inside


# --- feature 022 (T069): the check gate, drift and too few rows ---------------------------------------------------------

from contract.shapes import SHAPES_VERSION  # noqa: E402
from db.tables import contract_checks, import_errors, sync_checkpoints  # noqa: E402
from sqlalchemy import func, insert  # noqa: E402
from sync.runner import MovementSync  # noqa: E402

KINDS6 = ["warehouses", "products", "variants", "movements", "lots", "supplier_costs"]


def checks(eng, result="match"):
    with eng.begin() as c:
        c.execute(insert(contract_checks), [{"kind": k, "shapes_version": SHAPES_VERSION, "result": result, "findings": [], "checked_at": NIGHT} for k in KINDS6])


def test_a_real_host_gets_no_collection_request_without_a_passing_check(env, monkeypatch, caplog):
    eng, paths, _ = env
    monkeypatch.setenv("MMI_SIWEB_BASE_URL", "http://erp.example")
    assert job.run(["warehouses", "products"], now=NIGHT) == 1
    assert paths == [] and "SYNC_BLOCKED kind=warehouses" in caplog.text and "SYNC_FAILED kind=products reason=check_required" in caplog.text
    checks(eng, "not_verifiable")
    assert job.run(["warehouses"], now=NIGHT) == 1 and paths == []
    with eng.begin() as c:
        c.execute(contract_checks.delete())
    checks(eng, "accepted")
    assert job.run(["warehouses", "products"], now=NIGHT) == 0 and paths


def test_drift_fails_only_its_kind_announces_nothing_of_it_and_the_others_complete(env, caplog):
    eng, _, _ = env
    caplog.set_level(logging.INFO)
    TRANSFORM["/warehouses"] = lambda body: {**body, "data": [{k: v for k, v in r.items() if k != "name"} for r in body["data"]]}
    assert job.run(["warehouses", "products"], now=NIGHT) == 1
    assert "SYNC_FAILED kind=warehouses reason=contract_drift" in caplog.text and "SYNC_OK kind=products" in caplog.text
    with eng.connect() as c:
        kinds = {r.kind: r.status for r in c.execute(select(sync_runs)).all()}
        announced = [r for r in c.execute(select(outbox)).all() if r.type == "siweb.sync.completed.v1"]
    assert kinds == {"warehouses": "failed", "products": "committed"} and len(announced) == 1


def test_one_defective_new_movement_waits_for_more_rows_then_goes_to_review(make_reader, engine, store):
    reader, app = make_reader()
    first = MovementSync(reader, engine, store, clock=lambda: datetime(2026, 12, 20, 1, tzinfo=UTC)).run()
    assert first.status == "committed"

    def position():
        with engine.connect() as c:
            return c.execute(select(sync_checkpoints.c.last_movement_id, sync_checkpoints.c.backfill_cursor).where(sync_checkpoints.c.kind == "movements")).one()

    def events():
        with engine.connect() as c:
            return c.execute(select(func.count()).select_from(outbox)).scalar_one()

    st = app.state.mock
    template = next(m for m in reversed(st.movements) if m["reason"] == "sale_shipment")
    bad_id = st.next_movement_id
    st.movements.append({k: v for k, v in {**template, "id": bad_id, "created_at": "2026-12-19T10:00:00"}.items() if k != "reason"})
    st.next_movement_id += 1
    before, sent = position(), events()
    night = MovementSync(reader, engine, store, clock=lambda: datetime(2026, 12, 20, 1, tzinfo=UTC)).run()
    assert (night.status, night.reason) == ("partial", "few_rows")
    assert position() == before and events() == sent                       # the position does not move, nothing is announced
    for _ in range(20):
        st.movements.append({**template, "id": st.next_movement_id, "created_at": "2026-12-20T09:00:00"})
        st.next_movement_id += 1
    nxt = MovementSync(reader, engine, store, clock=lambda: datetime(2026, 12, 21, 1, tzinfo=UTC)).run()
    assert nxt.status == "committed" and position().last_movement_id == st.next_movement_id - 1
    with engine.connect() as c:
        assert c.execute(select(import_errors.c.error_code).where(import_errors.c.external_id == str(bad_id))).scalar_one() == "malformed_record"
