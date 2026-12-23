"""Reference-list syncs and the job entrypoint (T045)."""

import job
from db.tables import metadata, outbox, sync_runs
from fastapi.testclient import TestClient
from siweb_mock.app import create_app
from siweb_mock.state import TOKEN
from sqlalchemy import create_engine, select
from sync.snapshot import SnapshotSync


def test_full_lists_reconcile_and_are_announced(make_reader, engine, store):
    reader, app = make_reader()
    data = app.state.mock.data
    expect = {"warehouses": len(data.warehouses), "products": len([p for p in data.products if p["status"] == "active"]),
              "variants": len(data.variants)}
    for kind, n in expect.items():
        res = SnapshotSync(reader, engine, store, kind).run()
        assert res.status == "committed" and res.reconciled and res.fetched == n
    with engine.connect() as c:
        assert len(c.execute(select(outbox)).all()) == 3


def test_partial_list_is_not_announced_or_reconciled(make_reader, engine, store):
    reader, _ = make_reader(per_hour=2)  # 200 variants per page: the list needs more requests than the budget
    res = SnapshotSync(reader, engine, store, "variants").run()
    assert res.status == "partial" and not res.reconciled
    with engine.connect() as c:
        assert c.execute(select(outbox)).all() == []
        assert c.execute(select(sync_runs.c.status)).scalar_one() == "partial"


def test_job_runs_all_kinds_against_the_mock(monkeypatch, tmp_path):
    app = create_app()
    db = tmp_path / "job.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)
    monkeypatch.setenv("MMI_SIWEB_BASE_URL", "http://mock.test")
    monkeypatch.setenv("MMI_ALLOW_HTTP", "1")
    monkeypatch.setenv("MMI_DATABASE_URL", f"sqlite:///{db}")
    monkeypatch.setenv("MMI_BLOB_ROOT", str(tmp_path / "blobs"))
    monkeypatch.setenv("MMI_SIWEB_TOKEN", TOKEN)
    monkeypatch.setattr(job.httpx, "Client", lambda **kw: TestClient(app, base_url="http://mock.test"))
    assert job.run(list(job.KINDS), enforce_window=False) == 0
    with eng.connect() as c:
        assert sorted(r.kind for r in c.execute(select(sync_runs)).all()) == ["lots", "movements", "products", "supplier_costs", "variants", "warehouses"]   # purge makes no ERP request and no run row


def test_job_exits_non_zero_when_the_token_is_rejected(monkeypatch, tmp_path):
    app = create_app()
    db = tmp_path / "job.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)
    for k, v in {"MMI_SIWEB_BASE_URL": "http://mock.test", "MMI_ALLOW_HTTP": "1", "MMI_DATABASE_URL": f"sqlite:///{db}",
                 "MMI_BLOB_ROOT": str(tmp_path / "b"), "MMI_SIWEB_TOKEN": "wrong"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(job.httpx, "Client", lambda **kw: TestClient(app, base_url="http://mock.test"))
    assert job.run(["warehouses"], enforce_window=False) == 1
    with eng.connect() as c:
        assert c.execute(select(sync_runs.c.status)).scalar_one() == "failed"


def test_job_rejects_unknown_kind():
    assert job.main(["job", "everything"]) == 2


def test_job_logs_the_markers_the_alerts_query(monkeypatch, tmp_path, caplog):
    import logging

    app = create_app()
    db = tmp_path / "m.db"
    metadata.create_all(create_engine(f"sqlite:///{db}"))
    for k, v in {"MMI_SIWEB_BASE_URL": "http://mock.test", "MMI_ALLOW_HTTP": "1", "MMI_DATABASE_URL": f"sqlite:///{db}",
                 "MMI_BLOB_ROOT": str(tmp_path / "b"), "MMI_SIWEB_TOKEN": TOKEN, "MMI_SIWEB_REQUESTS_PER_HOUR": "2"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(job.httpx, "Client", lambda **kw: TestClient(app, base_url="http://mock.test"))
    with caplog.at_level(logging.INFO, logger="siweb-connector.job"):
        job.run(["warehouses", "variants"], enforce_window=False)
    text = caplog.text
    assert "SYNC_OK kind=warehouses" in text and "QUOTA_DENIED kind=variants" in text
    monkeypatch.setenv("MMI_SIWEB_TOKEN", "wrong")
    monkeypatch.setenv("MMI_SIWEB_REQUESTS_PER_HOUR", "100")      # the hour is shared by runs (feature 022): the first spent its 2
    with caplog.at_level(logging.INFO, logger="siweb-connector.job"):
        job.run(["warehouses"], enforce_window=False)
    assert "SYNC_FAILED" in caplog.text


def test_stored_payloads_hold_only_the_fields_of_the_shapes_table(make_reader, engine, store):
    """Feature 022 (T024): no supplier_cif, notes, description or attributes; nothing outside contracts/erp-read-shapes.md."""
    import json

    from contract.shapes import OPTIONAL, REQUIRED
    from db.tables import raw_payload_index
    from sync.per_item import PerItemSync
    from sync.runner import MovementSync

    reader, app = make_reader()
    app.state.mock.data.products[0].update(description="Texto libre sintetico", attributes={"color": "x"})
    app.state.mock.suppliers[1] = [{"contact_id": 9, "supplier_name": "Proveedor Sintetico", "supplier_cif": "A00000000", "purchase_cost_cents": 1000}]
    for kind in ("products", "variants"):
        SnapshotSync(reader, engine, store, kind).run()
    PerItemSync(reader, engine, store, "supplier_costs", max_items=3).run()
    MovementSync(reader, engine, store).run()
    with engine.connect() as c:
        docs = [json.loads(store.get(r.blob_uri)) for r in c.execute(select(raw_payload_index)).all()]
    extra = {"supplier_costs": {"product_id"}, "movements": {"has_note"}}
    for d in docs:
        allowed = REQUIRED[d["kind"]].keys() | OPTIONAL[d["kind"]].keys() | extra.get(d["kind"], set())
        assert all(set(r) <= allowed for r in d["records"]), (d["kind"], {k for r in d["records"] for k in r} - allowed)
    blob = json.dumps(docs)
    assert not any(w in blob for w in ('"supplier_cif"', '"notes"', '"description"', '"attributes"', "A00000000", "Texto libre"))


def test_a_malformed_list_row_is_kept_out_and_recorded_with_its_identifier_only(make_reader, engine, store):
    from db.tables import import_errors

    reader, app = make_reader()
    app.state.mock.data.products[0]["product_type"] = None
    res = SnapshotSync(reader, engine, store, "products").run()
    pid = app.state.mock.data.products[0]["id"]
    assert res.status == "committed" and res.reconciled and pid not in res.record_ids
    assert res.issues == [{"kind": "products", "entity": "product", "external_id": str(pid), "code": "malformed_record"}]
    with engine.connect() as c:
        assert [(r.external_id, r.error_code) for r in c.execute(select(import_errors)).all()] == [(str(pid), "malformed_record")]
