"""One way to open the service database (feature 023).

Identity mode (production): ``MMI_DB_HOST`` is set, the service signs in as its own managed identity and every new
connection gets a current Entra token as its password. Password mode (local development and tests): ``MMI_DATABASE_URL``.
Settings: specs/023-entra-db-auth/contracts/db-connection-settings.md.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.engine import Connection, Engine

SCOPE = "https://ossrdbms-aad.database.windows.net/.default"
_IDENTITY_VARS = ("MMI_DB_HOST", "MMI_DB_NAME", "MMI_DB_USER", "MMI_DB_SCHEMA", "AZURE_CLIENT_ID")


def db_configured() -> bool:
    return bool(os.environ.get("MMI_DB_HOST") or os.environ.get("MMI_DATABASE_URL"))


def _credential() -> Any:
    from azure.identity import DefaultAzureCredential  # type: ignore[import-not-found]  # lazy: not needed locally

    return DefaultAzureCredential()


def with_token(engine: Engine, credential: Any) -> Engine:
    """Ask ``credential`` for a token each time the pool opens a connection; the credential renews it before it expires."""

    @event.listens_for(engine, "do_connect")
    def _token(_dialect: Any, _record: Any, _cargs: Any, cparams: dict[str, Any]) -> None:
        cparams["password"] = credential.get_token(SCOPE).token

    return engine


def db_engine(**kwargs: Any) -> Engine:
    env = os.environ
    if env.get("MMI_DB_HOST"):
        if missing := [k for k in _IDENTITY_VARS if not env.get(k)]:
            raise RuntimeError(f"{', '.join(missing)} required to sign in to the database with the service identity")
        url = URL.create(
            "postgresql+psycopg", username=env["MMI_DB_USER"], host=env["MMI_DB_HOST"], port=5432,
            database=env["MMI_DB_NAME"], query={"sslmode": "require"},
        )
        # the password role carried the schema as a role setting; a member login does not get it (research D4)
        kwargs.setdefault("connect_args", {})["options"] = f"-c search_path={env['MMI_DB_SCHEMA']}"
        return with_token(create_engine(url, **kwargs), _credential())
    if url := env.get("MMI_DATABASE_URL"):
        return create_engine(url, **kwargs)
    raise RuntimeError("database not configured: set MMI_DB_HOST (service identity) or MMI_DATABASE_URL (local)")


def assume_migration_role(conn: Connection) -> None:
    """Migrations run as the role the identity replaces, so new objects keep the owner of the existing ones."""
    if role := os.environ.get("MMI_DB_MIGRATION_ROLE"):
        conn.execute(text('SET ROLE "' + role.replace('"', '""') + '"'))
