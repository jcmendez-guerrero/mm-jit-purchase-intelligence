# Research: First real data visible in the deployed system

Evidence was read from the deployed environment on 2026-12-25 without changing anything. Resource names and log extracts are kept out of this public repository.

## R1. Processes cannot identify themselves

**Finding**: every workload runs with a *user-assigned* managed identity (`containerApp.bicep`, `containerAppJob.bicep`). The code uses `DefaultAzureCredential()`, which looks for a *system-assigned* identity unless it is given a client id. No setting provides one, so every token request ends in "Unable to load the proper Managed Identity". Database access works because its connection string arrives as a platform secret reference.

**Decision**: the two Bicep modules add `AZURE_CLIENT_ID` to the container's settings, read from the identity that the module already receives. No Python change: `DefaultAzureCredential` takes the client id from that variable ([reference](https://learn.microsoft.com/en-us/python/api/azure-identity/azure.identity.defaultazurecredential)).

**Rationale**: one place covers every app and job, including the cost writer, and a future workload cannot forget it. The code has seven separate uses of the credential; none needs to change.

**Alternatives**: passing `managed_identity_client_id` at each of the seven uses (more code, easy to miss one); switching to system-assigned identities (every role assignment would have to be recreated).

## R2. Services cannot obtain access to each other

**Finding**: jobs and services call each other with an Entra token for `api://mmi-<service>` (`mmi_common/servicetoken.py`). Only the web sign-in application was found in the directory, so there is no destination to ask for. Feature 021 left this as an open check. There is also a mismatch in our validation: `MMI_ISSUER` is the v2.0 issuer, but in v2.0 tokens `aud` is always the API's client id, never `api://…` ([claims reference](https://learn.microsoft.com/en-us/entra/identity-platform/access-token-claims-reference)). With v1.0 tokens the audience would match and the issuer would not. No Entra service token can pass today.

**Decision**:

1. Register two API applications, for inventory-service and forecast-service, the only ones called with Entra tokens while the cost writer is off. Each has token version 2, the identifier `api://mmi-<service>`, one application role `viewer`, and assignment required.
2. Assign that role only to the callers that need it: forecast and procurement on inventory; inventory and procurement on forecast.
3. The receiving service gets its API client id in a new setting, `MMI_ENTRA_AUDIENCE`, used only for Entra tokens. The gateway's user tokens keep the `api://mmi-<service>` audience (ADR-025).
4. A script, `scripts/setup-service-identities.sh`, does steps 1 and 2 and can be run again without duplicating anything. The owner runs it once, because it needs directory permissions that the deployment identity must not have.

