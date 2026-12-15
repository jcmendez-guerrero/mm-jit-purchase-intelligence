# Implementation Plan: Working screens for signed-in users and a consistent layout

**Branch**: `021-fix-access-errors-ui-polish` | **Date**: 2026-12-15 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/021-fix-access-errors-ui-polish/spec.md`

## Summary

Three defects make the deployed app unusable, plus layout debt:

1. **Every data panel fails in Azure.** The gateway can only obtain per-user service tokens from the local dev issuer. Fix: the gateway signs short-lived, audience-scoped user tokens with a Key Vault-held RSA key; services trust that issuer alongside the existing one ([research R1–R3](research.md)).
2. **Admin is refused on viewer/buyer screens.** Role checks compare exact names. Fix: one shared `effective_roles` (admin ⇒ approver, buyer, viewer) applied in the gateway session check and in the services' token validator. Tokens and audit keep the granted roles; separation-of-duty checks, which compare subjects, are unchanged ([R4](research.md)).
3. **Refusal shown with tabs and a never-ending placeholder; inconsistent spacing, tabs, buttons and cards; header shows the id.** Fix: exclusive screen states, a stack gap in `Card`, equal tabs, a fixed slot order in indicator cards, readable header from an extended `/api/me` ([R5–R7](research.md)).

## Technical Context

**Language/Version**: Python 3.12 (services), TypeScript 5 / React 18 (apps/web)

**Primary Dependencies**: FastAPI, PyJWT and `cryptography` (already used by `mmi_common.auth`), httpx; Vite, Vitest, Playwright with axe

**Storage**: none changed (session cookie gains `name`; two new Key Vault secrets)

**Testing**: pytest per service and `packages/contracts`; Vitest; Playwright e2e; `python -m gates run` (contracts touched)

**Target Platform**: Azure Container Apps (scale to zero); local docker compose for development

**Project Type**: web application (gateway + domain services + SPA)

**Performance Goals**: token signing adds no network call (local RS256 sign, cached 5 minutes per user, audience and roles)

**Constraints**: EUR 120/month shared budget (no new resource); es-ES only; synthetic data; no secrets in the repository; local dev unchanged

**Scale/Scope**: about 15 screens; 4 services validate tokens; about 160 inline role checks left unchanged thanks to expansion in the validator

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design.*

| Principle | Check | Result |
|-----------|-------|--------|
| I. Least-privilege integrations; secrets in Key Vault read only by the identity that needs them | Private key readable only by `idBff`; public key by service identities; no Siweb path touched; cost-writer still requires fresh MFA from the token's real `auth_time` | Pass |
| I. Override setter ≠ releaser | Check compares subjects (`costs/writes.py:126`); unaffected by role expansion; test added | Pass |
| II. Privacy and synthetic data | Token carries no e-mail or name; header shows the user's own e-mail only to themselves; tests use synthetic accounts | Pass |
| III. Humans decide; no self-approval | Admin gains approver capability by the user's decision (spec clarification 2026-12-15); `separation_of_duties` compares `subject` with creator and last editor; test asserts admin is refused on own proposal | Pass |
| IV. Contract-first; audience-scoped service identities | New `user-token` contract and `GET /api/me` v2 registered through Agent 00 before code; one audience per token | Pass (requires Agent 00 registration and `gates run`) |
| V. Tests, observability, budget | Tests per FR-020; readiness fails on missing signer; logs carry cause without key material; no new paid resource | Pass |
| es-ES only, no hard-coded strings | New texts in `es-ES.json` | Pass |
| ADR-023 (gateway does no money arithmetic) | No money logic touched | Pass |

No violations, so Complexity Tracking is empty.

**Post-design re-check**: the design adds one shared function, one optional second trusted issuer, two secrets and an additive contract change. All gates still pass.

## Project Structure

### Documentation (this feature)

```text
specs/021-fix-access-errors-ui-polish/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── user-token.md
│   ├── me-response.md
│   └── ui-states.md
├── checklists/requirements.md
└── tasks.md            # /speckit-tasks
```

### Source code touched

```text
packages/contracts/python/mmi_common/
├── auth.py             # effective_roles(); Principal.granted_roles; TokenSigner (from DevIssuer.issue)
└── service.py          # validator_from_env: second trusted issuer (MMI_USER_ISSUER + public key[s]); readiness check
services/api-bff/src/
├── clients/base.py     # get_downstream_token: sign locally with MMI_BFF_SIGNING_KEY when not dev
├── routes/rbac.py      # require_session sets session.effective_roles (expanded); session.roles stays granted
├── routes/api.py       # /me and dev-login return name, email, granted_roles
├── auth/session.py     # SessionData.name (default "")
├── auth/entra.py       # read the `name` claim
└── main.py             # readiness: signer loaded when MMI_ENV != dev
services/{inventory,forecast,procurement}-service, siweb-cost-writer
└── (config only; tests for admin inclusion and separation of duties)
infra/bicep/main.bicep  # two secrets, per-secret access, env vars for gateway and services
scripts/setup-bff-signing-key.sh   # generates the key pair into Key Vault; prints nothing secret
apps/web/src/
├── app/AppShell.tsx    # header: name || email || "Usuario" + Spanish role labels
├── features/policies/PoliciesScreen.tsx (and any screen with the same pattern)   # exclusive states, NoAccess on 403
├── features/dashboard/IndicatorCard.tsx   # slot order, actions row
├── ui/Card.tsx, ui/Button.tsx, ui/ScreenState.tsx
├── styles/components.css   # stack gap, tablist, button sizes, summary affordance
└── i18n/es-ES.json     # new and changed texts
docs/architecture/integration/contract-matrix.json   # user-token v1, GET /api/me v2 (Agent 00)
docs/adr/025-gateway-signed-user-tokens.md
```

**Structure Decision**: Existing monorepo layout. Shared auth logic goes in `mmi_common` so the gateway and every service apply the same inclusion rule and token format.

## Delivery order

1. Contracts first: Agent 00 registers `user-token` v1 and `GET /api/me` v2, and ADR-025 is written.
2. `mmi_common`: `effective_roles`, `granted_roles`, signer, second issuer, with tests.
3. Gateway: signing in `get_downstream_token`, session expansion, `/me`, readiness, with tests.
4. Infra: setup script and Bicep wiring; deploy to the test environment; quickstart step 6.
5. Web: screen states, then layout, then header, with Vitest and e2e tests.

Steps 2–3 (backend) and 5 (web, except the header) are independent and can run in parallel.

## Complexity Tracking

None.
