# Contract: database connection settings

Environment variables read by `mmi_common.pgconnect`. This is the only interface the feature adds.

## Identity mode (production)

| Variable | Required | Value | Source in Bicep |
|----------|----------|-------|-----------------|
| `MMI_DB_HOST` | yes (selects this mode) | server host name | `postgresHost` parameter |
| `MMI_DB_NAME` | yes | database name | literal `mmi` |
| `MMI_DB_USER` | yes | the service identity's name | identity resource `name` |
| `MMI_DB_SCHEMA` | yes | the service's schema | per service |
| `AZURE_CLIENT_ID` | yes | the service identity's client ID | identity resource `properties.clientId` |
| `MMI_DB_MIGRATION_ROLE` | migrations only | role to take on before migrating | per service |

Fixed, not configurable: port 5432, `sslmode=require`, token scope for Azure Database for PostgreSQL.

## Password mode (local development and tests)

| Variable | Value |
|----------|-------|
| `MMI_DATABASE_URL` | full SQLAlchemy URL, as today |

## Behaviour

- `db_engine(**kwargs)` returns a SQLAlchemy engine; keyword arguments (for example `pool_pre_ping`) are passed through in both modes.
- Identity mode wins when both are set.
- A token is requested for every new connection and is never stored by the helper, logged or included in an error message.
- Identity mode with a missing required variable raises `RuntimeError` naming the variable.
- `MMI_ENV=prod` without `MMI_DB_HOST`: accepted with `MMI_DATABASE_URL` only until the cleanup change; refused afterwards.
- Neither mode configured: `RuntimeError`.
- `db_configured()` returns whether either mode is configured.
- `assume_migration_role(conn)` runs `SET ROLE` with the quoted value of `MMI_DB_MIGRATION_ROLE`, or does nothing when it is unset. A failure propagates before any migration statement.
