# Implementation Plan: Database sign-in with each service's own identity

**Branch**: `023-entra-db-auth` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/023-entra-db-auth/spec.md`

## Summary

Every service and job stops reading a password connection URL from Key Vault and signs in to PostgreSQL as its own user-assigned identity with a short-lived Entra token. One shared helper in `mmi_common` builds the engine: with identity settings it asks the identity library for a token on every new connection; with a password URL (local development and tests only) it behaves as today. Migration entry points take on the replaced role before any change. Bicep gives each app and job the new settings, switched per service by one parameter so the forecast service goes first; the password wiring is deleted once all six are confirmed.

## Technical Context

**Language/Version**: Python 3.12 (all six services); Bicep for deployment

**Primary Dependencies**: SQLAlchemy 2, psycopg 3, Alembic, `azure-identity` (already used; `DefaultAzureCredential`)

**Storage**: PostgreSQL (shared flexible server), database `mmi`, one schema and one role per service

**Testing**: pytest; identity path tested with a fake credential, no network

**Target Platform**: Azure Container Apps and Container Apps jobs (Linux)

**Project Type**: Monorepo of web services and jobs

**Performance Goals**: No change; one token request per new connection (the identity library returns its unexpired token without a network call)

**Constraints**: No role, grant or server change; no secret deleted; no token or secret in logs; no real host, identity name or client ID in the repository; shared budget unchanged

**Scale/Scope**: 6 services, about 20 places that create an engine, 6 migration entry points, 1 Bicep file plus the cost-writer module, 1 deploy workflow

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Result | Note |
|-----------|--------|------|
| I. Least-privilege integrations | Pass | Each service keeps its own identity and schema; the identity's permission to read its database secret is removed. Siweb rules untouched. |
| II. Privacy and synthetic data / public repository | Pass | Host, identity names and client IDs come from Bicep references and the git-ignored parameters, never literals. Tests use a fake credential. |
| III. Human-controlled purchasing | Not affected | |
| IV. Contract-first service boundaries | Pass | No JSON Schema or API change. Schema and role per service preserved; migrations stay owned by the replaced role. `mmi_common` lives under `packages/contracts`, so `python -m gates run` is run before the PR. |
| V. Testable, observable, cost-bounded | Pass | New helper has unit tests; sign-in failures raise clear errors without credentials; no new resources. |
| Additional constraints (shared server, Key Vault, Bicep) | Pass | Reuses the shared server; Bicep only. |

Post-design re-check: Pass, no violations, Complexity Tracking empty.

## Project Structure

### Documentation (this feature)

```text
specs/023-entra-db-auth/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── db-connection-settings.md
└── tasks.md             # created by /speckit-tasks
```

### Source Code (repository root)

```text
packages/contracts/
├── python/mmi_common/pgconnect.py        # NEW: db_engine(), db_configured(), assume_migration_role()
└── tests/test_pgconnect.py               # NEW

services/<each of 6>/
├── src/...                               # every create_engine(os.environ["MMI_DATABASE_URL"]) -> db_engine()
├── migrations/env.py                     # db_engine() + assume_migration_role()
└── pyproject.toml                        # api-bff: declare azure-identity

infra/
├── bicep/main.bicep                      # dbIdentityServices switch, identity settings, secret wiring per service
├── bicep/modules/costWriter.bicep        # same for the cost-writer job
├── bicep/main.bicepparam.example         # new parameter
└── compose.yaml                          # unchanged (password path)

.github/workflows/deploy.yml              # pass DB_IDENTITY_SERVICES variable
docs/runbooks/azure-bootstrap.md          # environment variables and rollout steps
```

**Structure Decision**: Existing monorepo layout. One new module in the shared package; every other change edits existing files.

## Design

1. **Shared helper** (`mmi_common/pgconnect.py`), contract in [contracts/db-connection-settings.md](contracts/db-connection-settings.md):
   - `db_engine(**kwargs)`: if `MMI_DB_HOST` is set, build a psycopg engine for host, port 5432, `MMI_DB_NAME`, `MMI_DB_USER`, `sslmode=require` and `search_path=MMI_DB_SCHEMA`, and register a `do_connect` listener that puts a token from `DefaultAzureCredential().get_token(<PostgreSQL scope>)` into the password for each new connection. Otherwise, if `MMI_DATABASE_URL` is set, `create_engine(url, **kwargs)` as today. Otherwise raise.
   - `db_configured()`: true when either mode is configured; replaces the bare `os.environ.get("MMI_DATABASE_URL")` checks.
   - `assume_migration_role(conn)`: if `MMI_DB_MIGRATION_ROLE` is set, run `SET ROLE` as the first statement.
2. **Call sites**: replace each `create_engine(os.environ["MMI_DATABASE_URL"] ...)` with `db_engine(...)`, keeping existing keyword arguments. The gateway keeps its SQLite fallback and delegates the PostgreSQL branch. `local_sync.py` (local-only loader) keeps its explicit URL.
3. **Bicep**: new parameter `dbIdentityServices` (comma-separated service keys). For a listed service: no `db-url` secret, no secret grant, and environment `MMI_DB_HOST` (`postgresHost`), `MMI_DB_NAME`, `MMI_DB_USER` (identity resource name), `AZURE_CLIENT_ID` (identity `clientId`), `MMI_DB_SCHEMA`, `MMI_DB_MIGRATION_ROLE`. Unlisted services keep today's wiring. All values are Bicep references, not literals.
4. **Rollout**: workflow variable `DB_IDENTITY_SERVICES` = `forecast`, confirm, then all six. After confirmation a last change deletes the switch, `dbSecret`, `dbEnv`, the secret grants and `dbUrlPrefix`, and makes `db_engine()` refuse a password URL when `MMI_ENV=prod`.

See [research.md](research.md) for the decisions and the open risks.

## Complexity Tracking

No violations.
