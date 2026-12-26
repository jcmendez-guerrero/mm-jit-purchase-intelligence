# Research: Database sign-in with each service's own identity

## Current state (FR-001)

All services are Python with SQLAlchemy 2 and psycopg 3. `MMI_DATABASE_URL` is read directly at each place an engine is created; there is no shared helper.

| Service | Engine created in | Pooling |
|---------|-------------------|---------|
| api-bff | `src/db/engine.py` (`make_engine`, SQLite fallback outside production); `migrations/env.py` | default pool, `pool_pre_ping` |
| forecast-service | `src/api.py`, `src/imports_api.py` (`pool_pre_ping`); `src/worker.py`, `src/job.py`, `src/retention.py`; `migrations/env.py` | default pool; liveness check only in the two API modules |
| inventory-service | `src/api/routes.py` (`pool_pre_ping`); `src/worker.py`, `src/retention.py`; `migrations/env.py`; `src/main.py` only tests whether the variable is set | same |
| procurement-service | `src/api/costs.py` (`pool_pre_ping`); `src/worker.py`; `migrations/env.py`; `src/main.py` | same |
| siweb-connector | `src/job.py` (two places); `src/local_sync.py` (local-only loader, URL passed in); `migrations/env.py` | default pool |
| siweb-cost-writer | `src/main.py`, `src/job.py`; `migrations/env.py` | default pool |

Deployment: `infra/bicep/main.bicep` gives each app and job `MMI_DATABASE_URL` from a `db-url` Key Vault secret reference (`dbSecret`, `dbEnv`) and grants the identity read access to that secret (`secretGrants`). `modules/costWriter.bicep` has its own copy. Migration, worker and retention jobs come from `modules/serviceJobs.bicep` and reuse each service's environment and secrets.

## Roles (FR-002)

- **Connector**: `integration_svc`, schema `integration`, secret key `connector`. Confirmed in `infra/postgres/bootstrap.sh`, `infra/postgres/init.sql`, `infra/compose.yaml` and `infra/tests/test_migrations_postgres.py`. The live secret was not read, so the server side is unconfirmed.
- **Cost writer**: `costwrite_svc`, schema `costwrite`, secret key `costwrite`. Used by the cost-writer job (deployed only when `deployCostWriter` or `deployContacts` is on) and its migration job (only when `deployCostWriter` is on).

## Decisions

### D1. One shared helper instead of editing each connection separately

- **Decision**: `mmi_common.pgconnect.db_engine()` used by all call sites.
- **Rationale**: About 20 identical call sites; one place to test the token logic and the production guard.
- **Alternatives**: Patch each call site (20 copies of the token code); a custom SQLAlchemy URL scheme (more machinery, same result).

### D2. Token per new connection through SQLAlchemy's `do_connect` event

- **Decision**: A `do_connect` listener sets the password from `credential.get_token(scope)` each time the pool opens a connection. The credential object is created once per engine.
- **Rationale**: This is SQLAlchemy's documented way to supply a changing credential. The identity library keeps the token and renews it before it expires, so no token is held by our code and a new connection never gets an expired one (FR-004). Open connections are not affected when a token expires, because the server checks it only at sign-in.
- **Alternatives**: Fetch once at start (breaks after about an hour); `pool_recycle` under one hour (unnecessary reconnects, still needs a fresh token).

### D3. Reuse `DefaultAzureCredential` and set `AZURE_CLIENT_ID` per app

- **Decision**: Same credential class as the rest of the project; Bicep sets `AZURE_CLIENT_ID` to the identity's `clientId` reference.
- **Rationale**: No second library or pattern (FR-014); the token is requested with the service's own client ID as required. It also makes the existing storage, queue and Key Vault calls name the identity explicitly.
- **Alternatives**: `ManagedIdentityCredential(client_id=...)` with a separate `MMI_DB_CLIENT_ID` (a second pattern for the same thing).
- **Risk**: No app sets `AZURE_CLIENT_ID` today. Adding it should not change which identity the other Azure calls use (each app has one identity), but this is checked on the pilot.

### D4. Set the schema search path in the connection

- **Decision**: Identity mode sends `search_path=<schema>` as a connection option (`MMI_DB_SCHEMA`).
- **Rationale**: Table definitions carry no schema name; today the schema comes from a setting on the password role (`ALTER ROLE ... SET search_path` in `bootstrap.sh`). Role settings are not inherited by members, so an identity login would look in the wrong schema and find no tables.
- **Alternatives**: Ask the administrator to set it on each identity login (outside this feature's control, silent failure if forgotten); schema-qualify all tables (large change, breaks the SQLite unit tests).

### D5. Migrations take on the replaced role

- **Decision**: `assume_migration_role(conn)` runs `SET ROLE "<role>"` as the first statement in each `migrations/env.py` when `MMI_DB_MIGRATION_ROLE` is set.
- **Rationale**: New objects get the same owner as existing ones (FR-007). If the identity may not take on the role, the statement fails before any change.
- **Dependency**: The administrator must grant the membership with the right to switch to the role (on PostgreSQL 16 and later this is a separate option from inheriting its permissions).

### D6. Production cannot use the password path

- **Decision**: `db_engine()` uses identity mode whenever `MMI_DB_HOST` is set, and refuses a password URL when `MMI_ENV=prod`.
- **Rationale**: FR-006. During the staged rollout the services not yet switched still run with `MMI_ENV=prod` and a password URL, so the refusal is enabled in the final cleanup change, not in the first one. Until then production accepts either, identity first.

### D7. Staged rollout by one Bicep parameter

- **Decision**: `dbIdentityServices` (comma-separated service keys, because the deploy workflow passes plain `name=value` parameters), fed from the non-identifying workflow variable `DB_IDENTITY_SERVICES`. Empty keeps today's behaviour.
- **Rationale**: Pilot first (FR-013) without a second copy of the template; going back is changing one variable. Secrets stay in the vault (FR-009).
- **Alternatives**: Switch everything in one deployment (no pilot); a temporary branch per stage (drift).

### D8. No real values in the repository

- **Decision**: Host from the existing `postgresHost` parameter; database user from the identity resource's `name`; client ID from its `properties.clientId`; role and schema names are the generic ones already in `infra/postgres/init.sql`.
- **Rationale**: FR-011, AGENTS.md rule 1.

### D9. Dependency declaration

- **Decision**: Add `azure-identity>=1.17` to `services/api-bff/pyproject.toml`, matching the other five.
- **Rationale**: The gateway already imports it through `mmi_common` at run time; the helper makes that a hard requirement in production.

## Not verifiable from the repository

- That each identity's database login exists and may switch to its role.
- Which role the live connector secret names.
- That the server accepts the `search_path` connection option on the direct port (standard PostgreSQL behaviour; checked on the pilot).
- The connection log and the one-hour run (SC-001 to SC-003).
