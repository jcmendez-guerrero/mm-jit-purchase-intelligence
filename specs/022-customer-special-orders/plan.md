# Implementation Plan: Customer Special Orders ("Pedidos")

**Branch**: `claude/serene-driscoll-cf5a1e` (feature `022-customer-special-orders`) | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/022-customer-special-orders/spec.md`

## Summary

Staff register special orders; their quantities flow into the weekly purchase proposal; a "Pedidos" section follows each line until it is handed over. Procurement-service owns the orders, because it already owns proposals, supplier orders and receipt matching ([research.md](research.md) R1). Special-order units are added on top of the calculated need and shown separately (R3, R4). Order lines move to ordered and received through the existing order confirmation and receipt matching (R5). A new `shop` role is added (R7).

Siweb customers are optional and come last. Lookup and creation run through a new internal HTTP entrypoint of `siweb-cost-writer`, the existing writer identity, with a separate closed allowlist (R2). Every contact path fails closed until Gate 0 confirms it. Customer data is limited to the Siweb reference and name. It is blocked when the order closes and deleted 5 years later (R8).

Delivery order: P1 stories 1 and 3 without customers, then story 4, then story 2 once Gate 0 passes.

## Technical Context

**Language/Version**: Python 3.12 (procurement-service, siweb-cost-writer, api-bff), TypeScript with React (apps/web), as in the existing code

**Primary Dependencies**: FastAPI, SQLAlchemy and Alembic, httpx, the existing `mmi_common` service-token, audit and outbox helpers, React with `i18n/es-ES.json`; no new runtime dependency

**Storage**: PostgreSQL, procurement-owned schema (migration 0015: special-order tables, one proposal-line column and the proposal editors list). Siweb remains the only customer list

**Testing**: pytest (unit, API contract, PostgreSQL integration, allowlist and security-abuse), Vitest, Playwright against the compose stack with synthetic orders and customers from `packages/testing`; the Siweb mock gains synthetic contact endpoints

**Target Platform**: Azure Container Apps (scale to zero) and local compose

**Project Type**: web application (gateway, domain services, SPA)

**Performance Goals**: register an order in under 1 minute of user time (SC-001); "Pedidos" list and search answer in under 1 s for a few thousand orders; customer search answers in under 5 s including a cold start

**Constraints**: shared EUR 120/month (one more scale-to-zero container app, no always-on resource); no cross-service SQL; no supplier or customer messages; customer data never in exports, logs, queues, forecasts or audit; contact paths refused until Gate 0

**Scale/Scope**: a handful of staff; tens of open orders a week; 4 user stories, 27 functional requirements

## Constitution Check

*Gate: passed before research; re-checked after design. Constitution v1.6.0 (drafted as v1.4.0 on this branch, reconciled with v1.5.0 from `main` on 2026-12-22).*

| Principle | Result |
|---|---|
| I Least-privilege integrations | Pass. Contact lookup and creation use the writer identity, a separate closed allowlist, fresh MFA and the hash-chained audit, and stay disabled until Gate 0 (R2, R12). The reader connector is unchanged. |
| II Privacy and synthetic data | Pass. Only the Siweb reference and name are stored. Phone and e-mail stay in memory for one request. Customer data is blocked at closing and deleted after 5 years (R8). Fixtures are synthetic only. |
| III Explainable, human-controlled | Pass. A special order changes only a draft, and only as an edit by the person who made it, so the self-approval rule applies; every editor, not only the last, is excluded from approval (R4). Special quantities are shown separately in the line explanation. |
| IV Contract-first | Pass with a dependency. New DTOs, error keys and the `shop` role value go through Agent 00 first ([contracts/agent-00-note.md](contracts/agent-00-note.md)). |
| V Testable, observable, cost-bounded | Pass. One scale-to-zero container app; the retention step runs inside the existing procurement worker pass. |

Post-design re-check: still pass; no violation to justify.

## Project Structure

### Documentation (this feature)

```text
specs/022-customer-special-orders/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── special-orders-api.md
│   ├── siweb-contacts-internal.md
│   └── agent-00-note.md
└── tasks.md             # created by /speckit-tasks
```

### Source Code (repository root)

```text
packages/contracts/dto/                                         # special_order.v1, customer_match.v1 (via Agent 00)
packages/contracts/errors/error_codes.json                      # new error keys (via Agent 00)
packages/testing/src/                                           # synthetic orders, customers and mock contact endpoints
services/procurement-service/src/special_orders/                # new: orders, states, draft sync, retention, customers client
services/procurement-service/src/proposals/{model,targets,inputs,generate,edit}.py   # special quantity in the proposal
services/procurement-service/src/orders/{confirm,reconcile}.py  # ordered and received states
services/procurement-service/src/api/special_orders.py          # new routes
services/procurement-service/src/worker.py                      # retention step in the existing pass
services/procurement-service/migrations/versions/0015_special_orders.py
services/siweb-cost-writer/src/contacts/                        # new: allowlist, client, lookup, create (fail closed)
services/siweb-cost-writer/src/main.py                          # internal contact routes on the existing app
services/api-bff/src/routes/special_orders.py                   # new gateway routes
services/api-bff/src/{auth/entra.py,db/roles.py,routes/rbac.py} # `shop` role
apps/web/src/features/orders/                                   # new "Pedidos" screens
apps/web/src/features/{proposals,admin}/                        # special quantity display, role list
apps/web/src/app/routes.ts                                      # nav item and role visibility
apps/web/src/i18n/es-ES.json                                    # Spanish strings
infra/bicep/main.bicep                                          # contactsApp: containerApp.bicep instance (scale to zero, internal ingress)
specs/001-mmi-purchase-intelligence/contracts/siweb-allowlist.md # confirmed contact paths after Gate 0
```

**Structure Decision**: reuse the existing services; the only new deployable is a second, HTTP entrypoint of the existing `siweb-cost-writer` image. Shared contract files change only through Agent 00.

## Complexity Tracking

No constitution violations.
