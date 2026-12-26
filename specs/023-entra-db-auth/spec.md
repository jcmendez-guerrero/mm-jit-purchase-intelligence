# Feature Specification: Database sign-in with each service's own identity

**Feature Branch**: `023-entra-db-auth`

**Created**: 2026-12-26

**Status**: Draft

**Input**: User description (shortened; real host name, identity names and client IDs removed because this repository is public, AGENTS.md rule 1): "Switch every MMI service from password-based PostgreSQL connections to Microsoft Entra authentication with its own user-assigned managed identity, so password sign-in can be disabled on the shared database server. Each service and job reads a full connection URL from a Key Vault secret today. Replace it with host, database and user settings plus a short-lived token fetched at connection time. Keep the password path for local development and tests. Migration jobs take on the replaced role so new tables keep the same owner. Update deployment definitions, tests and the environment-variable documentation. Do not change roles, grants or server settings; do not delete the secrets; never log secrets or tokens; tests must not call the real database or Azure. Deploy one service first, confirm, then the rest."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One pilot service signs in with its identity (Priority: P1)

The platform operator deploys one service (the forecast service) so that it signs in to the database as its own identity, with no stored password. The operator confirms it in the server's connection log before any other service is touched.

**Why this priority**: It proves the whole chain (identity, database login, short-lived credential, encrypted connection) on one low-risk service. If it fails, only that service is affected and it can go back to its previous version, which still works because the password secret is untouched.

**Independent Test**: Deploy only the pilot service with the new settings. The server's connection log shows the pilot's identity as the user, and the service answers its health check and a normal request.

**Acceptance Scenarios**:

1. **Given** the pilot's database login is registered by the administrator, **When** the pilot service starts with the identity settings, **Then** it connects as its identity and serves requests normally.
2. **Given** the pilot is running on its identity, **When** the operator reads the server's connection log, **Then** the pilot appears under its identity name and not under its old role name.
3. **Given** the pilot's database login is not yet registered, **When** the pilot starts, **Then** it fails with a clear sign-in error that contains no credential, and the previous version of the pilot keeps working with its password.

---

### User Story 2 - Every service and job signs in with its identity and stays connected (Priority: P2)

After the pilot is confirmed, the remaining services (gateway, inventory, procurement, Siweb connector, cost writer) and all their jobs (queue workers, retention jobs, scheduled jobs) sign in with their own identities. Long-running services keep working for hours, even though each credential lasts about one hour.

**Why this priority**: Password sign-in can only be disabled on the server once nothing depends on it. One service left behind stops working that day.

**Independent Test**: Deploy all services and jobs with the identity settings, leave them running for more than one hour with normal activity, and read the server's connection log.

**Acceptance Scenarios**:

1. **Given** all services and jobs are deployed with identity settings, **When** the operator reads the server's connection log, **Then** only identity names appear for MMI and no old role name does.
2. **Given** a service has been running for more than one hour, **When** it opens a new database connection, **Then** the connection uses a credential that is still valid and no sign-in error occurs.
3. **Given** a service is configured for production, **When** the identity settings are missing or a credential cannot be obtained, **Then** the service refuses to start (or fails the operation) with a clear error, and never falls back to a password.
4. **Given** the web front end, **When** this feature is deployed, **Then** it is unchanged, because it has no database access.

---

### User Story 3 - Migrations keep table ownership unchanged (Priority: P3)

When a migration job runs under the service's identity, every table, index or other object it creates is owned by the same role that owns the existing objects of that service.

**Why this priority**: If new objects were owned by the identity instead of the role, later permissions and migrations would diverge between old and new tables. This is needed before the first migration runs on an identity, not before the pilot connects.

**Independent Test**: Run a migration job that creates an object, then check that object's owner against the owner of the service's existing tables.

**Acceptance Scenarios**:

1. **Given** a migration job signed in with the service's identity, **When** it creates a table, **Then** the table's owner is the role the identity replaces.
2. **Given** the identity cannot take on the replaced role, **When** the migration job starts, **Then** it stops before changing anything and reports why.

---

### User Story 4 - Developers and tests keep working without Azure (Priority: P4)

A developer runs the services locally, and the automated tests run, with the existing password connection (or the in-memory database), and nothing in them contacts Azure or the real database.

**Why this priority**: Local development and the test suite must not be broken by a production sign-in change, but nothing in production depends on it.

**Independent Test**: Run the local environment and the full test suite on a machine with no Azure sign-in and no network route to the real server.

**Acceptance Scenarios**:

1. **Given** a local environment with a password connection configured, **When** a service starts, **Then** it connects exactly as it does today.
2. **Given** the test suite, **When** it runs, **Then** it passes without any call to Azure or the real database; the identity path is exercised with a fake credential source.
3. **Given** the local-only data loader (feature 004), **When** it runs, **Then** it keeps using the local password connection.

---

### Edge Cases

