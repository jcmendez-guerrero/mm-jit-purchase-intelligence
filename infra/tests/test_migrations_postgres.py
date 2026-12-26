"""T152: every service's migrations run on a real PostgreSQL, match the code's table definitions, and are reversible.

Needs Docker. Skipped unless RUN_PG_MIGRATIONS=1 (CI sets it). It starts its own throwaway PostgreSQL from the same
digest-pinned image and init script as the Compose stack, so it never touches a running stack.
"""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
SERVICES = {  # service -> (schema, role)
    "siweb-connector": ("integration", "integration_svc"),
    "inventory-service": ("inventory", "inventory_svc"),
    "forecast-service": ("forecasting", "forecasting_svc"),
    "procurement-service": ("procurement", "procurement_svc"),
    "siweb-cost-writer": ("costwrite", "costwrite_svc"),
    "api-bff": ("bff", "bff_svc"),
}
EXTERNAL_PORT = os.environ.get("MMI_PG_EXTERNAL_PORT")   # an already running PostgreSQL with infra/postgres/init.sql applied (no Docker needed)
pytestmark = pytest.mark.skipif(not (os.environ.get("RUN_PG_MIGRATIONS") and (EXTERNAL_PORT or shutil.which("docker"))),
                                reason="needs RUN_PG_MIGRATIONS=1 and Docker (or MMI_PG_EXTERNAL_PORT)")


def image() -> str:
    m = re.search(r"image:\s*(postgres:16@sha256:[0-9a-f]{64})", (ROOT / "infra/compose.yaml").read_text())
    assert m, "compose must pin the postgres image by digest"
    return m.group(1)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def pg_port():
    if EXTERNAL_PORT:
        yield int(EXTERNAL_PORT)
        return
    port, name = free_port(), f"mmi-migrations-{os.getpid()}"
    subprocess.run(["docker", "run", "-d", "--rm", "--name", name, "-e", "POSTGRES_DB=mmi", "-e", "POSTGRES_USER=mmi_admin", "-e", "POSTGRES_PASSWORD=dev-only-local",
                    "-p", f"127.0.0.1:{port}:5432", "-v", f"{ROOT / 'infra/postgres/init.sql'}:/docker-entrypoint-initdb.d/00-init.sql:ro", image()],
                   check=True, capture_output=True)
    try:
        stable = 0
        for _ in range(90):                      # the image restarts the server after running the init script: wait for it to stay up
            try:
                import psycopg

                with psycopg.connect(f"host=127.0.0.1 port={port} dbname=mmi user=mmi_admin password=dev-only-local", connect_timeout=2) as c:
                    n = c.execute("select count(*) from pg_namespace where nspname in ('integration','inventory','forecasting','procurement','costwrite','bff')").fetchone()
                stable = stable + 1 if n and n[0] == 6 else 0
            except Exception:
                stable = 0
            if stable >= 3:
                break
            time.sleep(1)
        else:
            pytest.fail("PostgreSQL did not become ready")
        yield port
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def url(role: str, port: int) -> str:
    return f"postgresql+psycopg://{role}:dev-only-local@127.0.0.1:{port}/mmi"


def alembic(service: str, role: str, port: int, *args: str, extra: dict[str, str] | None = None, check: bool = True) -> subprocess.CompletedProcess:  # type: ignore[type-arg]
    r = subprocess.run([str(Path(PY).parent / "alembic"), *args], cwd=ROOT / "services" / service, env={**os.environ, "MMI_DATABASE_URL": url(role, port), **(extra or {})},
                       capture_output=True, text=True)
    assert not check or r.returncode == 0, r.stderr[-1500:]
    return r


def declared(service: str) -> dict[str, dict[str, bool]]:
    """table -> {column: nullable}, read from the service's own SQLAlchemy metadata in a clean interpreter."""
    code = ("import json,sys; sys.path.insert(0,'src'); from db.tables import metadata; "
            "print(json.dumps({t.name:{c.name:bool(c.nullable) and not c.primary_key for c in t.columns} for t in metadata.tables.values()}))")
    r = subprocess.run([PY, "-c", code], cwd=ROOT / "services" / service, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(ROOT / "packages/contracts/python")})
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.strip().splitlines()[-1])  # type: ignore[no-any-return]