**Rationale**: no stored secret (FR-015), audience-scoped identities as Constitution IV requires, and little code. Version 2 applications are exempt from the policies that refuse identifiers without a tenant or application id ([identifier restrictions](https://learn.microsoft.com/en-us/entra/identity-platform/identifier-uri-restrictions)).

**Alternatives**: a signing key per service in the ADR-025 style (adds stored keys and rotation); one application for all services (loses audience scoping); letting the gateway issue service tokens (makes every job depend on the gateway).

**Later**: the cost writer and the customer contacts service are also called with Entra tokens, by procurement-service, and the cost writer calls procurement-service. They are switched off today. Before either is enabled, the services called need their own registration and `MMI_ENTRA_AUDIENCE`.

**Limit**: role changes can take time to take effect and the platform caches tokens for about 24 hours ([managed identities in Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)). Run the script before the deployment, not after.

## R3. One failing service breaks the indicators

**Finding**: `GET /dashboard/indicators` returns 500 when forecast-service cannot be reached; `GET /dashboard/summary` already falls back to actual demand.

**Decision**: indicators use the same fallback as the summary and log a fixed marker, `FORECAST_UNAVAILABLE`. The existing basis label already tells the user which demand is used.

**Alternatives**: retry in the request (slower screen, same result).

## R4. The collection alerts were never created

**Finding**, from the failed deployment of 2026-11-08:

- `sync-stale` asks for a 36-hour window. Azure accepts 5 minutes to 24 hours in fixed steps, or 48 hours.
- `sync-failed`, `quota-denied` and `allowlist-refused` name a log column that did not exist before the first job had run, so the query was refused.
- After that, alerts were switched off for deployments, which also left out every rule added later.

**Decision**: use a 48-hour window and filter on the last 30 hours inside the query (FR-011); read the column with `column_ifexists`, so the first deployment also works; add a `worker-failed` rule on the existing `WORKER_FAILED` marker, one message per process; limit each cause to one message per day with `muteActionsDuration` and no auto-resolve. The owner then sets `DEPLOY_ALERTS` to `true`.

**To verify at deployment**: the documentation consulted states neither the longest mute nor its relation with auto-resolve. The what-if and the first deployment confirm it. Fallback: evaluate `sync-failed` once a day.

**Cost**: Azure charges per rule and month: EUR 0.46 when evaluated every 15 minutes and EUR 1.37 every 5 minutes (public price list, North Europe, 2026-12-25). Hourly rules are counted here at the 15-minute price. The six rules to be created, with the process rule counted once for each of its three processes, add about EUR 4.60 a month, 4 % of the shared EUR 120.

**Expected messages**: until the first-connection check has passed, the collection reports `check_required` and sends one message a day. That is correct behaviour, and it also proves that the collection alert works. Running the check on the day of the deployment avoids more.

**Alternatives**: `skipQueryValidation` (would also hide real mistakes in a query).

## R5. Deployment verification

**Finding**: the deployment reports success after migrations, which only need the database. That is why two successful deployments left nothing working.

**Decision**: a module `mmi_common.preflight`, run by each service's migration job after `alembic upgrade head`. Those jobs already use the same identity and settings as the service, and the workflow already waits for them and fails with them. Checks, chosen from the settings that are present:

| Setting present | Check |
| --- | --- |
| Queue address | obtain a token; for services that consume, peek at their own queue |
| Blob address | list at most one name in each configured container the identity may read |
| Key Vault address and ERP secret name | read the secret and discard it |
| Address of another service called with Entra | call its existing `GET /whoami` and require the role `viewer` |

The workflow stops at the first failed job today. With a verification inside those jobs, that would leave later services without their migrations while the new versions already run. The loop therefore runs every job, remembers the failures and fails at the end.

The called service may be scaled to zero, so the `/whoami` call waits up to 60 seconds for it. The queue to peek at is passed as an argument, because it is fixed in each service's code and not in its settings.

It never contacts the ERP and prints only `PREFLIGHT_OK` or `PREFLIGHT_FAILED dependency=<fixed name> type=<exception type>`.

**Limit**: permission to *send* to a queue cannot be proved without sending a message, so for senders only the token is checked. The first collection proves the rest.

**Alternatives**: a readiness check in each service (would take a service out of use when a neighbour is down, and does not cover jobs); a separate verification job per service (more resources for the same identity and image).

## R6. Starting the check or a collection by hand

**Finding**: the runbook starts the check with `az containerapp job start --command … --args …`. In the installed Azure CLI (2.76.0) those options are ignored unless `--image` is also given, and with `--image` the settings are not inherited. The documented command would therefore run the normal collection, not the check, without saying so.

**Decision**: `scripts/start-connector-job.sh check | accept <kind> | sync`. It reads the job's own definition, replaces only the command (and, for `sync`, adds the existing `MMI_IGNORE_NIGHT_WINDOW`), and starts one execution. It refuses to start when an execution is already running. The hourly allowance is counted in the database, so the limit holds (FR-006).

**Alternatives**: extra manual jobs in Bicep (three more resources, and `accept` needs an argument anyway).

## R7. Telling screens apart

**Finding**: inventory-service already stores the state of each kind of data (`sync_status`, feature 022), but only exposes it to administrators. An attempt whose identity fails cannot send its status, because that also needs the queue and the blob store.

**Decision**: a small read, `GET /status/data`, open to any role with ERP screens (not `shop` alone), returns one overall state (see `data-model.md`). A single banner in the application shell shows it on every screen that depends on ERP data. Silence for more than 30 hours counts as failing, which covers attempts that could not report.

**Rationale**: one component and one rule instead of changing each empty state. When the state is `complete` the banner is absent and the ordinary messages apply.

**Alternatives**: editing every empty state (about a dozen screens, and they would drift); a new store for attempts (still unreachable when the identity fails).

## R8. Saved positions from earlier versions

**Finding**: in the 14 nights reviewed no run got as far as saving a position. Earlier nights were not reviewed. The runbook asks for a manual database statement.

**Decision**: a connector migration deletes the `movements` checkpoint once. Movements already stored are recognised by their identifier, so repeating the read creates no duplicates. The manual step leaves the runbook.
