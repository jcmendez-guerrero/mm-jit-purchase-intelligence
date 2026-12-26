---
description: "Task list for database sign-in with each service's own identity"
---

# Tasks: Database sign-in with each service's own identity

**Input**: Design documents from `/specs/023-entra-db-auth/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/db-connection-settings.md, quickstart.md

**Tests**: Included (FR-012; AGENTS.md: tests come before implementation within a story).

**Rules for every task**: no real host, identity name, client ID, secret value or token in any file, log or report (FR-010, FR-011). No change to database roles, grants or server settings; no Key Vault secret deleted (FR-009). Tasks marked **OPERATOR** need a real deployment and the server's connection log; they cannot be done from the repository.

## Phase 1: Setup

- [X] T001 [P] Add `azure-identity>=1.17` to the dependencies in `services/api-bff/pyproject.toml`, matching the other five services (research D9)

---

## Phase 2: Foundational (blocks all user stories)

- [X] T002 Write failing tests in `packages/contracts/tests/test_pgconnect.py` for the behaviour in `specs/023-entra-db-auth/contracts/db-connection-settings.md`: identity mode builds host/port 5432/database/user/`sslmode=require`/`search_path` and asks a fake credential (monkeypatched, no network) for a token on each new connection (two connections, two `get_token` calls); password mode passes `MMI_DATABASE_URL` and keyword arguments through unchanged; identity wins when both are set; a missing identity variable raises `RuntimeError` naming it; neither mode raises; a failing credential raises an error whose text contains no token; `db_configured()` in each mode; `assume_migration_role()` emits a quoted `SET ROLE` first when `MMI_DB_MIGRATION_ROLE` is set and nothing otherwise
- [X] T003 Implement `db_engine(**kwargs)`, `db_configured()` and `assume_migration_role(conn)` in `packages/contracts/python/mmi_common/pgconnect.py` (SQLAlchemy `do_connect` listener, lazy import of `DefaultAzureCredential` as in `mmi_common/blobs.py`, credential created once per engine, token never stored or logged) until T002 passes (research D1 to D5)
- [X] T004 In `infra/bicep/main.bicep` add parameter `dbIdentityServices` (comma-separated service keys, default empty) and, for each listed service (`forecast`, `inventory`, `procurement`, `bff`, `connector`, `costwrite`): drop its `db-url` secret and `MMI_DATABASE_URL`, drop its database-URL entry from `secretGrants`, and add `MMI_DB_HOST` (`postgresHost`), `MMI_DB_NAME` (`mmi`), `MMI_DB_USER` (identity resource `name`), `AZURE_CLIENT_ID` (identity `properties.clientId`), `MMI_DB_SCHEMA` and `MMI_DB_MIGRATION_ROLE` per `specs/023-entra-db-auth/data-model.md`, for the app and every job built from the `services` list (migration, worker, retention) and the forecast job; unlisted services keep today's wiring
- [X] T005 Apply the same switch to the cost-writer job in `infra/bicep/modules/costWriter.bicep` (optional database-URL secret, new environment values passed in from `main.bicep`), keeping the `deployCostWriter` / `deployContacts` conditions
- [X] T006 [P] Add `dbIdentityServices` with a placeholder value and comment to `infra/bicep/main.bicepparam.example`
- [X] T007 Pass the workflow variable `DB_IDENTITY_SERVICES` (comma-separated keys, default empty) as the `dbIdentityServices` parameter in the "Collect deployment parameters" step of `.github/workflows/deploy.yml`
- [X] T008 Run `az bicep build --file infra/bicep/main.bicep` (and the checks in `infra/bicep/guardrails.json` if a test uses it) to confirm the template compiles with the parameter empty and with all six keys

**Checkpoint**: helper tested; deployment can switch any service by one variable; nothing has changed behaviour yet.

---

## Phase 3: User Story 1 - Pilot service signs in with its identity (Priority: P1) 🎯 MVP

**Goal**: the forecast service, its worker, retention, forecast job and migration job sign in as the forecast identity.

**Independent Test**: quickstart section 2.

- [X] T009 [US1] Replace every `create_engine(os.environ["MMI_DATABASE_URL"] ...)` with `db_engine(...)` (keeping `pool_pre_ping=True` where present) in `services/forecast-service/src/api.py`, `src/imports_api.py`, `src/worker.py`, `src/job.py` and `src/retention.py`, and the `os.environ.get("MMI_DATABASE_URL")` check in `src/main.py` with `db_configured()`
- [X] T010 [US1] In `services/forecast-service/migrations/env.py` use `db_engine()` instead of `_url()` and call `assume_migration_role(conn)` as the first statement on the connection
- [X] T011 [US1] Run the forecast test suite (`services/forecast-service/tests`, including `test_runs.py` and `test_seed_concurrency.py`, which stay on the password URL) and fix any test that patched `create_engine` or the variable directly
- [ ] T012 [US1] **OPERATOR** Set `DB_IDENTITY_SERVICES=forecast`, deploy, and confirm quickstart section 2 steps 2 to 5 (migration job, health and a data request, connection log shows the identity and not `forecasting_svc`, blob and queue calls still work with `AZURE_CLIENT_ID` set); record the result in the internal wiki (AGENTS.md: findings do not go in this public repository or its PRs) and note in the PR only "pilot confirmed"

**Checkpoint**: SC-001 met. Stop here if the pilot fails; clearing the variable restores the password path.

---

## Phase 4: User Story 2 - Every service and job on its identity (Priority: P2)

**Goal**: the other five services and all their jobs sign in as their identities and stay connected past one hour.

**Independent Test**: quickstart section 3.

- [X] T013 [P] [US2] inventory-service: `db_engine()` in `services/inventory-service/src/api/routes.py`, `src/worker.py`, `src/retention.py`; `db_configured()` for the two checks in `src/main.py`; `db_engine()` plus `assume_migration_role(conn)` in `migrations/env.py`
- [X] T014 [P] [US2] procurement-service: `db_engine()` in `services/procurement-service/src/api/costs.py` and `src/worker.py`; `db_configured()` in `src/main.py`; `db_engine()` plus `assume_migration_role(conn)` in `migrations/env.py`
- [X] T015 [P] [US2] api-bff: in `services/api-bff/src/db/engine.py` keep the SQLite branch and explicit `url` argument, and use `db_engine(pool_pre_ping=True)` when no SQLite URL applies and `db_configured()` is true (production error message updated to name the identity settings); `db_engine()` plus `assume_migration_role(conn)` in `migrations/env.py`; adjust `services/api-bff/tests/conftest.py` only if it breaks
- [X] T016 [P] [US2] siweb-connector: `db_engine()` at both places in `services/siweb-connector/src/job.py`; `db_engine()` plus `assume_migration_role(conn)` in `migrations/env.py`; leave `src/local_sync.py` on its explicit URL (local-only loader)
- [X] T017 [P] [US2] siweb-cost-writer: `db_engine()` in `services/siweb-cost-writer/src/job.py` and `src/main.py` (with `db_configured()` for the conditional); `db_engine()` plus `assume_migration_role(conn)` in `migrations/env.py`
- [X] T018 [US2] Run each changed service's test suite and `infra/tests`; fix tests that patched `create_engine` or read the variable in a way the helper changed
- [ ] T019 [US2] **OPERATOR** Set `DB_IDENTITY_SERVICES=forecast,inventory,procurement,bff,connector,costwrite`, deploy, and confirm quickstart section 3: all migration jobs finish, apps healthy, one run of each worker, retention and connector job, no database sign-in error after more than one hour (target two), connection log lists only identity names for `mmi`; record the result in the internal wiki

**Checkpoint**: SC-002 and SC-003 met.

---

## Phase 5: User Story 3 - Migrations keep table ownership (Priority: P3)

**Goal**: prove that objects created by a migration under a member login are owned by the replaced role, and that a login that may not switch stops before any change.

**Independent Test**: quickstart section 4.

- [X] T020 [US3] Add a test to `infra/tests/test_migrations_postgres.py` (local PostgreSQL container, synthetic roles only): create a login that is a member of one service role, run that service's migrations as the login with `MMI_DB_MIGRATION_ROLE` set, and assert every table in the schema is owned by the service role
- [X] T021 [US3] In the same file add the refusal case: a login that is not a member, same settings, migration fails on `SET ROLE` and the schema has no new objects
- [ ] T022 [US3] **OPERATOR** After the first real migration that creates an object under an identity, compare its owner with an older table of the same schema (quickstart section 4)

**Checkpoint**: SC-005 met.

---

## Phase 6: User Story 4 - Developers and tests keep working without Azure (Priority: P4)

**Goal**: local environment and test suite unchanged and offline.

**Independent Test**: quickstart section 1.

- [X] T023 [US4] Confirm `infra/compose.yaml` still starts every service with `MMI_DATABASE_URL` only (`infra/tests/test_compose_smoke.py` passes) and that `services/siweb-connector/tests/test_refuse_mixed_local_data.py` and the local loader still pass
- [X] T024 [US4] Run the project's lint, type-check and full test commands and `python -m gates run` from `scripts/` with no Azure sign-in; all pass with no call to Azure or the real database (SC-006)

---

## Phase 7: Polish and cleanup

- [X] T025 [P] Document the settings in `docs/runbooks/azure-bootstrap.md`: the identity variables and `AZURE_CLIENT_ID`, the local `MMI_DATABASE_URL` option, which one production uses, the `DB_IDENTITY_SERVICES` rollout steps and how to go back, and what the administrator does outside the repository (logins, right to switch role, disabling password sign-in, removing the secrets)
- [ ] T026 Cleanup change, only after T019 is confirmed: in `infra/bicep/main.bicep` and `infra/bicep/modules/costWriter.bicep` remove `dbIdentityServices`, `dbSecret`, `dbEnv`, the database-URL entries in `secretGrants`, `databaseUrlSecretName` and `dbUrlPrefix`, so identity settings are unconditional (SC-004); remove the variable from `.github/workflows/deploy.yml` and `infra/bicep/main.bicepparam.example`
- [ ] T027 In the same cleanup change make `db_engine()` in `packages/contracts/python/mmi_common/pgconnect.py` refuse `MMI_DATABASE_URL` when `MMI_ENV=prod`, with a test in `packages/contracts/tests/test_pgconnect.py` (FR-006, research D6)
- [X] T028 Mark `infra/postgres/bootstrap.sh` and the secrets table in `docs/runbooks/azure-bootstrap.md` as the password setup used before this feature (the script is not deleted and not run)
- [X] T029 Search the diff for literal host names, identity names, GUIDs and tokens (`git diff main... | grep -nE '[0-9a-f]{8}-[0-9a-f]{4}-|postgres\.database\.azure\.com'`) and confirm none (SC-007); in the same diff confirm no statement creates, alters, grants to or drops a role, nothing under `infra/postgres/` changes behaviour, and no command deletes or disables a Key Vault secret (`git diff main... | grep -niE 'create role|alter role|drop role|grant |revoke |secret delete|secret set-attributes'`) (FR-009)
- [ ] T030 Write the final report (FR-016): in the PR description, what changed per service in generic terms and a pointer to `specs/023-entra-db-auth/research.md` for the connector and cost-writer role answers; in the internal wiki, what could not be verified and the operator results from T012, T019 and T022

---

## Dependencies

- T001, T002 → T003 → all story phases. T004 → T005 → T007 → T008 (T006 in parallel).
- US1 (T009 to T012) needs Phase 2. US2 code tasks (T013 to T017) can be written in parallel with US1 but are deployed only after T012 succeeds (FR-013).
- US3 tests (T020, T021) need T003 and can run any time after it; T022 needs T019.
- US4 (T023, T024) after T018.
- T026 and T027 only after T019; they are a second change (second PR) because unswitched services still need the password path until then.

## Parallel examples

- Phase 2: T004 (Bicep) alongside T002 → T003 (helper); T006 alongside both.
- Phase 4: T013, T014, T015, T016, T017 touch different services and can be done together.
- T020 and T025 can be done while waiting for the operator tasks.

## Implementation strategy

1. **MVP**: Phases 1 to 3. One PR with the helper, the Bicep switch (default off) and the forecast service; deploy with the pilot variable.
2. **Rollout**: Phase 4 code in the same or a second PR; flip the variable to all six once the pilot is confirmed.
3. **Proof and docs**: Phases 5 to 6 and T025.
4. **Cleanup PR**: T026 to T030 after the one-hour confirmation. The administrator then disables password sign-in and removes the secrets.

---

## Phase 8: Convergence

- [X] T031 Add `infra/tests/test_db_identity_wiring.py`: read `infra/bicep/main.bicep` as text and assert that each of the six service keys is paired with its own identity, schema and role in its `dbEnv(...)` line (per `specs/023-entra-db-auth/data-model.md`), that every `dbSecret(` call and every database-URL secret grant is guarded by the same service's switch, and that `MMI_DATABASE_URL` appears only inside the `dbEnv` function per FR-008 (partial)
- [X] T032 Update the comment in the six `services/*/alembic.ini` files and the environment lines of the docstrings in `services/forecast-service/src/job.py`, `services/siweb-connector/src/job.py` and `services/siweb-cost-writer/src/job.py` to say the database settings come from `mmi_common.pgconnect` (identity settings in production, `MMI_DATABASE_URL` locally) per FR-015 (partial)

---

## Phase 9: Convergence

- [X] T033 In `services/api-bff/src/db/engine.py` hand over to `db_engine()` only when `MMI_DB_HOST` is set and keep the original `url or MMI_DATABASE_URL` resolution otherwise, so a SQLite URL in `MMI_DATABASE_URL` still goes through the SQLite branch; add a test in `services/api-bff/tests` per US4/AC1 (contradicts)
- [X] T034 In `docs/runbooks/azure-bootstrap.md` state that a redeploy stops managing a switched service's permission on its database secret but does not delete it, and that the administrator removes it together with the secret per FR-008 (partial)
- [X] T035 Strip spaces from `dbIdentityServices` before splitting in `infra/bicep/main.bicep` and cover it in `infra/tests/test_db_identity_wiring.py` per FR-013 (partial)
- [X] T036 Reword the comment in `infra/postgres/bootstrap.sh` and the matching runbook sentence: the script still creates the database, schemas and roles of a new environment; only its password secrets are no longer read by a service on its identity per FR-015 (contradicts)
