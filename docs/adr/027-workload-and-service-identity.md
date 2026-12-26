# ADR-027: Workload identity, service-to-service access and deployment verification

- Status: accepted
- Date: 2026-12-25
- Deciders: owner

## Context and problem statement

Every deployed process has its own user-assigned managed identity, but nothing tells the process which one to use, so it cannot obtain a token for the queues, the blob storage or Key Vault. Services that call each other also need a token for `api://mmi-<service>`, and no API with that name exists in the directory. Two deployments reported success in this state, because migrations only need the database (feature 023).

## Decision drivers

- No stored password or key (Constitution IV).
- One access grant per caller and per called service.
- A deployment that cannot work must not report success.
- No always-on resource, and no directory permission for the deployment identity.

## Considered options

1. Client id set by the two shared Bicep modules; one Entra application per called service; checks inside the migration jobs.
2. Client id passed at each use of the credential in Python; one application shared by all services; a separate verification job.
3. A signing key per service, as the gateway has (ADR-025).

## Decision outcome

Option 1.

- `containerApp.bicep` and `containerAppJob.bicep` set `AZURE_CLIENT_ID` from the identity they receive.
- `scripts/setup-service-identities.sh`, run by the owner, creates an application for each service called with an Entra token: inventory-service and forecast-service. Token version 2, one role `viewer`, assignment required.
- In version 2 tokens the audience is the application's client id. The receiver gets it in `MMI_ENTRA_AUDIENCE`, used only for Entra tokens. The gateway's user tokens keep `api://mmi-<service>` (ADR-025).
- Each migration job then runs `python -m mmi_common.preflight`, which checks what that service needs without contacting the ERP. The workflow runs every migration job and then fails if any failed.

### Consequences

- Good: a new workload cannot miss its identity; a missing permission is found by the deployment, not by the night run.
- Bad / residual risk: permission to send to a queue cannot be proved without sending a message. Role changes can take up to a day to reach cached tokens, so the script runs before the deployment.

## Follow-up

The cost writer and the customer contacts app are switched off. procurement-service calls them, and the cost writer calls procurement-service, with Entra tokens. Before either is enabled, each service called needs its own application and `MMI_ENTRA_AUDIENCE`.
