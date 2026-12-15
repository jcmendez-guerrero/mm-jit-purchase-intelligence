"""A business refusal from a downstream service (self-approval, stale version, ...) reaches the user as the same status and stable
code, not as a 500; outages become a 502/503 with a code and never leak the downstream body."""

import asyncio
from typing import ClassVar
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from routes.api import get_procurement_client
from tests_support import headers_for


def downstream(status: int, body: dict | str) -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "http://procurement/proposals/p1/approve")
    res = httpx.Response(status, request=req, json=body) if isinstance(body, dict) else httpx.Response(status, request=req, text=body)
    return httpx.HTTPStatusError("x", request=req, response=res)


def call(exc: Exception):
    from main import app

    mock = AsyncMock()
    mock.approve_proposal.side_effect = exc
    app.dependency_overrides[get_procurement_client] = lambda: mock
    try:
        return TestClient(app).post("/api/proposals/p1/approve", headers=headers_for("approver-1", ["viewer", "approver"]))
    finally:
        app.dependency_overrides.clear()


def test_a_business_refusal_keeps_its_status_and_code():
    res = call(downstream(403, {"detail": "creator_cannot_approve"}))
    assert res.status_code == 403 and res.json() == {"detail": "creator_cannot_approve"}


def test_a_version_conflict_keeps_409():
    assert call(downstream(409, {"detail": "version_conflict"})).status_code == 409


def test_free_text_or_html_from_downstream_is_never_passed_through():
    res = call(downstream(403, {"detail": "Traceback (most recent call last): secret path /srv/x"}))
    assert res.status_code == 403 and res.json() == {"detail": "downstream_refused"}
    assert call(downstream(400, "<html>boom</html>")).json() == {"detail": "downstream_refused"}


def test_a_downstream_server_error_is_a_502_with_a_code():
    res = call(downstream(500, {"detail": "database exploded at 10.0.0.5"}))
    assert res.status_code == 502 and res.json() == {"detail": "downstream_unavailable"}


def test_an_unreachable_service_is_a_502():
    assert call(httpx.ConnectError("refused")).json() == {"detail": "downstream_unavailable"}


def test_a_missing_identity_configuration_is_a_503():
    res = call(RuntimeError("no identity issuer configured for downstream calls"))
    assert res.status_code == 503 and res.json() == {"detail": "authentication_unavailable"}


class _Flaky:
    """An AsyncClient stand-in whose first connection attempt times out (a service starting from zero)."""

    attempts = 0
    timeouts: ClassVar[list[float]] = []

    def __init__(self, base_url, timeout):
        _Flaky.timeouts.append(timeout)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def request(self, method, path, **kw):
        _Flaky.attempts += 1
        if _Flaky.attempts == 1:
            raise httpx.ConnectTimeout("cold start")
        return httpx.Response(200, json={"ok": True}, request=httpx.Request(method, "http://svc" + path))

    async def get(self, path, **kw):
        return await self.request("GET", path, **kw)

    async def post(self, path, **kw):
        return await self.request("POST", path, **kw)


@pytest.fixture
def flaky(monkeypatch):
    from clients import base

    _Flaky.attempts, _Flaky.timeouts = 0, []
    monkeypatch.setenv("MMI_TEST_SERVICE_TOKEN", "t")
    monkeypatch.setattr(base.httpx, "AsyncClient", _Flaky)
    return base.DownstreamClient("http://svc", "api://mmi-x")


def test_a_read_is_retried_once_after_a_cold_start_connect_timeout(flaky, monkeypatch):
    """Feature 021 (T021a): reads wait long enough for a scale-from-zero start and retry one connect timeout."""
    monkeypatch.setenv("MMI_DOWNSTREAM_TIMEOUT_S", "45")
    assert asyncio.run(flaky.get("/x")).status_code == 200
    assert asyncio.run(flaky.forward("GET", "/x")) == {"ok": True}
    assert _Flaky.attempts == 3 and set(_Flaky.timeouts) == {45.0}


def test_a_write_is_never_retried(flaky):
    with pytest.raises(httpx.ConnectTimeout):
        asyncio.run(flaky.post("/x", json={}))
    _Flaky.attempts = 0
    with pytest.raises(httpx.ConnectTimeout):
        asyncio.run(flaky.forward("POST", "/x", json={}))
    assert _Flaky.attempts == 1
