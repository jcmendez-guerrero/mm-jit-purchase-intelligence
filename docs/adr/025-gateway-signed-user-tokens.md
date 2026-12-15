# ADR-025: The gateway signs the user tokens it sends to services

- Status: accepted (owner, 2026-12-15)
- Date: 2026-12-15
- Deciders: owner
- Feature: specs/021-fix-access-errors-ui-polish

## Context and problem statement

The gateway calls inventory-, forecast-, procurement-service and the cost writer on behalf of the signed-in user. Each service takes the acting user, the roles and the last second-factor time from the bearer token (`sub`, `roles`, `auth_time`). Locally a dev issuer signs that token. In Azure nothing did: `get_downstream_token` raised "no identity issuer configured", and every panel showed "No se pudo verificar la identidad". The app was unusable once deployed.

## Decision drivers

- Services must keep knowing who the user is, which roles they hold (after the in-app registry's revoke and deactivate rules) and how recent their second factor is, so fresh-MFA, no-self-approval and audit keep working.
- No new paid resource (shared EUR 120/month), no secrets in the repository.
- Constitution IV: service-to-service calls use authenticated, audience-scoped identities.

## Considered options

1. **Gateway-signed user tokens.** The gateway signs a short-lived, single-audience RS256 token with a private key that only its identity can read from Key Vault; services verify it with the public key.
2. **Entra on-behalf-of.** The session keeps the user's access token; each service gets an app registration, scope and per-user role assignments.
3. **Managed-identity token plus an `X-User-ID` header.**
4. **Run the dev issuer in Azure.**

## Decision outcome

Option 1. The gateway already authenticates users and is the authority on roles (the registry wins), so signing what it already decides adds no new trust root. The claims are those of the dev issuer (`iss`, `aud`, `sub`, `roles`, `auth_time`, `iat`, `exp`, plus `kid` in the header), recorded in `packages/contracts/dto/user_token.v1.schema.json`, so service code only changes configuration. Lifetime 300 s; the gateway reuses a token for at most 240 s so a cached token always has a minute left.

Option 2 was rejected: it moves roles from the registry to Entra (revocation no longer immediate), needs four app registrations and per-user assignments, and `auth_time` is not reliably present in access tokens. Option 3 was rejected: an unsigned header would let anything that can reach a service forge the acting user, which defeats self-approval checks and audit. Option 4 was rejected: the dev issuer keeps its key in memory per process and is guarded to `MMI_ENV=dev`.

Services trust two issuers: the gateway (users) and the existing Entra or dev issuer (worker jobs using managed identities). The issuer is chosen by the token's `iss` before verification.

### Role inclusion and the override rule

In the same feature an administrator includes the approver, buyer and viewer roles (`mmi_common.auth.effective_roles`). The token carries the roles the user holds; each service expands them when it validates. Constitution I says the admin who sets a cost override MUST NOT release it and "a different buyer MUST release it": with role inclusion an admin counts as a buyer, so a different admin may release an override, and the person who set it never may. Separation-of-duty checks compare people, not roles, so they are unchanged.

### Consequences

- Good: works in every environment with the same claim shape; no extra network call per request; no new resource.
- Bad / residual risk: a compromised gateway could mint tokens for any user. It could already act as any user, because it holds the session secret and decides roles, so the exposure does not grow. Key rotation is manual: run `scripts/setup-bff-signing-key.sh --rotate` and redeploy; the services accept the previous public key during the change.

## Follow-up

- Verify that worker jobs' managed-identity tokens validate in Azure (quickstart step 6.5 of feature 021).