def actual(port: int, schema: str, role: str) -> dict[str, dict[str, bool]]:
    import sqlalchemy as sa

    eng = sa.create_engine(url(role, port))
    out: dict[str, dict[str, bool]] = {}
    with eng.connect() as c:
        for t, col, nullable in c.execute(sa.text("select table_name, column_name, is_nullable from information_schema.columns where table_schema = :s"), {"s": schema}):
            if t != "alembic_version":
                out.setdefault(t, {})[col] = nullable == "YES"
    return out


@pytest.mark.parametrize("service", sorted(SERVICES))
def test_migrations_match_the_code_and_are_reversible(service, pg_port):
    schema, role = SERVICES[service]
    alembic(service, role, pg_port, "upgrade", "head")
    want, got = declared(service), actual(pg_port, schema, role)
    assert set(got) == set(want), f"tables differ: only in code {sorted(set(want) - set(got))}, only in database {sorted(set(got) - set(want))}"
    for table, cols in want.items():
        assert set(got[table]) == set(cols), f"{table}: columns differ"
        for col, nullable in cols.items():
            assert got[table][col] == nullable or (nullable is False and got[table][col] is True), f"{table}.{col}: nullability differs"
    alembic(service, role, pg_port, "downgrade", "base")
    assert actual(pg_port, schema, role) == {}, "downgrade left tables behind"
    alembic(service, role, pg_port, "upgrade", "head")


def test_a_service_role_cannot_touch_another_services_schema(pg_port):
    import sqlalchemy as sa

    with sa.create_engine(url("inventory_svc", pg_port)).connect() as c:
        with pytest.raises(sa.exc.ProgrammingError):
            c.execute(sa.text("select 1 from procurement.audit_events"))


def sql(port: int, role: str, statement: str, params: dict | None = None):  # type: ignore[type-arg]
    import sqlalchemy as sa

    with sa.create_engine(url(role, port)).begin() as c:
        return c.execute(sa.text(statement), params or {})


def _seed_cost(port: int) -> str:
    import uuid

    sid, cid = str(uuid.uuid4()), str(uuid.uuid4())
    sql(port, "procurement_svc", "insert into suppliers (id, external_contact_id, name) values (:i, :c, 'P')", {"i": sid, "c": int(uuid.uuid4().int % 10**8)})
    sql(port, "procurement_svc", "insert into supplier_costs (id, product_id, supplier_id, version, cost_with_recargo, entered_includes_recargo, source, verified_at, "
        "created_at, created_by) values (:i, 1, :s, 1, 10, true, 'manual', now(), now(), 'x')", {"i": cid, "s": sid})
    return cid


def test_audit_trails_and_cost_versions_cannot_be_rewritten_through_sql(pg_port):
    import sqlalchemy as sa

    alembic("procurement-service", "procurement_svc", pg_port, "upgrade", "head")
    alembic("siweb-cost-writer", "costwrite_svc", pg_port, "upgrade", "head")
    sql(pg_port, "procurement_svc", "insert into audit_events (ts, actor, action, entity, entity_id, prev_hash, hash) values (now(), 'a', 'x', 'e', '1', :p, :h)",
        {"p": "0" * 64, "h": "1" * 64})
    for stmt in ("update audit_events set actor = 'evil'", "delete from audit_events", "truncate audit_events", "truncate supplier_costs"):
        with pytest.raises(sa.exc.DBAPIError, match=r"append-only|immutable|never deleted"):
            sql(pg_port, "procurement_svc", stmt)
    cid = _seed_cost(pg_port)
    with pytest.raises(sa.exc.DBAPIError, match="immutable"):
        sql(pg_port, "procurement_svc", "update supplier_costs set cost_with_recargo = 1 where id = :i", {"i": cid})
    with pytest.raises(sa.exc.DBAPIError, match="never deleted"):
        sql(pg_port, "procurement_svc", "delete from supplier_costs where id = :i", {"i": cid})
    # the attestations the application legitimately changes still work
    sql(pg_port, "procurement_svc", "update supplier_costs set verified_at = now(), verified_by = 'buyer', jump_confirmed_by = 'buyer', jump_confirmed_at = now(), "
        "superseded_by = 'next' where id = :i", {"i": cid})
    with pytest.raises(sa.exc.DBAPIError, match="re-pointed"):
        sql(pg_port, "procurement_svc", "update supplier_costs set superseded_by = 'other' where id = :i", {"i": cid})
    sql(pg_port, "costwrite_svc", "insert into writer_audit (ts, request_id, actor_ref, action, prev_hash, hash) values (now(), 'r', 'a', 'x', :p, :h)", {"p": "0" * 64, "h": "1" * 64})
    sql(pg_port, "costwrite_svc", "insert into write_attempts (request_id, attempt, started_at, outcome) values ('r', 1, now(), 'sent')")
    for stmt in ("update writer_audit set actor_ref = 'evil'", "delete from writer_audit", "update write_attempts set outcome = 'succeeded'", "delete from write_attempts",
                 "truncate writer_audit", "truncate write_attempts"):
        with pytest.raises(sa.exc.DBAPIError, match="append-only"):
            sql(pg_port, "costwrite_svc", stmt)


