# Research: Working screens for signed-in users and a consistent layout

All unknowns from the plan's Technical Context are resolved here.

## R1. Why every data panel says "No se pudo verificar la identidad"

**Finding**: The gateway (`services/api-bff/src/clients/base.py:get_downstream_token`) gets a per-user token for each back-office service only from `MMI_DEV_ISSUER_URL`. In Azure that variable is absent, so the function raises `RuntimeError("no identity issuer configured …")`, which `main.py` turns into `503 authentication_unavailable` on every forwarded call. The services themselves validate tokens against the Entra JWKS (`MMI_ISSUER`, `MMI_JWKS_URL` in `infra/bicep/main.bicep`) and take the acting user, roles and second-factor time from the token's `sub`, `roles` and `auth_time` claims. Nothing in Azure issues such a token today.

**Decision**: The gateway becomes the issuer of short-lived, audience-scoped user tokens in every environment. It signs them with an RSA private key held in Key Vault and readable only by the gateway's managed identity. Each service trusts that issuer through the matching public key, delivered as a Key Vault secret reference. The claim shape is the one the dev issuer already uses (`iss`, `aud`, `sub`, `roles`, `auth_time`, `iat`, `exp`, plus `kid`), so service code does not change apart from configuration. Token lifetime stays at 5 minutes, cached per (audience, user, roles, auth_time) as today.

**Rationale**:

- The gateway already authenticates users (Entra sign-in) and is the authority on roles (the in-app registry wins, `routes/rbac.py:effective_roles`). Signing what it already decides adds no new trust root.
- It keeps the real second-factor time (`auth_time`) that the cost writer and approvals need for fresh-MFA checks (FR-002). Entra access tokens from on-behalf-of exchange do not reliably carry it.
- It needs no new Azure resource: one Key Vault secret pair (EUR ~0), within the EUR 120 budget (Principle V).
- It satisfies Principle IV ("authenticated, audience-scoped identities"): each token is signed, short-lived and bound to one service audience.

**Alternatives considered**:

- *Entra on-behalf-of*: the session would have to keep the user's access token and refresh it; each service needs its own app registration, exposed scope and per-user role assignment; and roles would come from Entra, not from the in-app registry, which breaks immediate revocation. Rejected as heavy and less correct.
- *Managed-identity token plus an `X-User-ID` header*: services would have to trust an unsigned header for who the user is. That opens self-approval and audit forgery to anything that can reach a service. Rejected.
- *Running the dev issuer in Azure*: it generates a key in memory per process and is guarded to `MMI_ENV=dev`. Rejected.

**Worker jobs** (timer and queue jobs calling services with `mmi_common.servicetoken.service_token` and `DefaultAzureCredential`) still present Entra managed-identity tokens. Services must therefore accept two trusted issuers: Entra (service identities) and the gateway (users). `validator_from_env` gains an optional second issuer (`MMI_USER_ISSUER` plus `MMI_USER_ISSUER_PUBLIC_KEY`) and picks the issuer by the unverified `iss` header before verifying. Whether worker managed-identity tokens validate today (app registrations `api://mmi-*` with app roles) is not changed by this feature. It is a separate verification noted in quickstart step 6.

## R2. Failing early when the signer is missing (FR-004)

**Decision**: When `MMI_ENV` is not `dev`, the gateway's readiness check fails if the signing key cannot be loaded or parsed. Each service's readiness fails if `MMI_USER_ISSUER_PUBLIC_KEY` is missing. Container Apps readiness probes then mark the revision unhealthy at deploy time. `authentication_unavailable` stays the user-facing code for a runtime signing failure, but its Spanish text changes to "servicio no disponible temporalmente" (FR-003). The cause is logged without key material.

**Alternatives**: crashing at import was rejected because it hides the cause in restart loops; the readiness check reports it.

## R3. Key generation and rotation

**Decision**: A setup script in `scripts/` (alongside the existing session-secret setup) generates an RSA-2048 pair with Python `cryptography` and writes two Key Vault secrets: `<prefix>-bff-signing-key` (private PEM, read only by `idBff`) and `<prefix>-bff-signing-pub` (public PEM, read by service identities). `kid` is the SHA-256 thumbprint of the public key. Rotation means running the script and redeploying. During a rotation the services accept the previous public key too (`MMI_USER_ISSUER_PUBLIC_KEY_PREV`, optional) so in-flight 5-minute tokens are not refused.

