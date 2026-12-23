import logging

import pytest
from fastapi.testclient import TestClient
from mmi_common.auth import DevIssuer, TokenValidator
from mmi_common.service import create_service_app, validator_from_env
from starlette.requests import Request


@pytest.fixture
def setup():
    issuer = DevIssuer()
    app = create_service_app("demo", validator=TokenValidator(issuer.issuer, "api://mmi-demo", issuer.public_key))
    return issuer, TestClient(app)


def test_health_endpoints_need_no_auth(setup):
    _, c = setup
    assert c.get("/healthz").json() == {"status": "ok", "service": "demo"}
    assert c.get("/readyz").status_code == 200


def test_whoami_requires_valid_token(setup):
    issuer, c = setup
    assert c.get("/whoami").status_code == 401
    assert c.get("/whoami", headers={"Authorization": "Bearer junk"}).status_code == 401
    wrong_aud = issuer.issue("u", "api://other")
    assert c.get("/whoami", headers={"Authorization": f"Bearer {wrong_aud}"}).status_code == 401
    ok = issuer.issue("svc", "api://mmi-demo", roles=["reader"])
    r = c.get("/whoami", headers={"Authorization": f"Bearer {ok}"})
    assert r.status_code == 200 and r.json() == {"subject": "svc", "roles": ["reader"]}


def test_readiness_failure_is_503():
    app = create_service_app("demo", validator=None, readiness=[lambda: False])
    assert TestClient(app).get("/readyz").status_code == 503


def test_dev_issuer_refused_outside_dev(monkeypatch):
    monkeypatch.setenv("MMI_DEV_ISSUER_URL", "http://x")
    monkeypatch.setenv("MMI_ENV", "production")
    with pytest.raises(RuntimeError):
        validator_from_env("api://a")


@pytest.mark.parametrize("path", ["/items/%00", "/items/a%00b", "/items/x?q=%00", "/%00"])
def test_a_nul_byte_in_the_path_or_query_is_refused_before_any_route_runs(path):
    """T081: PostgreSQL cannot store a NUL byte, so an id carrying one would reach the database and come back as a server error."""
    app = create_service_app("demo", validator=None)
    reached = []

    @app.get("/items/{item_id}")
    def item(item_id: str):
        reached.append(item_id)
        return {"id": item_id}

    res = TestClient(app).get(path)
    assert res.status_code == 422 and res.json() == {"detail": "invalid_input"} and not reached
    assert TestClient(app).get("/items/ok").json() == {"id": "ok"}


def _echo_app():
    app = create_service_app("demo", validator=None)
    reached = []

    @app.post("/echo")
    def echo(body: dict):
        reached.append(body)
        return {"ok": True}

    return app, reached


@pytest.mark.parametrize("raw", [
    b'{"a": "x\\u0000y"}',                       # an escaped NUL inside a string
    b'{"a": {"b": ["fine", "\\u0000"]}}',        # nested
    b'{"a": "x\x00y"}',                          # a raw NUL byte
    b'{"a": "\\\\\\u0000"}',                     # an escaped backslash followed by an escaped NUL: still a NUL
])
def test_a_nul_byte_in_a_json_body_is_refused_before_the_route_runs(raw):
    """T082: the same refusal as for the path, because a JSON string can carry the NUL that PostgreSQL cannot store."""
    app, reached = _echo_app()
    res = TestClient(app).post("/echo", content=raw, headers={"Content-Type": "application/json"})
    assert res.status_code == 422 and res.json() == {"detail": "invalid_input"} and not reached


@pytest.mark.parametrize("raw", [
    b'{"a": "plain"}',
    b'{"a": "\\\\u0000"}',                       # a backslash followed by the text u0000: not a NUL
    b'{"a": "caf\\u00e9"}',
])
def test_a_body_without_a_nul_reaches_the_route_unchanged(raw):
    app, reached = _echo_app()
    res = TestClient(app).post("/echo", content=raw, headers={"Content-Type": "application/json"})
    assert res.status_code == 200 and len(reached) == 1


def test_only_json_bodies_are_inspected():
    """An upload is not JSON: its bytes are the route's business."""
    app = create_service_app("demo", validator=None)

    @app.post("/upload")
    async def upload(request: Request):
        return {"size": len(await request.body())}

    res = TestClient(app).post("/upload", content=b"a\x00b", headers={"Content-Type": "application/octet-stream"})
    assert res.status_code == 200 and res.json() == {"size": 3}


@pytest.mark.parametrize("content_type", ["Application/JSON", "application/json; charset=utf-8", "APPLICATION/JSON;charset=UTF-8", "application/vnd.api+json"])
def test_the_nul_guard_reads_a_json_content_type_whatever_its_case_or_suffix(content_type):
    """Agent 00 review of PR 22: the content type is case-insensitive, and a +json media type is JSON too."""
    app, reached = _echo_app()
    res = TestClient(app).post("/echo", content=b'{"a": "x\\u0000y"}', headers={"Content-Type": content_type})
    assert res.status_code == 422 and res.json() == {"detail": "invalid_input"} and not reached


