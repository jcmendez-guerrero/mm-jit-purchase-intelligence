"""Queue dispatch by event type: routing, dedup, poison and retry behaviour."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from mmi_common.blobs import BlobNotFoundError
from mmi_common.bus import POISON_SUFFIX, InMemoryBus, StorageQueueBus, new_envelope
from mmi_common.busfactory import bus_from_env
from mmi_common.dispatch import RejectMessageError, consume_queue
from mmi_common.outbox import inbox_table
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, event, insert, select

CID = "7d3b7c3e-1c0e-4f6a-9d58-0c7a1a2b3c4d"


class Blobs:
    def __init__(self):
        self.store = {}
        self.error = None

    def get(self, uri):
        if self.error is not None:
            raise self.error
        if uri not in self.store:
            raise BlobNotFoundError("missing payload")
        return self.store[uri]


@pytest.fixture
def env():
    md = MetaData()
    inbox = inbox_table(md)
    seen = Table("seen", md, Column("n", Integer, primary_key=True, autoincrement=True), Column("kind", String(40)))
    eng = create_engine("sqlite://")

    @event.listens_for(eng, "connect")
    def _c(c, _):
        c.isolation_level = None

    @event.listens_for(eng, "begin")
    def _b(conn):
        conn.exec_driver_sql("BEGIN")

    md.create_all(eng)
    return eng, inbox, seen, InMemoryBus(), Blobs()


def send(bus, blobs, type_, body=None, age=timedelta(0), tamper=False, rid="r1"):
    data = json.dumps(body or {"x": 1}).encode()
    uri = f"mem://{type_}/{rid}/{len(blobs.store)}"
    blobs.store[uri] = data + (b" " if tamper else b"")
    env = new_envelope(type_, rid, data, uri, CID, occurred_at=datetime.now(UTC) - age)
    bus.send("q", env)
    return env


def handlers(seen, calls):
    def a(conn, env, payload):
        calls.append(("a", json.loads(payload)))
        conn.execute(insert(seen).values(kind="a"))

    def b(conn, env, payload):
        conn.execute(insert(seen).values(kind="b"))
        raise RejectMessageError

    return {"inventory.demand.updated.v1": a, "inventory.snapshot.created.v1": b}


def test_one_queue_routes_several_event_types_to_their_handlers(env):
    eng, inbox, seen, bus, blobs = env
    calls = []
    send(bus, blobs, "inventory.demand.updated.v1", {"v": 7})
    stats = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, calls))
    assert (stats.applied, stats.rejected) == (1, 0) and calls == [("a", {"v": 7})] and bus.depth("q") == 0


def test_duplicate_events_are_acknowledged_without_effect(env):
    eng, inbox, seen, bus, blobs = env
    e = send(bus, blobs, "inventory.demand.updated.v1")
    consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []))
    bus.send("q", e)
    stats = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []))
    assert stats.duplicates == 1 and stats.applied == 0
    with eng.connect() as c:
        assert len(c.execute(select(seen)).all()) == 1


def test_unknown_stale_tampered_and_rejected_messages_are_poisoned(env):
    eng, inbox, seen, bus, blobs = env
    send(bus, blobs, "forecast.completed.v1", {"run_id": "x", "input_hash": "h", "eligible_count": 1}, rid="unknown-type")
    send(bus, blobs, "inventory.demand.updated.v1", age=timedelta(days=7), rid="stale")
    send(bus, blobs, "inventory.demand.updated.v1", tamper=True, rid="tampered")
    send(bus, blobs, "inventory.snapshot.created.v1", rid="handler-rejects")
    stats = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []))
    assert stats.rejected == 4 and stats.applied == 0 and bus.depth("q") == 0 and bus.depth("q" + POISON_SUFFIX) == 4
    with eng.connect() as c:
        assert c.execute(select(seen)).all() == [] and c.execute(select(inbox)).all() == []      # the rejecting handler's work was rolled back


def test_a_failing_handler_rolls_back_and_leaves_the_message_for_retry(env):
    eng, inbox, seen, bus, blobs = env

    def boom(conn, env_, payload):
        conn.execute(insert(seen).values(kind="partial"))
        raise RuntimeError("db hiccup")

    send(bus, blobs, "inventory.demand.updated.v1")
    stats = consume_queue(eng, bus, blobs, "q", inbox, {"inventory.demand.updated.v1": boom})
    assert stats.failed == 1 and bus.depth("q") == 1
    with eng.connect() as c:
        assert c.execute(select(seen)).all() == [] and c.execute(select(inbox)).all() == []
    stats = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []))
    assert stats.applied == 1


def test_a_missing_or_foreign_payload_is_poisoned(env):
    eng, inbox, seen, bus, blobs = env
    e = send(bus, blobs, "inventory.demand.updated.v1")
    del blobs.store[e["payload_ref"]["uri"]]
    stats = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []))
    assert stats.rejected == 1 and bus.depth("q" + POISON_SUFFIX) == 1


@pytest.mark.parametrize("error", [ConnectionError("network"), PermissionError("denied"), TimeoutError("slow"), RuntimeError("throttled")])
def test_a_temporary_read_error_leaves_the_message_for_retry(env, error, caplog):
    eng, inbox, seen, bus, blobs = env
    send(bus, blobs, "inventory.demand.updated.v1")
    blobs.error = error
    stats = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []))
    assert stats.failed == 1 and stats.rejected == 0 and bus.depth("q") == 1 and bus.depth("q" + POISON_SUFFIX) == 0
    assert "POISON_MESSAGE" not in caplog.text
    with eng.connect() as c:
        assert c.execute(select(inbox)).all() == []
    blobs.error = None
    assert consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, [])).applied == 1


def test_a_data_event_outlives_any_number_of_read_failures_and_ends_at_its_age_limit(env):
    eng, inbox, seen, bus, blobs = env
    send(bus, blobs, "inventory.demand.updated.v1")
    blobs.error = ConnectionError("network")
    for _ in range(50):
        consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []))
    assert bus.depth("q") == 1 and bus.depth("q" + POISON_SUFFIX) == 0
    late = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []), now=datetime.now(UTC) + timedelta(days=5, hours=23))
    assert late.failed == 1 and bus.depth("q") == 1
    old = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []), now=datetime.now(UTC) + timedelta(days=6, minutes=1))
    assert old.rejected == 1 and bus.depth("q" + POISON_SUFFIX) == 1


def test_a_handler_keeps_its_full_delivery_limit_after_read_failures(env):
    eng, inbox, _seen, bus, blobs = env

    def boom(conn, env_, payload):
        raise RuntimeError("bug")

    send(bus, blobs, "inventory.demand.updated.v1")
    blobs.error = ConnectionError("network")
    for _ in range(7):
        consume_queue(eng, bus, blobs, "q", inbox, {"inventory.demand.updated.v1": boom})
    blobs.error = None
    depths = []
    for _ in range(5):
        consume_queue(eng, bus, blobs, "q", inbox, {"inventory.demand.updated.v1": boom})
        depths.append(bus.depth("q"))
    assert depths == [1, 1, 1, 1, 0] and bus.depth("q" + POISON_SUFFIX) == 1


def test_a_command_that_cannot_be_read_keeps_the_delivery_limit(env):
    eng, inbox, _seen, bus, blobs = env
    send(bus, blobs, "procurement.order.confirmed.v1")
    blobs.error = ConnectionError("network")
    for _ in range(5):
        consume_queue(eng, bus, blobs, "q", inbox, {"procurement.order.confirmed.v1": lambda *a: None})
    assert bus.depth("q") == 0 and bus.depth("q" + POISON_SUFFIX) == 1


def test_the_storage_queue_defers_with_a_new_message_that_waits_and_never_expires():
    calls = []

    class Client:
        def create_queue(self):
            pass

        def send_message(self, content, **kw):
            calls.append(("send", content, kw))

        def delete_message(self, *a):
            calls.append(("delete", *a))

    bus = StorageQueueBus(type("Svc", (), {"get_queue_client": lambda self, name: Client()})(), visibility_timeout=60)
    bus._pending["r"] = type("M", (), {"content": "{}", "id": "1", "pop_receipt": "p"})()
    bus.defer("q", "r")
    assert calls == [("send", "{}", {"visibility_timeout": 60, "time_to_live": -1}), ("delete", "1", "p")]      # sent before it is deleted


def test_data_events_are_accepted_for_six_days_and_other_events_for_one(env):
    eng, inbox, seen, bus, blobs = env
    send(bus, blobs, "inventory.demand.updated.v1", age=timedelta(days=5), rid="late-data")
    stats = consume_queue(eng, bus, blobs, "q", inbox, handlers(seen, []))
    assert stats.applied == 1
    assert validate_age("siweb.sync.completed.v1", timedelta(days=5, hours=23)) is None
    assert validate_age("siweb.sync.status.v1", timedelta(days=6, minutes=1)) == "rejected"
    assert validate_age("forecast.completed.v1", timedelta(days=5)) is None
    assert validate_age("procurement.proposal.generated.v1", timedelta(hours=25)) == "rejected"
    assert validate_age("procurement.cost.write_requested.v1", timedelta(minutes=61)) == "rejected"


def validate_age(type_, age):
    from mmi_common.bus import max_age_for

    return None if age <= max_age_for(type_) else "rejected"


def test_storage_queue_messages_never_expire():
    sent = []

    class Client:
        def create_queue(self):
            pass

        def send_message(self, content, **kw):
            sent.append(kw)

        def delete_message(self, *a):
            pass

    class Svc:
        def get_queue_client(self, name):
            return Client()

    bus = StorageQueueBus(Svc())
    bus.send("q", {"x": 1})
    bus._pending["r"] = type("M", (), {"content": "{}", "id": "1", "pop_receipt": "p"})()
    bus.poison("q", "r")
    assert sent == [{"time_to_live": -1}, {"time_to_live": -1}]


def test_bus_needs_configuration(monkeypatch):
    monkeypatch.delenv("MMI_QUEUE_CONNECTION_STRING", raising=False)
    monkeypatch.delenv("MMI_QUEUE_CONNECTION", raising=False)
    monkeypatch.delenv("MMI_QUEUE_URL", raising=False)
    with pytest.raises(RuntimeError):
        bus_from_env()
