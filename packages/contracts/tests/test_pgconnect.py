"""Feature 023: database sign-in with the service identity. No network: the credential and the engine factory are fakes."""

from types import SimpleNamespace

import pytest
from mmi_common import pgconnect
from sqlalchemy import create_engine

IDENTITY = {
    "MMI_DB_HOST": "db.example.test", "MMI_DB_NAME": "mmi", "MMI_DB_USER": "id-example-forecast",
    "MMI_DB_SCHEMA": "forecasting", "AZURE_CLIENT_ID": "client-id-for-tests",
}
ALL = (*IDENTITY, "MMI_DATABASE_URL", "MMI_DB_MIGRATION_ROLE")


class FakeCredential:
    def __init__(self):
        self.scopes = []

    def get_token(self, scope):
        self.scopes.append(scope)
        return SimpleNamespace(token=f"token-{len(self.scopes)}")


@pytest.fixture
def env(monkeypatch):
    for name in ALL:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.fixture
def built(monkeypatch):
    """Record what db_engine() asks SQLAlchemy for, and hand back an engine that needs no driver."""
    calls = []

    def fake_create_engine(url, **kwargs):
        calls.append((url, kwargs))
        return create_engine("sqlite://")

    monkeypatch.setattr(pgconnect, "create_engine", fake_create_engine)
    return calls


def connect(engine):
    cparams = {}
    engine.dialect.dispatch.do_connect(engine.dialect, None, [], cparams)
    return cparams


def test_identity_mode_builds_the_connection_and_asks_for_a_token_on_every_new_connection(env, built):
    for name, value in IDENTITY.items():
        env.setenv(name, value)
    env.setenv("MMI_DATABASE_URL", "postgresql+psycopg://old:pw@localhost/mmi")  # identity wins when both are set
    credential = FakeCredential()
    env.setattr(pgconnect, "_credential", lambda: credential)

    engine = pgconnect.db_engine(pool_pre_ping=True)

    url, kwargs = built[0]
    assert (url.drivername, url.host, url.port, url.database, url.username) == ("postgresql+psycopg", "db.example.test", 5432, "mmi", "id-example-forecast")
    assert url.password is None and url.query == {"sslmode": "require"}
    assert kwargs == {"pool_pre_ping": True, "connect_args": {"options": "-c search_path=forecasting"}}
    assert [connect(engine)["password"], connect(engine)["password"]] == ["token-1", "token-2"]
    assert credential.scopes == [pgconnect.SCOPE] * 2


@pytest.mark.parametrize("missing", [n for n in IDENTITY if n != "MMI_DB_HOST"])
def test_identity_mode_names_the_missing_setting(env, built, missing):
    for name, value in IDENTITY.items():
        if name != missing:
            env.setenv(name, value)
    with pytest.raises(RuntimeError, match=missing):
        pgconnect.db_engine()
    assert not built


def test_a_failing_credential_fails_the_connection_without_a_token_in_the_error(env):
    class Broken:
        def get_token(self, scope):
            raise RuntimeError("identity endpoint unavailable")

    engine = pgconnect.with_token(create_engine("sqlite://"), Broken())
    with pytest.raises(RuntimeError, match="identity endpoint unavailable") as raised:
        connect(engine)
    assert "token-" not in str(raised.value)


def test_password_mode_is_unchanged(env, built):
    env.setenv("MMI_DATABASE_URL", "postgresql+psycopg://svc:pw@localhost/mmi")
    env.setattr(pgconnect, "_credential", lambda: pytest.fail("no credential in password mode"))
    pgconnect.db_engine(pool_pre_ping=True)
    assert built == [("postgresql+psycopg://svc:pw@localhost/mmi", {"pool_pre_ping": True})]


def test_no_mode_configured_is_refused(env, built):
    assert not pgconnect.db_configured()
    with pytest.raises(RuntimeError, match="MMI_DB_HOST"):
        pgconnect.db_engine()


@pytest.mark.parametrize("name", ["MMI_DB_HOST", "MMI_DATABASE_URL"])
def test_configured_in_either_mode(env, name):
    env.setenv(name, "x")
    assert pgconnect.db_configured()


class Recorder:
    def __init__(self):
        self.sql = []

    def execute(self, statement):
        self.sql.append(str(statement))


def test_migration_role_is_taken_only_when_set(env):
    conn = Recorder()
    pgconnect.assume_migration_role(conn)
    assert conn.sql == []
    env.setenv("MMI_DB_MIGRATION_ROLE", 'forecasting"_svc')
    pgconnect.assume_migration_role(conn)
    assert conn.sql == ['SET ROLE "forecasting""_svc"']