def test_mmi002_append_only_tables_and_constraints(pg_port):
    """T021: the lot-cost ledger and the new audit tables cannot be rewritten through SQL; one seed dataset can be active."""
    import uuid

    import sqlalchemy as sa

    alembic("procurement-service", "procurement_svc", pg_port, "upgrade", "head")
    alembic("forecast-service", "forecasting_svc", pg_port, "upgrade", "head")
    alembic("inventory-service", "inventory_svc", pg_port, "upgrade", "head")
    alembic("api-bff", "bff_svc", pg_port, "upgrade", "head")

    sid, lid = str(uuid.uuid4()), str(uuid.uuid4())
    sql(pg_port, "procurement_svc", "insert into suppliers (id, external_contact_id, name) values (:i, :c, 'P')", {"i": sid, "c": int(uuid.uuid4().int % 10**8)})
    sql(pg_port, "procurement_svc", "insert into lot_acquisition_costs (id, variant_id, supplier_id, lot, quantity, unit_cost, source, recorded_by, recorded_at) "
        "values (:i, 9001, :s, 'L-01', 6, 10.5, 'confirmed_order', 'buyer', now())", {"i": lid, "s": sid})
    for stmt in ("update lot_acquisition_costs set unit_cost = 1", "delete from lot_acquisition_costs", "truncate lot_acquisition_costs"):
        with pytest.raises(sa.exc.DBAPIError, match="append-only"):
            sql(pg_port, "procurement_svc", stmt)

    for role in ("bff_svc", "forecasting_svc", "inventory_svc"):
        sql(pg_port, role, "insert into audit_events (ts, actor, action, entity, entity_id, prev_hash, hash) values (now(), 'a', 'x', 'e', '1', :p, :h)",
            {"p": "0" * 64, "h": "1" * 64})
        for stmt in ("update audit_events set actor = 'evil'", "delete from audit_events", "truncate audit_events"):
            with pytest.raises(sa.exc.DBAPIError, match="append-only"):
                sql(pg_port, role, stmt)

    def dataset(status: str, version: int) -> None:
        sql(pg_port, "forecasting_svc", "insert into seed_datasets (id, version, status, origin, file_sha256, uploader, uploaded_at) values (:i, :v, :s, 'synthetic', :h, 'buyer', now())",
            {"i": str(uuid.uuid4()), "v": version, "s": status, "h": "a" * 64})

    dataset("active", 1)
    dataset("superseded", 2)
    with pytest.raises(sa.exc.IntegrityError):          # a second active dataset is refused by the database
        dataset("active", 3)


def test_feature_010_admin_tables_are_owned_by_the_bff_and_keep_one_live_alert_per_condition(pg_port):
    """T070: migration 0002 creates the BFF-owned alert, observation, snapshot and settings tables; the partial unique index allows one live alert per key."""
    import sqlalchemy as sa

    alembic("api-bff", "bff_svc", pg_port, "upgrade", "head")
    alembic("procurement-service", "procurement_svc", pg_port, "upgrade", "head")

    ins = ("insert into alerts (condition_key, subject, severity, state, opened_at, last_seen_at, reason_code) "
           "values ('mirror_lag', 'role_mirror', 'warning', :s, now(), now(), 'mirror_lag')")
    sql(pg_port, "bff_svc", ins, {"s": "open"})
    with pytest.raises(sa.exc.IntegrityError):                    # a second live alert for the same condition and subject
        sql(pg_port, "bff_svc", ins, {"s": "acknowledged"})
    sql(pg_port, "bff_svc", "update alerts set state = 'closed', closed_at = now()")
    sql(pg_port, "bff_svc", ins, {"s": "open"})                   # once closed, the condition can open again

    sql(pg_port, "bff_svc", "insert into alert_observations (condition_key, subject, count, last_seen_at) values ('job_failed', 'import:j1', 1, now())")
    sql(pg_port, "bff_svc", "insert into ops_snapshots (kind, captured_at, captured_at_original, payload, status) values ('backup', now(), 'x', '{}', 'ok')")
    sql(pg_port, "bff_svc", "insert into ops_settings (key, value, updated_by, updated_at) values ('source_stale_hours', 48, 'admin-1', now())")

    for table in ("alerts", "alert_observations", "ops_snapshots", "ops_settings"):
        with pytest.raises(sa.exc.DBAPIError):                    # another service's role cannot read the BFF schema
            sql(pg_port, "procurement_svc", f"select * from bff.{table}")  # noqa: S608 - fixed table names above


