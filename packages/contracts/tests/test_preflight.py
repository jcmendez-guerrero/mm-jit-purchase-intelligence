"""Feature 023 (T005): the check each migration job runs with the service's own identity. Fake cloud clients only."""

import sys
from types import SimpleNamespace

import httpx
import pytest
from mmi_common import preflight

SECRET = "synthetic-secret-value"  # noqa: S105 - not a credential
ENV = {
    "MMI_ENV": "prod", "MMI_QUEUE_URL": "https://q.example.invalid", "MMI_BLOB_ACCOUNT_URL": "https://b.example.invalid", "MMI_BLOB_CONTAINER": "raw",
    "MMI_EVENT_CONTAINER": "events", "MMI_KEYVAULT_URL": "https://kv.example.invalid", "MMI_SIWEB_SECRET_NAME": "erp",
    "MMI_INVENTORY_URL": "https://inventory.example.invalid", "MMI_FORECAST_URL": "https://forecast.example.invalid",
    "MMI_SIWEB_BASE_URL": "https://erp.example.invalid",
}
KNOWN = ("MMI_SEED_ACCOUNT_URL", "MMI_SEED_CONTAINER", *ENV)


class Cloud:
    """Records what was asked for; ``broken`` names what raises."""

    def __init__(self):
        self.asked: list[str] = []
        self.broken: set[str] = set()
        self.roles = ["viewer"]
        self.starting = 0

    def use(self, what):
        self.asked.append(what)
        if what in self.broken:
            raise PermissionError(f"denied for {what} at https://q.example.invalid with {SECRET}")

    def whoami(self, url, **kw):
        self.use(url)
        if self.starting:
            self.starting -= 1
            raise httpx.ConnectTimeout("starting")
        return httpx.Response(200, json={"subject": "s", "roles": self.roles}, request=httpx.Request("GET", url))


@pytest.fixture
def cloud(monkeypatch):
    c = Cloud()
    credential = SimpleNamespace(get_token=lambda scope: c.use("token"))
    fakes = {
        "azure.identity": SimpleNamespace(DefaultAzureCredential=lambda: credential),
        "azure.storage.queue": SimpleNamespace(QueueServiceClient=lambda url, credential: SimpleNamespace(
            get_queue_client=lambda q: SimpleNamespace(peek_messages=lambda max_messages: c.use(f"queue:{q}")))),
        "azure.storage.blob": SimpleNamespace(BlobServiceClient=lambda url, credential: SimpleNamespace(
            get_container_client=lambda n: SimpleNamespace(list_blobs=lambda results_per_page: iter([c.use(f"blob:{n}")])))),
        "azure.keyvault.secrets": SimpleNamespace(SecretClient=lambda vault_url, credential: SimpleNamespace(
            get_secret=lambda n: (c.use(f"secret:{n}"), SimpleNamespace(value=SECRET))[1])),
    }
    for name, fake in fakes.items():
        monkeypatch.setitem(sys.modules, name, fake)
    monkeypatch.setattr(preflight, "service_token", lambda audience, subject, roles: audience)
    monkeypatch.setattr(preflight.httpx, "get", c.whoami)
    monkeypatch.setattr(preflight.time, "sleep", lambda s: None)
    for k in KNOWN:
        monkeypatch.delenv(k, raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    return c


def test_everything_reachable_exits_zero_and_never_contacts_the_erp(cloud, capsys):
    assert preflight.main(["inventory-in"]) == 0
    assert cloud.asked == ["queue:inventory-in", "blob:raw", "blob:events", "secret:erp", "https://inventory.example.invalid/whoami", "https://forecast.example.invalid/whoami"]
    out = capsys.readouterr().out
    assert "PREFLIGHT_OK" in out and "PREFLIGHT_FAILED" not in out and SECRET not in out


@pytest.mark.parametrize(("broken", "dependency"), [
    ("queue:inventory-in", "queue"), ("blob:events", "blob"), ("secret:erp", "erp_secret"),
    ("https://inventory.example.invalid/whoami", "inventory-service"), ("https://forecast.example.invalid/whoami", "forecast-service"),
])
def test_each_broken_dependency_is_named_and_the_others_are_still_checked(cloud, capsys, broken, dependency):
    cloud.broken = {broken}
    assert preflight.main(["inventory-in"]) == 1
    out = capsys.readouterr().out
    assert f"PREFLIGHT_FAILED dependency={dependency} type=PermissionError" in out and out.count("PREFLIGHT_FAILED") == 1
    assert "https://forecast.example.invalid/whoami" in cloud.asked
    assert "example.invalid" not in out and SECRET not in out and "PREFLIGHT_OK" not in out


def test_a_service_that_consumes_nothing_only_proves_its_identity(cloud):
    assert preflight.main([]) == 0
    assert cloud.asked[0] == "token"


def test_a_token_without_the_role_is_a_failure(cloud, capsys):
    cloud.roles = []
    assert preflight.main(["inventory-in"]) == 1
    assert "dependency=inventory-service type=missing_role" in capsys.readouterr().out


def test_a_service_that_is_starting_is_waited_for(cloud):
    cloud.starting = 2
    assert preflight.main(["inventory-in"]) == 0


def test_a_service_that_never_starts_fails(cloud, monkeypatch, capsys):
    cloud.starting = 10**6
    clock = iter(range(0, 10**6, 20))
    monkeypatch.setattr(preflight.time, "monotonic", lambda: next(clock))
    assert preflight.main(["inventory-in"]) == 1
    assert "dependency=inventory-service type=ConnectTimeout" in capsys.readouterr().out


def test_only_the_settings_that_are_present_are_checked(cloud, monkeypatch):
    for k in ENV:
        if k != "MMI_ENV":
            monkeypatch.delenv(k)
    monkeypatch.setenv("MMI_SEED_ACCOUNT_URL", "https://b.example.invalid")
    monkeypatch.setenv("MMI_SEED_CONTAINER", "seeds")
    assert preflight.main([]) == 0
    assert cloud.asked == ["blob:seeds"]


def test_development_checks_nothing(cloud, monkeypatch):
    monkeypatch.setenv("MMI_ENV", "dev")
    assert preflight.main(["inventory-in"]) == 0 and cloud.asked == []
