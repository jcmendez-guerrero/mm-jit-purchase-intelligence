"""T146 / T149: lots and supplier-cost collection across nights, and the connector relaying its events."""

import json

import job
from db.tables import metadata, outbox, sync_checkpoints, sync_runs
from fastapi.testclient import TestClient
from mmi_common.bus import InMemoryBus
from siweb_mock.app import create_app
from siweb_mock.state import TOKEN
from sqlalchemy import create_engine, select
from sync.per_item import PerItemSync


def run_night(make_reader, engine, store, kind, budget, app_holder=None):
    reader, app = make_reader(per_hour=budget)
    return PerItemSync(reader, engine, store, kind).run(), reader, app


def payload(store, engine):
    from db.tables import raw_payload_index

    with engine.connect() as c:
        return [json.loads(store.get(r.blob_uri)) for r in c.execute(select(raw_payload_index).order_by(raw_payload_index.c.fetched_at)).all()]


def test_lots_are_collected_across_nights_without_gaps_and_the_cycle_reconciles(make_reader, engine, store):
    results, seen = [], []
    for _ in range(40):
        res, _reader, app = run_night(make_reader, engine, store, "lots", budget=60)
        assert res.requests_used <= 60
        results.append(res)
        seen += res.record_ids
        if res.status == "committed":
            break
    all_variants = {v["id"] for v in app.state.mock.data.variants}
    assert len(results) >= 3 and results[-1].reconciled and [r.status for r in results[:-1]] == ["partial"] * (len(results) - 1)
    assert sorted(seen) == sorted(all_variants) and len(seen) == len(set(seen))
    docs = payload(store, engine)
    assert all(d["kind"] == "lots" for d in docs) and sum(len(d["records"]) for d in docs) >= len(all_variants)
    with engine.connect() as c:
        assert c.execute(select(sync_checkpoints.c.backfill_cursor).where(sync_checkpoints.c.kind == "lots")).scalar_one() is None      # next cycle starts fresh


def test_variants_without_lots_are_reported_so_inventory_can_clear_old_ones(make_reader, engine, store):
    res, _, app = run_night(make_reader, engine, store, "lots", budget=100_000)
    docs = payload(store, engine)
    with_lots = {lot["variant_id"] for lot in app.state.mock.data.lots}
    infinite = {v["id"] for v in app.state.mock.data.variants if v["is_infinite_stock"]}
    services = {v["id"] for v in app.state.mock.data.variants if v["product_id"] == app.state.mock.data.products[-1]["id"]}
    marked = {r["variant_id"] for r in docs[0]["records"] if r.get("quantity") == 0 and "batch_number" not in r}
    assert marked == ({v["id"] for v in app.state.mock.data.variants} - with_lots) | infinite | services and res.reconciled


def test_supplier_rows_are_collected_with_the_tax_identifier_stripped_before_storage(make_reader, engine, store):
    reader, app = make_reader(per_hour=100_000)
    app.state.mock.suppliers[1] = [{"id": 1, "product_id": 1, "contact_id": 9, "supplier_name": "Proveedor Sintetico", "supplier_cif": "A00000000",
                                    "purchase_cost_cents": 1000, "currency": "EUR", "lead_time_days": 3, "min_order_qty": 2, "is_preferred": True}]
    res = PerItemSync(reader, engine, store, "supplier_costs").run()
    blob = json.dumps(payload(store, engine))
    assert res.status == "committed" and "supplier_cif" not in blob and "A00000000" not in blob and '"contact_id": 9' in blob and '"product_id": 1' in blob


def test_a_second_cycle_starts_again_from_the_beginning(make_reader, engine, store):
    first, _, _ = run_night(make_reader, engine, store, "supplier_costs", budget=100_000)
    second, _, _ = run_night(make_reader, engine, store, "supplier_costs", budget=100_000)
    assert first.record_ids == second.record_ids and second.reconciled