def _retention(service: str, role: str, port: int) -> subprocess.CompletedProcess:  # type: ignore[type-arg]
    """Runs the service's own retention command the way the scheduled job does: one pass, as that service's database role."""
    return subprocess.run([PY, "-m", "retention"], cwd=ROOT / "services" / service / "src", capture_output=True, text=True,
                          env={**os.environ, "MMI_DATABASE_URL": url(role, port), "PYTHONPATH": f"{ROOT / 'packages/contracts/python'}:{ROOT / 'services' / service / 'src'}"})


def test_t085_the_retention_commands_run_as_the_service_roles_and_remove_only_old_rows(pg_port):
    """T085 (feature 018, FR-025): the service roles may delete their own derived rows, old ones go, recent ones stay, and the removal is audited."""
    alembic("inventory-service", "inventory_svc", pg_port, "upgrade", "head")
    alembic("forecast-service", "forecasting_svc", pg_port, "upgrade", "head")
    snapshot = ("insert into data_quality_snapshot (variant_id, period_start, period_end, days_in_period, days_with_data, coverage_ratio, gap_days, rejected_count, quarantined_count, "
                "ambiguous_count, reason_counts, excluded_by_type, anomaly_count, censored_days, origin, config_version_id, input_hash, built_at) "
                "values (:v, '2020-01-01', '2020-03-31', 90, 90, 1, '[]'::json, 0, 0, 0, '{}'::json, '{}'::json, 0, 0, 'erp', 'c1', :h, :t)")
    sql(pg_port, "inventory_svc", snapshot, {"v": 1, "h": "a" * 64, "t": "2020-01-01T00:00:00+00:00"})
    sql(pg_port, "inventory_svc", snapshot, {"v": 2, "h": "b" * 64, "t": "2999-01-01T00:00:00+00:00"})
    backtest = ("insert into product_backtest (backtest_run_id, variant_id, sku, periods, beats_baseline, model_version, created_at) values (:r, 1, 'EJ-1', 3, true, 'm', :t)")
    sql(pg_port, "forecasting_svc", backtest, {"r": "old", "t": "2020-01-01T00:00:00+00:00"})
    sql(pg_port, "forecasting_svc", backtest, {"r": "new", "t": "2999-01-01T00:00:00+00:00"})
    for service, role in (("inventory-service", "inventory_svc"), ("forecast-service", "forecasting_svc")):
        r = _retention(service, role, pg_port)
        assert r.returncode == 0, r.stderr[-1500:]
    assert [row[0] for row in sql(pg_port, "inventory_svc", "select variant_id from data_quality_snapshot").all()] == [2]
    assert [row[0] for row in sql(pg_port, "forecasting_svc", "select backtest_run_id from product_backtest").all()] == ["new"]
    assert sql(pg_port, "inventory_svc", "select count(*) from audit_events where action = 'quality.retention_purged'").scalar() == 1
    assert sql(pg_port, "forecasting_svc", "select count(*) from audit_events where action = 'forecast.retention_purged'").scalar() == 1
    for service, role in (("inventory-service", "inventory_svc"), ("forecast-service", "forecasting_svc")):    # a second pass removes nothing and adds no audit row
        assert _retention(service, role, pg_port).returncode == 0
    assert sql(pg_port, "inventory_svc", "select count(*) from audit_events where action = 'quality.retention_purged'").scalar() == 1


