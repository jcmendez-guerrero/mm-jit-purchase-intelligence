# Data Model: Database sign-in with each service's own identity

No table, column or migration changes. The feature changes configuration only.

## Service database mapping

Generic names only; the identity name and client ID are resolved by Bicep at deployment.

| Service key | Directory | Schema | Replaced role | Secret key (kept, no longer referenced) | Jobs |
|-------------|-----------|--------|---------------|-----------------------------------------|------|
| `forecast` | `services/forecast-service` | `forecasting` | `forecasting_svc` | `forecast` | migrate, worker, retention, forecast job |
| `inventory` | `services/inventory-service` | `inventory` | `inventory_svc` | `inventory` | migrate, worker, retention |
| `procurement` | `services/procurement-service` | `procurement` | `procurement_svc` | `procurement` | migrate, worker |
| `bff` | `services/api-bff` | `bff` | `bff_svc` | `bff` | migrate, worker |
| `connector` | `services/siweb-connector` | `integration` | `integration_svc` | `connector` | migrate, sync job |
| `costwrite` | `services/siweb-cost-writer` | `costwrite` | `costwrite_svc` | `costwrite` | migrate, writer job (both conditional) |

## Connection settings

See [contracts/db-connection-settings.md](contracts/db-connection-settings.md).

## Sign-in mode

| Mode | Selected when | Allowed in production |
|------|---------------|-----------------------|
| identity | `MMI_DB_HOST` is set | yes (the only one after cleanup) |
| password | `MMI_DB_HOST` unset and `MMI_DATABASE_URL` set | only during the staged rollout; refused after cleanup |
| none | neither set | no: refuse to start (gateway outside production: SQLite, as today) |

## Rollout state per service

`password` → `identity (pilot or stage)` → `confirmed in the connection log` → `password wiring deleted`. Going back from `identity` to `password` is possible until the administrator disables password sign-in.
