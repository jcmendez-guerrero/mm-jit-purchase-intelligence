---
description: "Task list for feature 021: working screens for signed-in users and a consistent layout"
---

# Tasks: Working screens for signed-in users and a consistent layout

**Input**: Design documents from `specs/021-fix-access-errors-ui-polish/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Required. FR-020 asks for automated checks, and AGENTS.md says tests come before implementation within a story. Every test task must fail before its implementation task is done.

**Rules for every task**: synthetic data and test accounts only; no secrets or real identifiers in the repository; user-facing text only through `apps/web/src/i18n/es-ES.json`; no `Decimal`, `float(` or `round(` text in gateway route files (ADR-023).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1–US5 from spec.md

---

## Phase 1: Setup (contracts and decision record)

**Purpose**: register the interface changes before any code (Constitution IV, Agent 00 procedure in `docs/architecture/integration/README.md`).

- [X] T001 Write ADR-025 "Gateway-signed user tokens" in `docs/adr/025-gateway-signed-user-tokens.md` from research R1–R3 (decision, rejected alternatives: Entra on-behalf-of, X-User-ID header, dev issuer in Azure; key in Key Vault; rotation with a previous public key), and add it to `docs/adr/README.md`; also state that, with role inclusion, an admin counts as a buyer for Constitution I's "a different buyer MUST release it", so a different admin may release an override and the setter never may
- [X] T002 Register the contract `user-token` v1 (kind `token`, owner agent-00, consumers inventory-, forecast- and procurement-service; the cost writer job never receives user tokens) and bump `GET /api/me` to version 2 in `docs/architecture/integration/contract-matrix.json`, then regenerate `docs/architecture/integration/contract-matrix.md` as described in that folder's README
- [X] T003 Add `name`, `email` and `granted_roles` to the `/api/me` response schema in `specs/001-mmi-purchase-intelligence/contracts/bff-api.openapi.yaml`, exactly as in `specs/021-fix-access-errors-ui-polish/contracts/me-response.md`
- [X] T004 Change the Spanish text of `errors.authentication_unavailable` to "El servicio no está disponible temporalmente. Inténtalo de nuevo en unos minutos." in `packages/contracts/errors/error_codes.json` and in `apps/web/src/i18n/es-ES.json` (FR-003)
- [X] T005 Run `python -m gates run` from `scripts/` and fix any gate failure caused by T002–T004

**Checkpoint**: contracts frozen; code work can start.

---

## Phase 2: Foundational (shared auth library)

**Purpose**: the role-inclusion rule and the token signer that US1 and US2 both use. Everything here is in `packages/contracts/python/mmi_common/`.

**⚠️ CRITICAL**: US1 and US2 cannot start until this phase is complete.

### Tests (write first, must fail)

- [X] T006 [P] Test `effective_roles` in `packages/contracts/tests/test_effective_roles.py`: admin → {admin, approver, buyer, viewer}; buyer → {buyer}; approver → {approver}; viewer → {viewer}; [buyer, approver] → union; other names (a service identity's role such as `cost-writer`) are kept unchanged; empty → empty
- [X] T007 [P] Test `TokenValidator` role expansion in `packages/contracts/tests/test_effective_roles.py`: a token with roles ["admin"] gives `Principal.roles` = expanded set and `Principal.granted_roles` = frozenset({"admin"}); `validate(required_roles=["buyer"])` succeeds for an admin token
- [X] T008 [P] Test the signer and second issuer in `packages/contracts/tests/test_user_token.py` per `contracts/user-token.md`: a token signed by `TokenSigner` validates with the matching public key; header has `kid`; `exp - iat == 300`; wrong audience, expired, tampered signature and unknown `kid` raise `AuthError` (401); a token whose `kid` matches `MMI_USER_ISSUER_PUBLIC_KEY_PREV` validates; with both `MMI_USER_ISSUER` and the existing dev issuer configured, tokens from either issuer validate; no e-mail or name claim is present
- [X] T009 [P] Test service readiness in `packages/contracts/tests/test_service.py`: with `MMI_ENV=prod`, `MMI_USER_ISSUER` set and `MMI_USER_ISSUER_PUBLIC_KEY` missing or unparsable, `/readyz` returns not ready; the log names the setting and contains no key material

### Implementation

- [X] T010 Add `ROLE_INCLUSION` and `effective_roles(granted: Iterable[str]) -> frozenset[str]` to `packages/contracts/python/mmi_common/auth.py` (table in `data-model.md`; known roles viewer, buyer, approver, admin only)
- [X] T011 Add `granted_roles: frozenset[str]` to `Principal` in `packages/contracts/python/mmi_common/auth.py`; in `TokenValidator.validate` set `granted_roles` from the token's `roles` claim and `roles = effective_roles(granted_roles)`, then check `required_roles` against the expanded set
- [X] T012 Add `TokenSigner(issuer, private_pem)` to `packages/contracts/python/mmi_common/auth.py`, with `kid` = base64url SHA-256 thumbprint of the public key's DER encoding and `issue(subject, audience, roles, auth_time)` producing exactly the claims in `contracts/user-token.md` (`auth_time` 0 when unknown, never "now"); make `DevIssuer.issue` reuse it so there is one claim builder
- [X] T013 Extend `validator_from_env` in `packages/contracts/python/mmi_common/service.py`: when `MMI_USER_ISSUER` and `MMI_USER_ISSUER_PUBLIC_KEY` (and optional `MMI_USER_ISSUER_PUBLIC_KEY_PREV`) are set, return a validator that reads the unverified `iss` and `kid` and routes to the user-issuer key(s) or to the existing dev or JWKS validator; keep the dev-issuer guard (`MMI_ENV=dev`) unchanged
- [X] T014 Add a readiness check in `create_service_app` (`packages/contracts/python/mmi_common/service.py`) that fails when `MMI_ENV` is not `dev`, `MMI_USER_ISSUER` is set and no usable public key is configured; log the missing setting name only
- [X] T015 Run `python -m pytest -q` in `packages/contracts` and the test suites of inventory-, forecast-, procurement-service and siweb-cost-writer to confirm that existing tests still pass with expanded `Principal.roles`; fix any test that asserted exact role sets by switching it to `granted_roles`

**Checkpoint**: shared library ready; US1 and US2 can proceed in parallel.

---

## Phase 3: User Story 1 - Data panels load in the deployed app (Priority: P1) 🎯 MVP

**Goal**: the gateway sends services a valid per-user token in every environment, so no panel shows "No se pudo verificar la identidad".

**Independent Test**: quickstart steps 2, 3 and 6.3. Locally, with `MMI_ENV=prod` and a test signing key, the gateway forwards a call that a service configured with the matching public key accepts; a deployed buyer test account opens every side-menu screen without an identity error.

### Tests for User Story 1 (write first, must fail)

- [X] T016 [P] [US1] Test in `services/api-bff/tests/test_downstream_identity.py`: with `MMI_ENV=prod`, `MMI_BFF_SIGNING_KEY` set (a key generated in the test) and no `MMI_DEV_ISSUER_URL`, `get_downstream_token` returns a token whose `sub` is the signed-in user, whose `roles` are the **granted** roles, whose `auth_time` is the session's MFA time and whose `aud` is the client's audience; with `MMI_DEV_ISSUER_URL` and `MMI_ENV=dev` the dev issuer is still used; a token taken from the cache has `exp - now >= 60` s
- [X] T017 [P] [US1] Test in `services/api-bff/tests/test_downstream_errors.py`: with neither a signing key nor a dev issuer, a forwarded route returns 503 `authentication_unavailable`, and the log entry has the cause and no key material
- [X] T018 [P] [US1] Test in `services/api-bff/tests/test_health.py`: with `MMI_ENV=prod` and no or an unparsable `MMI_BFF_SIGNING_KEY`, `/readyz` is not ready; with a valid key it is ready
- [X] T019 [P] [US1] Test in `services/procurement-service/tests/test_user_token_acceptance.py`: a token from `TokenSigner` (synthetic key; env `MMI_USER_ISSUER`, `MMI_USER_ISSUER_PUBLIC_KEY`) is accepted by `GET /proposals` and the acting user is the token's `sub`

### Implementation for User Story 1

- [X] T020 [US1] In `services/api-bff/src/clients/base.py:get_downstream_token`, when `MMI_DEV_ISSUER_URL` is not set, sign locally with `mmi_common.auth.TokenSigner` using `MMI_BFF_SIGNING_KEY` (PEM) and `MMI_USER_ISSUER`; load the key once per process; keep the 5-minute cache key (audience, subject, roles, auth_time); raise `RuntimeError("identity signer unavailable")` when the key is missing or invalid, so `main.py` keeps mapping it to 503; cache each token for 240 s, less than its 300 s lifetime, so a cached token always has at least 60 s left when sent
- [X] T021 [US1] Register a readiness check in `services/api-bff/src/main.py` that loads the signing key when `MMI_ENV` is not `dev` and fails `/readyz` when it cannot; log the missing setting name only
- [X] T021a [US1] In `services/api-bff/src/clients/base.py`, set the downstream timeout from `MMI_DOWNSTREAM_TIMEOUT_S` (default 30 s, enough for a scale-from-zero start) and retry once on `httpx.ConnectTimeout` for GET requests only; test in `services/api-bff/tests/test_downstream_errors.py` that a POST is never retried
- [X] T022 [P] [US1] Create `scripts/setup-bff-signing-key.sh`: given a Key Vault name and secret prefix as arguments, generate an RSA-2048 key pair with Python `cryptography` in memory and write the secrets `<prefix>-bff-signing-key` (private PEM) and `<prefix>-bff-signing-pub` (public PEM) with `az keyvault secret set --file` from a temporary file deleted on exit; with `--rotate`, first copy the current public key to `<prefix>-bff-signing-pub-prev`; print only the secret names and the `kid`; use `AZURE_CONFIG_DIR` from the environment if set
- [X] T023 [US1] Wire Bicep in `infra/bicep/main.bicep`: parameters `bffSigningKeySecretName` and `bffSigningPubSecretName` (defaults `mmi-bff-signing-key`, `mmi-bff-signing-pub`) and optional `bffSigningPubPrevSecretName`; per-secret read access (the list near line 127) for `idBff` on the private key and for the inventory, forecast, procurement and cost-writer identities on the public key(s); gateway env `MMI_BFF_SIGNING_KEY` (secret ref) and `MMI_USER_ISSUER=mmi-api-bff`; service env `MMI_USER_ISSUER`, `MMI_USER_ISSUER_PUBLIC_KEY` (secret ref) and, when given, `MMI_USER_ISSUER_PUBLIC_KEY_PREV`; also `infra/bicep/modules/costWriter.bicep`; document the new parameters in `infra/bicep/main.bicepparam.example` without real values
- [X] T024 [P] [US1] Add a Bicep guard test in `infra/tests/test_bff_signing_key_wiring.py`: only `idBff` can read the private-key secret; every token-validating service gets `MMI_USER_ISSUER` and the public-key secret ref; no PEM literal appears in `infra/`
- [X] T025 [US1] Update `infra/compose.yaml` and `infra/compose.live-stack.yaml` only if needed so local development keeps using the dev issuer (result: no change needed; every service in Compose has `MMI_ENV: dev` and `MMI_DEV_ISSUER_URL`, which take precedence)
- [X] T026 [US1] Add a "Deploying feature 021" section to `specs/021-fix-access-errors-ui-polish/quickstart.md`: run `scripts/setup-bff-signing-key.sh` once per environment before deploying, and rotate with `--rotate`

**Checkpoint**: with secrets created and deployed, every data panel loads for a buyer (SC-001, SC-005).

---

## Phase 4: User Story 2 - Admin can do everything a viewer, buyer and approver can (Priority: P1)

**Goal**: admin includes approver, buyer and viewer everywhere, without weakening separation of duties.

**Independent Test**: quickstart step 1 and step 6.4. An admin-only test account opens every screen and saves once on each editable one; approving its own proposal is refused.

### Tests for User Story 2 (write first, must fail)

- [X] T027 [P] [US2] Test in `services/api-bff/tests/test_auth_rbac.py`: a session with granted ["admin"] passes `require_roles("viewer")`, `require_roles("buyer")` and `require_roles("approver")`; a deactivated admin gets 403; an admin whose registry roles were changed to ["viewer"] fails `require_roles("buyer")`; the refusal log records the granted roles, not the expanded set
- [X] T028 [P] [US2] Test in `services/api-bff/tests/test_policies_rbac.py`: an admin-only session gets 200 on `GET /api/policy-console` and can `PUT` a policy with the right `If-Match`
- [X] T029 [P] [US2] Test in `services/procurement-service/tests/test_approval.py`: an admin-only principal can approve a submitted proposal created and last edited by another user (fresh MFA), and gets `separation_of_duties` on a proposal it created or last edited
- [X] T030 [P] [US2] Test in `services/procurement-service/tests/test_margin_override.py` (where the override tests live): an admin who set an override cannot release it; a different admin can, and so can a buyer; the audit row for the release names the actual subject; the release audit row names the releasing subject and contains no role the admin does not hold
- [X] T031 [P] [US2] Test in `services/api-bff/tests/test_me_contract.py`: `GET /api/me` and `POST /api/auth/dev-login` return `name`, `email`, `roles` (effective) and `granted_roles` per `contracts/me-response.md`; an old session cookie without `name` still parses (`name == ""`)

### Implementation for User Story 2

- [X] T032 [US2] In `services/api-bff/src/routes/rbac.py:require_session`, keep `session.roles` as the granted roles after the registry check and set the effective roles with `mmi_common.auth.effective_roles` on a new `session.effective_roles` attribute used by `require_roles`; pass the **granted** roles to downstream calls (`session.roles`)
- [X] T033 [US2] Add `name: str = ""` to `SessionData` in `services/api-bff/src/auth/session.py` (old cookies parse) and read the Entra `name` claim (at most 120 characters) in `services/api-bff/src/auth/entra.py`, passing it to `create_session` in `services/api-bff/src/routes/api.py`
- [X] T034 [US2] Return `name`, `email`, `roles` (effective) and `granted_roles` from `/api/me` and `/api/auth/dev-login` in `services/api-bff/src/routes/api.py`
- [X] T035 [US2] Update `UserSession` in `apps/web/src/api/client.ts` with `name`, `email` and `granted_roles`, and make role-gated navigation (`apps/web/src/app/Navigation.tsx`, `apps/web/src/app/routes.ts`) use the effective `roles`; update `apps/web/tests/unit/nav-role-matrix.test.ts` so an admin-only user sees every menu entry
- [X] T036 [US2] Search `apps/web/src/features` for client-side role gates such as `roles.includes("buyer")` and `canSubmit`/`canRelease` helpers; confirm they read the effective `roles` from `/api/me` so admin passes, and that `canRelease` in `apps/web/src/features/costs` still blocks the override's own setter

**Checkpoint**: an admin-only account can use every screen (SC-002); separation of duties is intact.

---

## Phase 5: User Story 3 - Refusals and errors shown once, cleanly (Priority: P2)

**Goal**: exclusive screen states per `contracts/ui-states.md`; no tabs or placeholder behind a refusal or an error.

**Independent Test**: quickstart step 4. A viewer-only user opening a buyer-only screen sees only `NoAccess`; a failed load shows one error and no placeholder.

### Tests for User Story 3 (write first, must fail)

- [X] T037 [P] [US3] Test in `apps/web/tests/unit/PoliciesScreen.test.tsx`: when the console load rejects with an `ApiError` of code `auth_forbidden_role`, only the no-access message and "Ir al panel de control" render (no `tablist`, no skeleton); for any other error only one error state with "Reintentar" renders; after a successful retry the tabs render
- [X] T038 [P] [US3] Add a shared test in `apps/web/tests/unit/screen-states.test.tsx` that renders each screen in the list in T040 with a mocked failing load and asserts that no skeleton stays after the failure and that a 403 renders the no-access view only

### Implementation for User Story 3

- [X] T039 [US3] Add a small hook `useScreenLoad<T>(load)` in `apps/web/src/ui/useScreenLoad.ts` returning `{state: "loading" | "refused" | "error" | "loaded", data, error, retry}`, where `refused` means `ApiError` code `auth_forbidden_role`; add `renderScreenState(state, …)` helpers in `apps/web/src/ui/ScreenState.tsx` that return `NoAccess` for refused and `ScreenState error` for error
- [X] T040 [US3] Apply `useScreenLoad` to the screen-level loads in `apps/web/src/features/policies/PoliciesScreen.tsx` (tabs and sections render only when loaded), `apps/web/src/features/costs/CostsScreen.tsx`, `apps/web/src/features/proposals/ProposalsScreen.tsx`, `apps/web/src/features/suppliers/SuppliersScreen.tsx`, `apps/web/src/features/scenarios/ScenariosScreen.tsx`, `apps/web/src/features/quality/QualityScreen.tsx`, `apps/web/src/features/imports/ImportScreen.tsx`, `apps/web/src/features/admin/AdminStatusScreen.tsx` and `apps/web/src/features/dashboard/DashboardScreen.tsx`; panels inside a loaded screen keep their own section errors
- [X] T041 [US3] In `apps/web/src/features/costs/CostsScreen.tsx`, stop rendering the "Costes registrados" list and its empty state when the screen load failed (today both the error and "No hay costes de proveedor registrados" show)

**Checkpoint**: SC-003 holds.

---

## Phase 6: User Story 4 - Consistent, tidy layout (Priority: P2)

**Goal**: one spacing scale, equal tabs, equal buttons, aligned indicator cards, an actionable "Cómo se calcula" (FR-012–FR-017).

**Independent Test**: quickstart step 4 e2e plus a visual review in both themes at 1280 px and 768 px.

### Tests for User Story 4 (write first, must fail)

- [X] T042 [P] [US4] Add Playwright checks in `apps/web/tests/e2e/layouts.spec.ts`: in Configuración, all tabs in `[role=tablist]` have equal `offsetHeight` and width at 1280 px and 768 px; in a card, consecutive child blocks have a vertical gap ≥ 16 px; on the dashboard with mocked indicator errors (`apps/web/tests/e2e/dashboard-mock.ts`), the "Reintentar" buttons in one row share `top` and `height`; run in light and dark themes
- [X] T043 [P] [US4] Add to `apps/web/tests/e2e/a11y.spec.ts` (or `a11y-screens.spec.ts`): the "Cómo se calcula" summary is reachable by Tab, shows a visible focus outline and toggles with Enter and Space; and the same for every `HelpHint` button (Tab, visible focus, opens with Enter or Space)

### Implementation for User Story 4

- [X] T044 [P] [US4] In `apps/web/src/styles/components.css`, make `.mmi-card` content a vertical stack: `display: flex; flex-direction: column; gap: var(--mmi-space-4)`, and remove child margins that fight it (`.mmi-card > * { margin-block: 0 }`); check nested cards and message boxes (`ScreenState`, `EmptyState`) keep padding `var(--mmi-space-5)`
- [X] T045 [US4] In `apps/web/src/styles/components.css`, make `.mmi-tablist` tabs equal: in column mode use `display: grid; grid-auto-rows: 1fr`; in wrap mode use equal `flex: 1 1 0` with a shared `min-height` for two lines; shorten `policies.section.safety` to "Stock de seguridad" in `apps/web/src/i18n/es-ES.json` and use the full text as the section heading inside `apps/web/src/features/policies/SafetyStockSection.tsx` (new key `policies.section.safety_heading`)
- [X] T046 [US4] In `apps/web/src/styles/components.css`, give `.mmi-button--small` a fixed `min-height` and padding from tokens (add `--mmi-target-small` to `apps/web/src/styles/tokens.css` if missing) so every small and default button has one height per size; check that `Link`s styled as buttons (`NoAccess`) match
- [X] T047 [US4] Reorder `apps/web/src/features/dashboard/IndicatorCard.tsx` into the slot order in `contracts/ui-states.md`: label, value or state, notes, parts, disclosure, then an actions row at the bottom holding "Reintentar" (error) or the drill-down button; add `.mmi-figure` column flex with the actions row pinned to the end (`margin-top: auto`) and give the header row a fixed height so a `HelpHint` does not shift the value
- [X] T048 [US4] Style `summary` inside `.mmi-figure` and other disclosures in `apps/web/src/styles/components.css`: pointer cursor, focus-visible ring token, disclosure chevron, link colour; and give `HelpHint` (`apps/web/src/ui/HelpHint.tsx`) the same pointer and focus-visible styles
- [X] T049 [US4] Do the visual review of every side-menu screen in light and dark themes at 1280 px and 768 px against `contracts/ui-states.md`; fix remaining spacing issues in the screen's own CSS classes; save screenshots (synthetic data only) to `specs/021-fix-access-errors-ui-polish/evidence/`

**Checkpoint**: SC-004 holds.

---

## Phase 7: User Story 5 - Readable header (Priority: P3)

**Goal**: the header shows a name or e-mail and Spanish role labels, never the id (FR-018).

**Independent Test**: quickstart step 5.

**Depends on**: T033–T035 (US2) for `name`, `email` and `granted_roles` in `/api/me`.

- [X] T050 [P] [US5] Test in `apps/web/tests/unit/AppShell.test.tsx`: with `name` set the header shows the name; with only `email` it shows the e-mail; with neither it shows "Usuario"; the `user_id` text never appears; roles show as Spanish labels from `granted_roles`
- [X] T051 [US5] In `apps/web/src/app/AppShell.tsx` (around line 97), render `session.name || session.email || t("shell.user.fallback")` and map `granted_roles` to `t("role.<role>")`; add `shell.user.fallback` ("Usuario") and `role.viewer`/`role.buyer`/`role.approver`/`role.admin` (if missing) to `apps/web/src/i18n/es-ES.json`

**Checkpoint**: SC-006 holds.

---

## Phase 8: Polish & cross-cutting

- [X] T052 [P] Update `apps/web/tests/unit/hardcoded-strings.baseline.json` and `apps/web/tests/unit/i18n-coverage.test.ts` expectations only if new keys require it; `npm run typecheck && npm run lint && npm test` pass in `apps/web`
- [X] T053 [P] Run the full pytest suites of `services/api-bff`, `services/procurement-service`, `services/inventory-service`, `services/forecast-service`, `services/siweb-cost-writer`, `packages/contracts` and `infra/tests`
- [X] T054 Run `python -m gates run` from `scripts/` again
- [ ] T055 Deploy to the test environment and run quickstart step 6 (including the worker managed-identity check in 6.5); record outcomes in `specs/021-fix-access-errors-ui-polish/evidence/deploy-check.md` without identifiers, and open a follow-up issue if worker tokens fail; measure the first-request time after scale-to-zero for each service and record it
- [X] T056 Update `docs/architecture/integration/feature-status.json` (and regenerate `feature-status.md`) with feature 021, and mark the tasks in this file `[X]` as they complete

---

## Dependencies & execution order

### Phases

- **Setup (T001–T005)** → **Foundational (T006–T015)** → **US1** and **US2** in parallel → **US3**, **US4** (independent of US1/US2 and of each other; can start right after Setup because they touch only `apps/web`) → **US5** (needs US2's `/api/me`) → **Polish**.

### Story dependencies

- **US1 (P1)**: needs Foundational (signer, second issuer).
- **US2 (P1)**: needs Foundational (`effective_roles`, `granted_roles`).
- **US3 (P2)**: no backend dependency; can start after Setup.
- **US4 (P2)**: no backend dependency; T045 and T047 change files that US3's T040 also touches (`PoliciesScreen.tsx`, `DashboardScreen.tsx`), so do T040 before T045/T047.
- **US5 (P3)**: needs T033–T035.

### Within each story

Tests first and failing → library or service changes → routes → UI → checkpoint.

## Parallel examples

```text
# Foundational tests together:
T006, T008, T009            (separate files; T007 shares a file with T006)

# US1 and US2 at the same time after Phase 2:
US1: T016, T017, T018, T019 → T020, T021, T021a → T022, T024 in parallel → T023
US2: T027, T028, T029, T030, T031 → T032 → T033 → T034 → T035, T036

# US3 and US4 in a separate session, from Setup onwards (web only):
US3: T037, T038 → T039 → T040 → T041
US4: T042, T043 in parallel → T044 → T045 → T046 → T048 → T047 → T049
```

## Implementation strategy

### MVP (the app works again)

1. Phase 1 and Phase 2.
2. US1 (T016–T026) and US2 (T027–T036).
3. Deploy (T055 steps 1–4). At this point the deployed app loads data and an admin can work: the user's two blocking problems are solved.

### Incremental

After step 3 above:

1. US3 (clean refusal and error states).
2. US4 (layout tidy-up), which can ship in its own PR.
3. US5 (header).
4. Polish.