def test_feature_022_reference_id_becomes_text_and_back_with_existing_rows(pg_port):
    """T080: inventory 0012 keeps numeric references as text; its downgrade keeps numbers and empties text identifiers."""
    import sqlalchemy as sa

    role, eng = "inventory_svc", sa.create_engine(url("inventory_svc", pg_port))
    row = ("insert into inventory.stock_movements (external_id, created_at_raw, variant_id, warehouse_id, quantity, reason, has_note, quarantined, "
           "reference_id) values (:id, '2026-12-01T10:00:00', 1, 1, -1, 'sale_shipment', false, false, :ref)")
    alembic("inventory-service", role, pg_port, "downgrade", "0011")
    try:
        with eng.begin() as c:
            c.execute(sa.text(row), {"id": 9_000_001, "ref": 22})
        alembic("inventory-service", role, pg_port, "upgrade", "0012")
        with eng.begin() as c:
            assert c.execute(sa.text("select reference_id from inventory.stock_movements where external_id = 9000001")).scalar() == "22"
            c.execute(sa.text(row), {"id": 9_000_002, "ref": "TCK-000022"})
        alembic("inventory-service", role, pg_port, "downgrade", "0011")
        with eng.connect() as c:
            refs = dict(c.execute(sa.text("select external_id, reference_id from inventory.stock_movements where external_id >= 9000001")).all())
        assert refs == {9_000_001: 22, 9_000_002: None}
    finally:
        with eng.begin() as c:
            c.execute(sa.text("delete from inventory.stock_movements where external_id >= 9000001"))
        alembic("inventory-service", role, pg_port, "upgrade", "head")
        eng.dispose()


def test_feature_022_procurement_downgrade_drops_only_rates_taken_from_the_erp(pg_port):
    """T080: procurement 0018 down clears ERP-sourced VAT rates and keeps the buyer's."""
    import sqlalchemy as sa

    role, eng = "procurement_svc", sa.create_engine(url("procurement_svc", pg_port))
    alembic("procurement-service", role, pg_port, "upgrade", "head")
    try:
        with eng.begin() as c:
            c.execute(sa.text("insert into procurement.product_refs (variant_id, product_id, vat_rate, vat_source, erp_vat_rate) values "
                              "(9000001, 1, 21, 'erp', 21), (9000002, 1, 10, 'buyer', 21)"))
        alembic("procurement-service", role, pg_port, "downgrade", "0017")
        with eng.connect() as c:
            rates = {v: (r, s) for v, r, s in c.execute(sa.text("select variant_id, vat_rate, vat_source from procurement.product_refs "
                                                                   "where variant_id >= 9000001")).all()}
        assert rates == {9_000_001: (None, None), 9_000_002: (10, "buyer")}
    finally:
        with eng.begin() as c:
            c.execute(sa.text("delete from procurement.product_refs where variant_id >= 9000001"))
        alembic("procurement-service", role, pg_port, "upgrade", "head")
        eng.dispose()


def _login(port: int, name: str, grant: str) -> None:
    """A synthetic login that stands for a service identity: a member of the service role, or only allowed to connect."""
    sql(port, "mmi_admin", f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{name}') THEN CREATE ROLE {name} LOGIN PASSWORD 'dev-only-local'; END IF; END $$")  # noqa: S608 - fixed test names
    sql(port, "mmi_admin", grant.format(name=name))


def test_feature_023_migrations_run_by_a_member_login_keep_the_service_role_as_owner(pg_port):
    _login(pg_port, "id_test_forecast", "GRANT forecasting_svc TO {name}")
    alembic("forecast-service", "forecasting_svc", pg_port, "downgrade", "base")
    alembic("forecast-service", "id_test_forecast", pg_port, "upgrade", "head", extra={"MMI_DB_MIGRATION_ROLE": "forecasting_svc"})
    owners = {o for (o,) in sql(pg_port, "mmi_admin", "select tableowner from pg_tables where schemaname = 'forecasting'")}
    assert owners == {"forecasting_svc"}


def test_feature_023_a_login_that_may_not_take_the_role_changes_nothing(pg_port):
    _login(pg_port, "id_test_outsider", "GRANT CONNECT ON DATABASE mmi TO {name}")
    alembic("forecast-service", "forecasting_svc", pg_port, "downgrade", "base")
    r = alembic("forecast-service", "id_test_outsider", pg_port, "upgrade", "head", extra={"MMI_DB_MIGRATION_ROLE": "forecasting_svc"}, check=False)
    assert r.returncode != 0 and "permission denied to set role" in r.stderr
    assert actual(pg_port, "forecasting", "forecasting_svc") == {}
    alembic("forecast-service", "forecasting_svc", pg_port, "upgrade", "head")
