"""Alembic environment for api-bff. Owns only schema "bff" (user roles, role audit, role-mirror outbox) (constitution Principle IV)."""

from alembic import context
from mmi_common.pgconnect import assume_migration_role, db_engine
from sqlalchemy import text

SCHEMA = "bff"
config = context.config
target_metadata = None  # set to the service's MetaData once models exist


def run_migrations_online() -> None:
    engine = db_engine()
    with engine.connect() as conn:
        assume_migration_role(conn)  # before anything else: new objects keep the owner of the existing ones
        # The schema is provisioned with the role (infra/postgres/init.sql or IaC); the service role
        # has no CREATE on the database, so only create it when running with a privileged role.
        exists = conn.execute(
            text("SELECT 1 FROM information_schema.schemata WHERE schema_name = :s"), {"s": SCHEMA}
        ).first()
        if not exists:
            conn.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
        conn.commit()
        context.configure(
            connection=conn, target_metadata=target_metadata, version_table_schema=SCHEMA,
            include_schemas=False, compare_type=True,
        )
        conn.execute(text(f'SET search_path TO "{SCHEMA}"'))
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("offline mode is not supported; run against a database")
run_migrations_online()
