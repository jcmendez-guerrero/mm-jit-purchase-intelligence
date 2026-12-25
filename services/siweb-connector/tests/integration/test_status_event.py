"""Feature 022 (T028): each job run, also a failed one, publishes siweb.sync.status.v1 with the six kinds."""

import json
from datetime import UTC, datetime
from pathlib import Path

import job
import jsonschema
import pytest
from db.tables import metadata, outbox
from fastapi.testclient import TestClient
from outbox.publisher import STATUS_EVENT, SYNC_KINDS, publish_status
from siweb_mock.app import create_app
from siweb_mock.state import TOKEN
from sqlalchemy import create_engine, select
from storage.blob import LocalBlobStore

SCHEMA = json.loads((Path(__file__).resolve().parents[4] / "packages/contracts/events/siweb.sync.status.v1.schema.json").read_text())["$defs"]["payload"]


def status_payloads(eng, store):
    with eng.connect() as c:
        envs = [r.envelope for r in c.execute(select(outbox)).all() if r.envelope["type"] == STATUS_EVENT]
    return [json.loads(store.get(e["payload_ref"]["uri"])) for e in envs]


@pytest.fixture
def env(monkeypatch, tmp_path):
    app = create_app()
    db = tmp_path / "s.db"
    eng = create_engine(f"sqlite:///{db}")
    metadata.create_all(eng)
    for k, v in {"MMI_SIWEB_BASE_URL": "http://mock.test", "MMI_ALLOW_HTTP": "1", "MMI_DATABASE_URL": f"sqlite:///{db}", "MMI_BLOB_ROOT": str(tmp_path / "b"),
                 "MMI_SIWEB_TOKEN": TOKEN, "MMI_SIWEB_REQUESTS_PER_HOUR": "100000"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MMI_QUEUE_URL", raising=False)
    monkeypatch.delenv("MMI_QUEUE_CONNECTION_STRING", raising=False)
    monkeypatch.setattr(job.httpx, "Client", lambda **kw: TestClient(app, base_url="http://mock.test"))
    return app, eng, LocalBlobStore(tmp_path / "b")


def test_a_run_publishes_a_valid_status_with_all_six_kinds(env):
    _, eng, store = env
    assert job.run(["warehouses", "lots"], enforce_window=False) == 0
    [doc] = status_payloads(eng, store)
    jsonschema.validate(doc, SCHEMA)
    kinds = {k["kind"]: k for k in doc["kinds"]}
    assert set(kinds) == set(SYNC_KINDS) and doc["part"] == doc["parts"] == 1
    assert kinds["warehouses"]["state"] == "committed" and kinds["warehouses"]["first_load_done"] and kinds["warehouses"]["last_success_at"]
    assert kinds["products"]["state"] == "never" and kinds["products"]["last_success_at"] is None
    assert kinds["lots"]["stored"] > 0 and kinds["lots"]["processed"] == kinds["lots"]["expected"]
    blob = json.dumps(doc)
    assert "Sintetico" not in blob and "price" not in blob and "notes" not in blob


def test_a_failed_run_also_publishes_its_status(env, monkeypatch):
    _, eng, store = env
    monkeypatch.setenv("MMI_SIWEB_TOKEN", "wrong-token")
    assert job.run(["warehouses", "products"], enforce_window=False) == 1
    [doc] = status_payloads(eng, store)
    jsonschema.validate(doc, SCHEMA)
    kinds = {k["kind"]: k for k in doc["kinds"]}
    assert (kinds["warehouses"]["state"], kinds["warehouses"]["reason"]) == ("failed", "token_rejected")


def test_issues_are_split_in_parts_of_500_and_none_is_lost(env):
    _, eng, store = env
    issues = [{"kind": "lots", "entity": "variant", "external_id": str(i), "variant_id": i, "code": "unusable_stock_detail"} for i in range(1, 1202)]
    with eng.begin() as c:
        publish_status(c, store, "run-1", datetime(2026, 12, 20, 2, 10, tzinfo=UTC), {}, issues, "7d3b7c3e-1c0e-4f6a-9d58-0c7a1a2b3c4d")
    docs = status_payloads(eng, store)
    for d in docs:
        jsonschema.validate(d, SCHEMA)
    assert sorted(d["part"] for d in docs) == [1, 2, 3] and {d["parts"] for d in docs} == {3}
    assert len({d["run_at"] for d in docs}) == 1 and sorted(int(i["external_id"]) for d in docs for i in d["issues"]) == list(range(1, 1202))
