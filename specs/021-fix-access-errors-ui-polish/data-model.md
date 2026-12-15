# Data model: feature 021

No database table changes. The entities below live in the session cookie, in tokens or in configuration.

## Signed-in session (gateway cookie, `services/api-bff/src/auth/session.py:SessionData`)

| Field | Change | Notes |
|-------|--------|-------|
| `user_id` | unchanged | Entra object id; never shown in the UI (FR-018) |
| `email` | unchanged | already stored; now returned by `/api/me` |
| `name` | **new**, optional `str` | Entra `name` claim; empty string when absent; at most 120 characters |
| `roles` | unchanged in the cookie | **granted** roles; expanded by `effective_roles` on each request, never written back expanded |
| `mfa_auth_time`, `csrf_token`, `exp` | unchanged | |

Old cookies without `name` must still parse (default `""`).

## Role

`viewer`, `buyer`, `approver`, `admin`. The inclusion rule is a fixed table in `mmi_common.auth`:

| Granted | Effective |
|---------|-----------|
| admin | admin, approver, buyer, viewer |
| approver | approver |
| buyer | buyer |
| viewer | viewer |

The effective set is the union over all granted roles. Inactive or unknown-to-registry rules are applied **before** expansion (unchanged).

## Principal (services, `mmi_common.auth.Principal`)

| Field | Change |
|-------|--------|
| `subject` | unchanged (user id or service identity) |
| `roles` | now the **effective** set |
| `granted_roles` | **new**: the roles exactly as in the token |
| `auth_time`, `claims` | unchanged |

## User token (gateway → service)

See [contracts/user-token.md](contracts/user-token.md). Lifetime 5 minutes, one audience per service, signed RS256 with `kid`.

## Configuration (no secrets in the repo)

| Name | Where | Value source |
|------|-------|--------------|
| `MMI_BFF_SIGNING_KEY` | gateway | Key Vault secret `<prefix>-bff-signing-key` (private PEM), identity `idBff` only |
| `MMI_USER_ISSUER` | gateway + services | fixed string `mmi-api-bff` |
| `MMI_USER_ISSUER_PUBLIC_KEY` | services | Key Vault secret `<prefix>-bff-signing-pub` |
| `MMI_USER_ISSUER_PUBLIC_KEY_PREV` | services, optional | previous public key during rotation |
| `MMI_DEV_ISSUER_URL` | dev only | unchanged; when set (and `MMI_ENV=dev`) it takes precedence, so local development is unchanged |
