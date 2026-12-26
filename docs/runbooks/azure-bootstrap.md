# Azure bootstrap and first deployment

One-time setup that sits outside the pipeline, then the pipeline does every later deployment. All names, ids and
secrets are placeholders here: the real values stay in the git-ignored parameter file, GitHub secrets/variables and
Key Vault (repository is public).

## 1. What is shared and what is created

Shared and **referenced, not created**: container registry, Key Vault, PostgreSQL flexible server, Log Analytics workspace.
Created by `infra/bicep/main.bicep` in the MMI resource group: Container Apps environment (consumption only), storage
account + queues, one user-assigned identity per workload, apps, jobs, alerts, budget.

## 2. Secrets to create in Key Vault (values never leave Azure)

| Secret | Created by | Read by |
|---|---|---|
| Siweb read-only token (name = `siwebReaderSecretName`) | you, once (token-rotation runbook) | connector only |
| Siweb writer token (name = `siwebWriterSecretName`) | you, only when the cost writer is enabled | cost writer only |
| `mmi-db-url-<service>` (connector, inventory, forecast, procurement, bff, costwrite) | `infra/postgres/bootstrap.sh` | that service only, and only until it signs in with its identity (section 3) |
| `mmi-bff-session-secret` | `openssl rand -base64 48 \| az keyvault secret set --vault-name <kv> --name mmi-bff-session-secret --file /dev/stdin` | api-bff only |

The Key Vault must use Azure RBAC authorization (the pipeline grants Secrets User per secret). Secrets referenced in
`main.bicep` must exist before the first deployment, otherwise the role assignment step fails.

## 3. Database

Run `infra/postgres/bootstrap.sh` once from a machine that can reach the server (set the inputs described in the script).
It creates database `mmi`, one schema and role per service, and stores each connection string in Key Vault.
Schema changes afterwards are applied by the migration jobs (`<job-prefix>-mig-<service>`), which the deploy workflow starts.

A new environment still needs the script once for the database, schemas and roles. Since feature 023 a service signs in
to the database with its own managed identity, so the password secrets the script stores are no longer read by a
switched service.

### Database sign-in with the service identity (feature 023)

Each service and job gets its database settings from `main.bicep` in one of two forms:

| Mode | Settings | Used by |
|---|---|---|
| identity | `MMI_DB_HOST`, `MMI_DB_NAME`, `MMI_DB_USER` (the identity's name), `AZURE_CLIENT_ID` (the identity's client id), `MMI_DB_SCHEMA`, and `MMI_DB_MIGRATION_ROLE` for the migration job | production, for every service listed in `DB_IDENTITY_SERVICES` |
| password | `MMI_DATABASE_URL` | local development, Compose and tests; in production only for a service not switched yet |

In identity mode every new connection asks for a current Entra token (it lasts about an hour and is never stored or
logged), the connection is always encrypted, and identity mode wins if both forms are set. The migration job switches to
the service's role first, so new tables keep the owner of the existing ones.

Done by the server administrator, outside this repository: register a database login for each identity, make it a member
of the service's role with the right to switch to it, and, once every service is confirmed, disable password sign-in
and remove the `mmi-db-url-*` secrets. A redeploy stops managing a switched service's permission to read its secret but
does not delete it: remove that role assignment on the secret together with the secret.

Rollout, one service first:

1. Set the repository variable `DB_IDENTITY_SERVICES` to `forecast` and run the deploy workflow.
2. Check that the forecast migration job finished, the app is healthy and returns data, its blob and queue calls work,
   and the server's connection log shows the identity and no longer the old role.
3. Set the variable to `forecast,inventory,procurement,bff,connector,costwrite` and deploy again. Check the same for
   every app and job, and that no database sign-in error appears after more than one hour.

To go back, remove the service's key from the variable and redeploy: its password secret is still in Key Vault. Record
the results in the internal wiki, not in this repository.

## 4. GitHub (repository settings, not committed)