def test_a_body_declared_larger_than_the_inspection_cap_is_left_to_the_route_and_never_read_by_the_guard():
    """Agent 00 review of PR 22: the guard must not hold a very large body in memory; the route (or the service's own size limit) deals with it."""
    from mmi_common import service

    app, reached = _echo_app()
    big = b'{"a": "' + b"x" * (service.MAX_INSPECTED_BODY + 10) + b'"}'
    res = TestClient(app).post("/echo", content=big, headers={"Content-Type": "application/json"})
    assert res.status_code == 200 and len(reached) == 1


def _chunks(*parts: bytes):
    def gen():
        yield from parts
    return gen()


def test_a_chunked_body_with_no_length_is_capped_and_still_reaches_the_route_intact():
    """Agent 00 review of PR 22 (point 1): without Content-Length the guard stops reading at the cap, and a small body is replayed to the route."""
    from mmi_common import service

    app, reached = _echo_app()
    client = TestClient(app)
    ok = client.post("/echo", content=_chunks(b'{"a": ', b'"hello"}'), headers={"Content-Type": "application/json"})
    assert ok.status_code == 200 and len(reached) == 1
    nul = client.post("/echo", content=_chunks(b'{"a": "x\\u00', b'00y"}'), headers={"Content-Type": "application/json"})
    assert nul.status_code == 422 and len(reached) == 1
    big = client.post("/echo", content=_chunks(b"x" * service.MAX_INSPECTED_BODY, b"x"), headers={"Content-Type": "application/json"})
    assert big.status_code == 413 and big.json() == {"detail": "payload_too_large"} and len(reached) == 1


def test_a_nul_byte_in_a_form_urlencoded_body_is_refused_before_the_route_runs():
    """T091: a form field is text that gets stored, just like a JSON string."""
    app = create_service_app("demo", validator=None)
    reached = []

    @app.post("/form")
    async def form(request: Request):
        reached.append(await request.form())
        return {"ok": True}

    client = TestClient(app)
    for raw in (b"name=a%00b", b"name=a\x00b"):
        res = client.post("/form", content=raw, headers={"Content-Type": "application/x-www-form-urlencoded"})
        assert res.status_code == 422 and res.json() == {"detail": "invalid_input"}
    assert not reached
    assert client.post("/form", content=b"name=plain", headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code == 200


def test_reject_nul_refuses_a_value_with_a_nul_and_accepts_the_rest():
    """T091: multipart text fields cannot be inspected by the guard (the file bytes share the body), so the routes that store them call this."""
    from fastapi import HTTPException
    from mmi_common.service import reject_nul

    reject_nul("fine", None, "", "tilde ñ")
    for bad in ("a\x00b", "\x00"):
        with pytest.raises(HTTPException) as e:
            reject_nul("ok", bad)
        assert e.value.status_code == 422 and e.value.detail == "invalid_input"


@pytest.mark.parametrize("pub", [None, "not a key"])
def test_readiness_fails_without_a_usable_gateway_public_key(monkeypatch, pub):
    """Feature 021 (FR-004): a deployed service that trusts the gateway issuer but has no usable key is not ready."""
    monkeypatch.setenv("MMI_ENV", "prod")
    monkeypatch.setenv("MMI_USER_ISSUER", "mmi-api-bff")
    if pub is None:
        monkeypatch.delenv("MMI_USER_ISSUER_PUBLIC_KEY", raising=False)
    else:
        monkeypatch.setenv("MMI_USER_ISSUER_PUBLIC_KEY", pub)
    app = create_service_app("demo", validator=None)
    seen: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: seen.append(record.getMessage())  # type: ignore[method-assign]
    logging.getLogger("mmi.auth").addHandler(handler)               # the service's logging setup replaces the root handlers
    try:
        assert TestClient(app).get("/readyz").status_code == 503
    finally:
        logging.getLogger("mmi.auth").removeHandler(handler)
    text = " ".join(seen)
    assert "MMI_USER_ISSUER_PUBLIC_KEY" in text
    assert "BEGIN" not in text and "not a key" not in text


def test_readiness_ignores_the_gateway_key_in_dev(monkeypatch):
    monkeypatch.setenv("MMI_ENV", "dev")
    monkeypatch.setenv("MMI_USER_ISSUER", "mmi-api-bff")
    monkeypatch.delenv("MMI_USER_ISSUER_PUBLIC_KEY", raising=False)
    assert TestClient(create_service_app("demo", validator=None)).get("/readyz").status_code == 200


def test_the_real_access_log_never_holds_search_text(capfd):
    """Feature 022, T066: a query string can be a customer's name, phone or e-mail; the uvicorn access log keeps the path only."""
    import threading
    import time

    import httpx
    import uvicorn
    from mmi_common.service import create_service_app

    config = uvicorn.Config(lambda: create_service_app("access-log-test"), factory=True, host="127.0.0.1", port=0)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        httpx.get(f"http://127.0.0.1:{port}/customers/search", params={"q": "600000111"})
    finally:
        server.should_exit = True
        thread.join(10)
    captured = capfd.readouterr()
    logged = captured.out + captured.err
    assert "/customers/search" in logged and "600000111" not in logged
