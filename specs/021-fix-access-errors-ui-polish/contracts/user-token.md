# Contract: user token from the gateway to a service

**Version**: 1 · **Owner**: agent-00 (register in `docs/architecture/integration/contract-matrix.json` as `user-token`, kind `token`)

Issued by `services/api-bff` for every forwarded call made on behalf of a signed-in user. Accepted by inventory-, forecast- and procurement-service. (The cost writer is a job that calls procurement with its own managed identity; it does not receive user tokens.)

## Header

`{"alg": "RS256", "typ": "JWT", "kid": "<sha256 thumbprint of the public key, base64url>"}`

## Claims

| Claim | Type | Rule |
|-------|------|------|
| `iss` | string | `mmi-api-bff` (value of `MMI_USER_ISSUER`) |
| `aud` | string | the service audience, for example `api://mmi-procurement-service`; one audience per token |
| `sub` | string | the user's id (Entra object id or dev-login id) |
| `roles` | string[] | the user's **granted** roles after the registry check (never expanded) |
| `auth_time` | int (unix s) | the user's real last second-factor time; `0` when unknown (never "now") |
| `iat`, `exp` | int | `exp - iat` = 300 s |

No e-mail, name or other personal data is put in the token.

## Validation by services

1. Read the unverified `iss`. If it is `MMI_USER_ISSUER`, verify with `MMI_USER_ISSUER_PUBLIC_KEY` (or `…_PREV` when its `kid` matches). Otherwise use the existing Entra or dev validator.
2. Require `exp`, `iss`, `aud`, `sub`; the audience must equal the service's own.
3. `Principal.granted_roles = roles`; `Principal.roles = effective_roles(roles)`.
4. Any failure → 401 `auth_unauthenticated` (unchanged).

## Refusals the gateway shows

| Situation | Status | Code | es-ES text |
|-----------|--------|------|------------|
| Signing key missing or unusable | 503 | `authentication_unavailable` | "El servicio no está disponible temporalmente. Inténtalo de nuevo en unos minutos." |
| Role not held (after inclusion) | 403 | `auth_forbidden_role` | unchanged |