- Environment `production` with required reviewers.
- Secrets (the repository is public: anything that names or locates a resource is a secret, so it is masked in the logs):
  `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP`, `ACR_NAME`, `MMI_WORKLOAD`,
  `STORAGE_ACCOUNT_NAME`, `LOG_ANALYTICS_ID`, `REGISTRY_ID`, `KEY_VAULT_ID`, `POSTGRES_HOST`, `ALERT_EMAIL`,
  `SIWEB_BASE_URL`, `SIWEB_READER_SECRET_NAME`, `SIWEB_WRITER_SECRET_NAME`, `ENTRA_CLIENT_ID` (sign-in app
  registration), `INVENTORY_API_CLIENT_ID` and `FORECAST_API_CLIENT_ID` (section 6) and optional `PUBLIC_BASE_URL` (empty: the web app's own Container Apps URL).
- Variables (non-identifying flags only): `MMI_ENVIRONMENT`, optional `DEPLOY_COST_WRITER` and `DEPLOY_ALERTS`
  (default `false`), and optional `DB_IDENTITY_SERVICES` (section 3; empty keeps the password secrets).
- The deploy identity needs a federated credential for the subject GitHub presents. With immutable subjects (the
  default for new repositories) that is `repo:<owner>@<owner id>/<repo>@<repo id>:environment:production`; check it with
  `gh api repos/<owner>/<repo>/actions/oidc/customization/sub`. A new credential can take several minutes to reach every
  Entra replica: logins fail intermittently with AADSTS700213 until it has.

## 5. Azure permissions of the deploy identity

Contributor and a role-assignment role (for example Role Based Access Control Administrator, ideally constrained to the
Azure built-in roles used here: AcrPull, Key Vault Secrets User, Storage Blob/Queue Data roles) on the MMI resource group;
AcrPush and the role-assignment role on the registry; the role-assignment role on the Key Vault; read and list keys on the
Log Analytics workspace (the environment reads its shared key at deployment time, it is never output).

## 6. Entra ID (service-to-service tokens)

Services validate tokens with `MMI_ISSUER` / `MMI_JWKS_URL` (tenant-based, v2.0) and audience `api://mmi-<service>`.
inventory-service and forecast-service are called by other services with their managed identities, so each needs an
application registration (ADR-027). Create both, once, after the workload identities exist and before the deployment that
uses them:

```bash
scripts/setup-service-identities.sh <resource-group> <identity-prefix>
```

`<identity-prefix>` is what comes before `-inventory` in the identity names. The script creates the registrations (v2 tokens,
role `viewer`, assignment required), assigns the role to the callers and prints the two client ids: store them as the GitHub
secrets `INVENTORY_API_CLIENT_ID` and `FORECAST_API_CLIENT_ID`. It creates no password, and running it again changes nothing.
It needs a person who may register applications and assign app roles; the deploy identity must not have that right.

### Human sign-in (web app)

People sign in through the BFF with the OIDC authorization-code flow (PKCE); the browser never holds a token. Create an
app registration (single tenant) with the web redirect URI `<public URL>/api/auth/callback` and app roles `viewer`,
`buyer`, `approver`, `admin`, `shop` ("Tienda": special orders only, feature 022), and assign people to those roles. Put its client secret in Key Vault under
`entraClientSecretName` and pass `entraClientId` and `publicBaseUrl` to the deployment. The BFF reads
`MMI_ENTRA_TENANT_ID`, `MMI_ENTRA_CLIENT_ID`, `MMI_ENTRA_CLIENT_SECRET` and `MMI_ENTRA_REDIRECT_URI`.

A person's roles come from the in-app registry when they are listed there (administration screen), otherwise from the
app roles in the token, otherwise `viewer`. Approvals need fresh MFA: it is taken from `auth_time` (or `iat` when `amr`
contains `mfa`); with no MFA evidence the session starts with no fresh MFA and approvals are refused. Locally, with
`MMI_ENABLE_DEV_LOGIN=1`, the login page offers a role chooser instead; production refuses it.

## 7. Known limits of this deployment

- Cost writer is off by default (`deployCostWriter = false`) until T135 is verified on a non-production record.
- The daily forecast job is off (`deployForecastJob = false`): `job.py` needs a static inventory token today.
- Derived artifacts (demand, forecast, proposals) use local-file writers only; they do not survive a container restart.
- The queue roles are granted at storage-account scope.
- First deployment may need one re-run if role assignments have not propagated when the apps read their Key Vault secrets.
