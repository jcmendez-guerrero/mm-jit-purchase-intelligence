# Quickstart: validating database sign-in with service identities

Settings are described in [contracts/db-connection-settings.md](contracts/db-connection-settings.md). Real host and identity values stay on the operator's machine and in the deployment secrets.

## 1. Local and tests (no Azure)

Prerequisites: the repository's Python environment; Docker for the Compose checks.

```bash
pytest packages/contracts/tests/test_pgconnect.py
```

Expected: identity mode asks the fake credential for a token on each new connection; password mode is unchanged; missing settings raise; no token appears in any error text.

Then run the project's lint, type-check and full test commands, and `python -m gates run` from `scripts/`. Expected: all pass with no network access to Azure or the real server. The Compose environment starts as before with `MMI_DATABASE_URL`.

## 2. Pilot (forecast)

Prerequisite: the administrator has registered the forecast identity's database login with the right to switch to `forecasting_svc`.

1. Set the workflow variable `DB_IDENTITY_SERVICES` to `forecast` and run the deploy workflow.
2. The forecast migration job finishes successfully.
3. The forecast app's health check passes and a forecast request returns data (this also proves the schema search path).
4. In the server's connection log the forecast identity appears and `forecasting_svc` no longer does (SC-001).
5. Blob and queue calls of the forecast service still work (checks the `AZURE_CLIENT_ID` change).

To go back: clear the variable and redeploy.

## 3. All services

1. Set `DB_IDENTITY_SERVICES` to `forecast,inventory,procurement,bff,connector,costwrite` and deploy.
2. Every migration job finishes; every app is healthy; worker, retention and connector jobs complete a run.
3. After more than one hour (target two) of normal activity there are no database sign-in errors in the logs (SC-003).
4. The connection log lists only identity names for the `mmi` database (SC-002).

## 4. Ownership check

After the first migration that creates an object under an identity, compare the new object's owner with an older table of the same schema (`\dt` in `psql` as the administrator). Expected: same owner (SC-005).

## 5. Cleanup

After step 3 is confirmed, deploy the cleanup change. Expected: no `db-url` secret reference or `MMI_DATABASE_URL` in the Bicep files (SC-004); services refuse a password URL in production. The Key Vault secrets are still there for the administrator to remove.