**Alternatives**: a Key Vault *key* with remote signing (sign operation per token) was rejected because of latency on every call and per-operation cost. A JWKS endpoint served by the gateway was rejected because services would depend at startup on the gateway, a circular dependency.

## R4. Why an admin is refused, and role inclusion (FR-005–FR-008)

**Finding**: `require_roles(*allowed)` in the gateway and `TokenValidator.validate(required_roles)` plus about 160 inline checks such as `"approver" in principal.roles` in the services compare exact role names. Routes that list only `viewer` or `buyer` refuse an admin-only user (for example `routes/policies.py` with `require_roles("viewer")`).

**Decision**: One shared function, `mmi_common.auth.effective_roles(granted) -> frozenset`, expands `admin` to `{admin, approver, buyer, viewer}`. It is applied:

- in the gateway's `require_session` after the registry lookup, stored as `session.effective_roles`. `session.roles` stays the granted roles; `require_roles` and `/api/me`'s `roles` read the effective set;
- in `TokenValidator.validate`, so `Principal.roles` is the expanded set and every inline check in the services works unchanged.

The token keeps carrying only the **granted** roles. `Principal` gains `granted_roles` (the token's own claim), and audit writers that record a role use `granted_roles` (FR-008). The `/api/me` response returns both, so the UI shows the real role label.

**Separation of duties is untouched**: the self-approval checks compare `principal.subject` with the creator or last editor, and the constitution rule "the admin who sets an override MUST NOT be the person who releases it" compares subjects too. Neither depends on role names. Tests assert both still refuse an admin (FR-007). Deactivation and revocation are decided before expansion (`effective_roles` in `rbac.py` returns `None` for inactive users), so expansion never revives an account.

**Alternatives**: listing `admin` in every `require_roles` call and every inline check (about 160 places) was rejected because it is error-prone and would drift again. Expanding inside the token was rejected because it would lose the real role for audit.

## R5. Refusal shown together with tabs and an endless placeholder (FR-009–FR-011)

**Finding**: `features/policies/PoliciesScreen.tsx` renders `ScreenState state="error"` above the tab list, and the main panel shows the loading placeholder whenever `data === null`, which stays true after a failure. Other screens with a section split may have the same pattern.

**Decision**: A screen-level load has three exclusive states: loading, error (or refused), and loaded. When the error is `auth_forbidden_role`, render the existing `NoAccess` view alone. For any other error, render `ScreenState error` in place of the content. Tabs and sections render only when loaded. Audit every screen under `features/*` for the same `data === null → loading` after an error.

## R6. Layout consistency (FR-012–FR-017)

**Finding**: Spacing tokens exist (`--mmi-space-1…7` in `styles/tokens.css`), but stacked blocks inside `Card` have no consistent gap. Tab buttons in `.mmi-tablist` are `Button`s that grow with a wrapped label. The indicator card places "Reintentar" between the value and its notes. The `<details><summary>` for "Cómo se calcula" has no action styling.

**Decision** (tidy existing tokens and components; no new visual style):

- `Card` content becomes a vertical stack with `gap: var(--mmi-space-4)`. Remove ad-hoc margins that fight it.
- `.mmi-tablist`: equal-height tabs (`grid-auto-rows: 1fr` in column mode, `min-height` equal to two lines). Shorten the long label "Stock de seguridad y productos siempre en stock" to "Stock de seguridad" in `es-ES.json`, with the full text kept as the panel heading.
- `Button`: one height per size (`small`, default) set via tokens; retry buttons always use the same size.
- `IndicatorCard`: fixed slot order label → value/state → notes → actions (retry, drill-down) in a row at the bottom, so cards in a row align. The grid uses `align-items: stretch` and the cards use column flex with the actions pushed to the end.
- `summary` gets `cursor: pointer`, the focus ring token and a disclosure icon.
- Verify in light and dark themes at 1280 px and 768 px.

## R7. Header shows the user id (FR-018)

**Finding**: `app/AppShell.tsx:97` renders `session.user_id`. The session already stores `email` (from `preferred_username`/`email`), but `/api/me` and `dev-login` do not return it.

**Decision**: Add `name` (from the Entra `name` claim) to the session. Return `name`, `email` and `granted_roles` from `/api/me`. The header shows `name || email || t("shell.user.fallback")` ("Usuario"). This changes `GET /api/me` (contract-matrix entry, owner agent-00), so it is a minor, additive version bump through Agent 00.