- A credential expires while a job is still running: connections already open keep working; any new connection gets a fresh credential.
- Obtaining a credential fails for a moment (identity service unavailable): the connection attempt fails with a clear error; a service retries on its next request and a job fails that run and succeeds on its next scheduled run; no stale credential is reused.
- The service's tables are found today through a setting on its password role, which an identity signing in does not get: the connection itself must select the service's schema, or the service finds no tables.
- Naming the identity explicitly for database sign-in also names it for the service's existing storage, queue and Key Vault calls: those must keep working, and this is checked on the pilot.
- Both a password connection and identity settings are present in a production configuration: the identity is used; the password is ignored.
- A production configuration has neither: the service refuses to start.
- An error message or log line from a failed connection would include the connection details: the credential must not appear in it.
- The cost writer is deployed only when its switch is on; when it is off, its migration job must still be consistent with the new settings or stay untouched.
- The cost writer's secret uses the short key `costwrite`, not `costwriter` as its identity does; the deployment change must follow the real names, not an assumed pattern.
- A service is rolled back to its previous version after the switch: it still works, because its password secret and role are untouched until the administrator disables password sign-in.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Before any change, the plan MUST record how each service, queue worker, retention job, scheduled job and migration job opens its database connection today (language, driver, pooling, and every place the connection setting is read).
- **FR-002**: The plan MUST record which database role the Siweb connector uses today and what uses the cost-writer role, stating what was confirmed from the repository and what could not be confirmed on the live server.
- **FR-003**: In production, every service and job with database access MUST sign in as its own identity, using host, database and user settings plus a short-lived credential obtained for that identity; no stored database password is used.
- **FR-004**: Every new database connection MUST use a credential that is valid at that moment. A credential MUST NOT be kept for the lifetime of the process.
- **FR-005**: All database connections outside local development MUST be encrypted.
- **FR-006**: The password connection MUST remain available, selected by configuration, for local development and tests only. While the staged rollout is in progress, a production service not yet switched keeps its password connection, and identity settings win when both are present. Once every service is confirmed on its identity, a production configuration MUST NOT be able to use the password connection, and a production service MUST refuse to start without identity settings.
- **FR-007**: Each migration job MUST take on the role its identity replaces at the start of its session, so objects it creates have the same owner as the service's existing objects, and MUST stop before any change if it cannot.
- **FR-008**: Deployment definitions MUST give each app and job the new settings and MUST stop referencing its database-URL secret, including the identity's permission to read that secret. During the staged rollout this applies per switched service; the remaining password wiring is deleted from the definitions in a cleanup change after every service is confirmed.
- **FR-009**: The feature MUST NOT create, change or remove any database role, grant or server setting, and MUST NOT delete or disable any Key Vault secret.
- **FR-010**: Secret values and credentials MUST NOT be read into reports, printed or logged, including in error messages.
- **FR-011**: Real host names, identity names and client IDs MUST NOT be committed; the repository holds parameters and example templates only, and the real values are supplied at deployment time.
- **FR-012**: Automated tests MUST cover the identity path with a fake credential source and MUST NOT contact Azure or the real database.
- **FR-013**: The rollout MUST be staged: the pilot service is deployed and confirmed in the server's connection log before the other services are changed.
- **FR-014**: The identity library already used by the project MUST be reused; no second identity library is added.
- **FR-015**: The environment-variable documentation MUST describe the new settings, the local password option and which one production uses.
- **FR-016**: The final report MUST list what changed per service, what could not be verified, and the answers to FR-002. Results from the real environment and anything about security posture go to the internal wiki, not to this public repository or its pull requests.

### Key Entities

- **Service identity**: The identity attached to one app and its jobs; it is the database user in production. One per service with database access (six).
- **Replaced role**: The password role each identity is a member of and inherits permissions from; it stays the owner of the service's tables.
- **Database-URL secret**: The stored password connection per service; no longer referenced after this feature, removed later by the administrator.
- **Connection settings**: Host, port, database, user and sign-in mode (identity or password) given to each app and job.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After the pilot stage, the server's connection log shows the pilot service under its identity and 0 connections from it under its old role.
- **SC-002**: After full rollout, 100% of MMI connections in the server's log (6 services and all their jobs) are under identity names and 0 under old role names.
- **SC-003**: Every long-running service runs for more than one hour (target: 2 hours of observation) with 0 database sign-in errors.
- **SC-004**: After the cleanup change, 0 deployment definitions reference a database-URL secret.
- **SC-005**: Objects created by a migration after the switch have the same owner as the service's earlier objects in 100% of cases checked.
- **SC-006**: The project's lint, type-check and test commands pass, with 0 calls to Azure or the real database during tests.
- **SC-007**: 0 credentials, secret values, real host names, identity names or client IDs appear in the repository, logs or reports.
- **SC-008**: Shop staff and buyers notice no change: no downtime beyond a normal deployment and no new errors in the application.

## Assumptions

- **Found in the repository (2026-12-26)**: all six services are Python and share one way of connecting (same driver and pooling with a liveness check before reuse); the connection setting is read in each service's app, worker, job, retention and migration entry points (about 20 places), plus tests and the local environment.
- **Connector role**: the repository (role bootstrap script, local environment, migration tests) pairs the connector with `integration_svc`. The live secret was not read, so this is confirmed in code only.
- **Cost-writer role**: `costwrite_svc` is used by the cost-writer app, its job and its migration job. Its secret key is `costwrite`.
- An identity library is already used across the project for storage, queues and Key Vault; the gateway uses it only through the shared package and needs it declared as its own dependency (same library, not a second one).
- The administrator registers each identity's database login, makes it a member of the replaced role with the right to take on that role, and disables password sign-in afterwards. None of that is done by this feature.
- Each app and job already has its identity attached; only settings change.
- Real connection values (host, identity names, client IDs) are given by the operator at deployment time and stay out of the repository.
- Confirming SC-001 to SC-003 needs the operator's access to the server's connection log and a real deployment; they cannot be confirmed from the repository or the tests.
- No extra cost: no new resources are created (shared budget unchanged).
- The Siweb rules (read-only connector, documented writes) are not affected.