def test_the_job_relays_committed_events_to_every_subscriber(monkeypatch, tmp_path):
    app = create_app()
    db = tmp_path / "j.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)
    for k, v in {"MMI_SIWEB_BASE_URL": "http://mock.test", "MMI_ALLOW_HTTP": "1", "MMI_DATABASE_URL": f"sqlite:///{db}", "MMI_BLOB_ROOT": str(tmp_path / "b"),
                 "MMI_SIWEB_TOKEN": TOKEN, "MMI_IGNORE_NIGHT_WINDOW": "1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(job.httpx, "Client", lambda **kw: TestClient(app, base_url="http://mock.test"))
    bus = InMemoryBus()
    assert job.run(["warehouses", "products"], enforce_window=False, bus=bus) == 0
    assert bus.depth("inventory-in") == 3 and bus.depth("procurement-in") == 2          # inventory also gets the run's status
    with eng.connect() as c:
        assert all(r.status == "sent" for r in c.execute(select(outbox)).all()) and len(c.execute(select(sync_runs)).all()) == 2
    assert {m.body["type"] for m in bus.receive("inventory-in", 10)} == {"siweb.sync.completed.v1", "siweb.sync.status.v1"}


def test_without_a_queue_the_events_stay_in_the_outbox_and_the_skip_is_logged(monkeypatch, tmp_path, caplog):
    import logging

    app = create_app()
    db = tmp_path / "k.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)
    for k, v in {"MMI_SIWEB_BASE_URL": "http://mock.test", "MMI_ALLOW_HTTP": "1", "MMI_DATABASE_URL": f"sqlite:///{db}", "MMI_BLOB_ROOT": str(tmp_path / "b"),
                 "MMI_SIWEB_TOKEN": TOKEN}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MMI_QUEUE_CONNECTION_STRING", raising=False)
    monkeypatch.delenv("MMI_QUEUE_URL", raising=False)
    monkeypatch.setattr(job.httpx, "Client", lambda **kw: TestClient(app, base_url="http://mock.test"))
    with caplog.at_level(logging.WARNING, logger="siweb-connector.job"):
        job.run(["warehouses"], enforce_window=False)
    assert "RELAY_SKIPPED" in caplog.text
    with eng.connect() as c:
        assert [r.status for r in c.execute(select(outbox)).all()] == ["pending", "pending"]   # sync completed + run status


def test_the_purge_kind_deletes_expired_payloads_without_any_erp_request(monkeypatch, tmp_path):
    from datetime import UTC, datetime, timedelta

    from db.tables import raw_payload_index
    from sqlalchemy import insert
    from storage.blob import LocalBlobStore

    app = create_app()
    db = tmp_path / "p.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)
    store = LocalBlobStore(tmp_path / "blobs")
    now = datetime.now(UTC)
    uris = {}
    for rid, age in (("old", 120), ("new", 5)):
        fetched = now - timedelta(days=age)
        uris[rid] = store.put(f"raw/x/{rid}.json", b"{}", fetched + timedelta(days=90))
        with eng.begin() as c:
            c.execute(insert(sync_runs).values(id=rid, kind="x", status="committed", started_at=fetched))
            c.execute(insert(raw_payload_index).values(blob_uri=uris[rid], run_id=rid, sha256="0" * 64, fetched_at=fetched, expires_at=fetched + timedelta(days=90)))
    for k, v in {"MMI_SIWEB_BASE_URL": "http://mock.test", "MMI_ALLOW_HTTP": "1", "MMI_DATABASE_URL": f"sqlite:///{db}", "MMI_BLOB_ROOT": str(tmp_path / "blobs"),
                 "MMI_SIWEB_TOKEN": TOKEN}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(job.httpx, "Client", lambda **kw: TestClient(app, base_url="http://mock.test"))
    assert job.run(["purge"], enforce_window=False, bus=InMemoryBus()) == 0
    assert not store.exists(uris["old"]) and store.exists(uris["new"]) and app.state.mock.request_log == []


# --- feature 022: stock detail from GET /variants/{id} (T023) ------------------------------------------------------

def lot_docs(store, engine):
    return [d for d in payload(store, engine) if d["kind"] == "lots"]


def detail_requests(app):
    return [r["path"] for r in app.state.mock.request_log if r["path"].count("/") == 5 and r["path"].startswith("/api/public/inventory/variants/")]


def test_one_detail_request_per_variant_and_no_lot_or_stock_paths(make_reader, engine, store):
    res, _, app = run_night(make_reader, engine, store, "lots", budget=100_000)
    variants = app.state.mock.data.variants
    paths = [r["path"] for r in app.state.mock.request_log]
    assert sorted(detail_requests(app)) == sorted(f"/api/public/inventory/variants/{v['id']}" for v in variants)
    assert not [p for p in paths if p.endswith(("/lots", "/stock"))] and res.reconciled


def test_stock_levels_become_lot_records_in_two_warehouses_including_a_level_without_lot(make_reader, engine, store):
    _, _, app = run_night(make_reader, engine, store, "lots", budget=100_000)
    vid = app.state.mock.data.truth["planted_lot_variant"]
    recs = [r for d in lot_docs(store, engine) for r in d["records"] if r["variant_id"] == vid]
    assert len(recs) >= 3 and len({r["warehouse_id"] for r in recs}) >= 2
    assert all(set(r) == {"variant_id", "warehouse_id", "batch_number", "expiry_date", "on_hand", "reserved", "available"} for r in recs)
    assert any(r["batch_number"] is None and r["expiry_date"] is None for r in recs)
    assert len({r["expiry_date"] for r in recs if r["batch_number"] == "LOT-SYN-DUP"}) == 2
    details = lot_docs(store, engine)[0]["variant_details"]
    assert {d["variant_id"] for d in details} == {v["id"] for v in app.state.mock.data.variants}
    assert all(set(d) == {"variant_id", "product_id", "sku", "name", "price_tax_rate", "cost_tax_rate"} for d in details)


def test_unlimited_and_empty_zero_detail_emit_the_no_lots_marker(make_reader, engine, store):
    reader, app = make_reader(per_hour=100_000)
    infinite = next(v["id"] for v in app.state.mock.data.variants if v["is_infinite_stock"])
    empty = next(v["id"] for v in app.state.mock.data.variants if v["id"] not in {lot["variant_id"] for lot in app.state.mock.data.lots} and v["id"] != infinite)
    PerItemSync(reader, engine, store, "lots").run()
    markers = {r["variant_id"] for d in lot_docs(store, engine) for r in d["records"] if r.get("quantity") == 0 and "on_hand" not in r}
    assert {infinite, empty} <= markers


def test_unusable_detail_emits_nothing_and_a_missing_detail_is_skipped_with_an_issue(make_reader, engine, store):
    from db.tables import import_errors

    reader, app = make_reader(per_hour=100_000)
    vid = app.state.mock.data.truth["planted_lot_variant"]
    cfg = app.state.mock.config
    cfg.detail_overrides = {vid: {"stock_levels": [], "total_on_hand": 9}, 2: {"stock_levels": [{"warehouse_id": 1, "on_hand": None}]}, 3: None}
    res = PerItemSync(reader, engine, store, "lots").run()
    recs = [r for d in lot_docs(store, engine) for r in d["records"]]
    assert not [r for r in recs if r["variant_id"] in (vid, 2, 3)]
    codes = {(i["external_id"], i["code"]) for i in res.issues}
    assert codes >= {(str(vid), "unusable_stock_detail"), ("2", "unusable_stock_detail"), ("3", "detail_not_found")}
    assert res.status == "committed" and res.errors == len(res.issues)
    with engine.connect() as c:
        rows = {(r.external_id, r.error_code) for r in c.execute(select(import_errors)).all()}
    assert rows >= {(str(vid), "unusable_stock_detail"), ("3", "detail_not_found")}


def test_the_variant_list_is_read_once_per_cycle_even_over_several_runs(make_reader, engine, store):
    lists = 0
    for _ in range(40):
        res, _, app = run_night(make_reader, engine, store, "lots", budget=60)
        lists += sum(1 for r in app.state.mock.request_log if r["path"] == "/api/public/inventory/variants")
        if res.status == "committed":
            break
    pages = -(-len(app.state.mock.data.variants) // 200)
    assert res.status == "committed" and lists == pages
