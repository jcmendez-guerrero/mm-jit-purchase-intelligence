---
description: "Task list for feature 022, customer special orders"
---

# Tasks: Customer Special Orders ("Pedidos")

**Input**: Design documents from `specs/022-customer-special-orders/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. `AGENTS.md` requires tests before implementation within a story. All fixtures are synthetic (`packages/testing`); nothing calls a real Siweb host.

**Organization**: Tasks are grouped by user story. Stories 1 and 3 need no customer; Story 2 (customers) stays behind Gate 0 and the feature setting, so it is delivered last although it is P1.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1 register, US2 customer, US3 "Pedidos" section, US4 buyer control

---

## Phase 1: Setup (shared)

**Purpose**: contracts and approvals that every story depends on.

- [ ] T001 Merge the constitution v1.4.0 amendment and the aligned documents (`.specify/memory/constitution.md`, `AGENTS.md`, `docs/adr/006-siweb-access-control.md`, `docs/architecture/implementation-plan.md`, `specs/001-mmi-purchase-intelligence/contracts/siweb-allowlist.md`) to `main` before any customer code (maintainer)
- [ ] T002 Send `specs/022-customer-special-orders/contracts/agent-00-note.md` to Agent 00 and record the answer in `specs/022-customer-special-orders/research.md` R13 (maintainer)
- [ ] T003 [P] Add `packages/contracts/dto/special_order.v1.schema.json` and `packages/contracts/dto/customer_match.v1.schema.json` per `contracts/special-orders-api.md`, regenerate the Python and TypeScript models with the existing codegen (`packages/contracts/codegen.toml`), and add both to `docs/architecture/integration/contract-matrix.json` with owner procurement-service
- [ ] T004 [P] Add optional `special_order_qty` (integer, default 0) to `packages/contracts/dto/proposal_line.v1.schema.json` and `shop` to the role enum in `packages/contracts/dto/user_token.v1.schema.json`, as Agent 00 confirmed (T002)
- [ ] T005 [P] Add the error keys `special_order_conflict`, `special_order_line_locked`, `special_order_already_ordered`, `special_order_invalid_line`, `customers_unavailable`, `customer_probable_duplicate`, `customer_blocked` to `packages/contracts/errors/error_codes.json`, `specs/002-mmi-operational-console/contracts/error-keys.md` and `apps/web/src/i18n/es-ES.json` (Spanish text)
- [ ] T006 Run `python -m gates run` from `scripts/` and fix any contract gate failure

---

## Phase 2: Foundational (blocking)

**Purpose**: storage, role and fixtures used by all stories. No story work starts before this phase is complete.

### Tests first

- [ ] T007 [P] Migration test `services/procurement-service/tests/test_migration_0015.py`: tables `special_orders`, `special_order_lines`, `special_order_allocations` and column `proposal_lines.special_order_qty` exist with the types and constraints in `data-model.md`; upgrade and downgrade both work (pattern of `test_migration_0014.py`)
- [ ] T008 [P] Role tests in `services/api-bff/tests/test_shop_role.py`: `shop` is accepted by the role store and the Entra claim filter; a `shop`-only session gets 403 on proposals, costs, suppliers, scenarios, imports, policies and dashboard routes
- [ ] T009 [P] Web tests: extend `apps/web/tests/unit/nav-role-matrix.test.ts` and `apps/web/tests/unit/roles-model.test.ts` so a `shop`-only user sees only "Pedidos" and the admin role screen offers "Tienda"

### Implementation

- [ ] T010 Add the three tables and the column to `services/procurement-service/src/db/tables.py` and write `services/procurement-service/migrations/versions/0015_special_orders.py`
- [ ] T011 [P] Add `shop` to `services/api-bff/src/auth/entra.py` (`VALID_ROLES`), `services/api-bff/src/db/roles.py` (`ROLES`), `services/api-bff/src/routes/rbac.py` and the procurement role mirror in `services/procurement-service/src/users/directory.py`
- [ ] T012 [P] Add the "Tienda" role to `apps/web/src/features/admin/rolesModel.ts`; in `apps/web/src/app/routes.ts` make items with an empty role list visible only to `viewer`, `buyer`, `approver` and `admin`, and add the "Pedidos" item (`/pedidos`, roles `shop`, `buyer`, `admin`) with Spanish labels in `apps/web/src/i18n/es-ES.json`
- [ ] T013 [P] Add the `shop` app role to the Entra app registration template and its documentation in `infra/bicep/main.bicepparam.example` or the existing role setup note (no real ids)
- [ ] T014 [P] Add synthetic special-order builders (orders, lines in every state, uncatalogued lines) to `services/procurement-service/tests/builders.py` and a `shop` test user to `packages/testing/src/dev_issuer`
- [ ] T015 Create the module skeleton `services/procurement-service/src/special_orders/__init__.py` with the line states and transitions of `data-model.md` as constants, and register an empty router from `services/procurement-service/src/api/special_orders.py` in `services/procurement-service/src/main.py`

**Checkpoint**: migration applied, role available end to end, router mounted.

---

## Phase 3: User Story 1 - Register a special order so it reaches the purchase list (Priority: P1) 🎯 MVP

**Goal**: staff register an order for one or more products; its quantity is added to the current draft or the next proposal, shown apart from the calculated need.

**Independent Test**: with synthetic stock and forecasts, register an order for a product with no calculated need and one for an `on_request` product; generate a proposal; both appear with their special quantity, and the draft records the registering user as last editor.

### Tests for User Story 1

- [ ] T016 [P] [US1] Target tests in `services/procurement-service/tests/test_special_qty_targets.py`: `special_qty` adds to the calculated need after floors and policy caps; `on_request` and forecast-less variants are included only with `special_qty > 0`; the inputs hash changes with `special_qty`
- [ ] T017 [P] [US1] Draft tests in `services/procurement-service/tests/test_special_order_draft.py`: registering raises an existing line, adds a missing line with pack rounding and group totals recomputed, bumps the proposal version, sets `last_edited_by`; a submitted, approved or exported proposal is not changed (FR-008); the registering user cannot then approve (FR-009)
- [ ] T018 [P] [US1] API tests in `services/procurement-service/tests/test_special_orders_api.py`: create with `Idempotency-Key` returns the same order twice; quantity below 1, both or neither of SKU and description, and descriptions over 120 characters are refused with `special_order_invalid_line`; an uncatalogued line is `pending_link` and stays out of the proposal; the create response includes available stock and its date (FR-005)
- [ ] T019 [P] [US1] Received-stock test in `services/procurement-service/tests/test_special_reserved_stock.py`: units received for open orders are subtracted from `on_hand` when inputs are built (FR-012)
- [ ] T020 [P] [US1] Gateway tests in `services/api-bff/tests/test_special_order_routes.py`: `POST`/`GET /api/special-orders` for `shop`, `buyer`, `admin`; 403 for `viewer` and `approver`; the idempotency key is forwarded; no `variant_id` reaches the browser
- [ ] T021 [P] [US1] Web unit tests in `apps/web/tests/unit/SpecialOrderForm.test.tsx`: SKU or name search, quantity validation, uncatalogued description with the health-data warning, available stock with its date, Spanish text only

### Implementation for User Story 1

- [ ] T022 [US1] Add `special_qty` to `VariantInput` in `services/procurement-service/src/proposals/model.py` and apply it in `compute_target` in `services/procurement-service/src/proposals/targets.py` (research R3)
- [ ] T023 [US1] In `services/procurement-service/src/proposals/inputs.py`, load open special quantities per variant (not yet ordered), include `on_request` and forecast-less variants that have them, subtract reserved received units from `on_hand`, and keep special units from being dropped by `defer_for_cap`
- [ ] T024 [US1] Store `special_order_qty` and the `special_orders` list (order ids and quantities, no customer data) in the line explanation in `services/procurement-service/src/proposals/generate.py`, and write `special_order_allocations` rows when the proposal is stored
- [ ] T025 [US1] Implement order creation, edit before ordering, uncatalogued lines and idempotency in `services/procurement-service/src/special_orders/orders.py`, with audit entries through `services/procurement-service/src/audit/chain.py`
- [ ] T026 [US1] Implement the draft update of research R4 (raise or add line, single-variant offer resolution with `resolve_cost` and `resolve_effective`, group totals, version and `last_edited_by`) in `services/procurement-service/src/special_orders/draft_sync.py`, reusing the checks of `services/procurement-service/src/proposals/edit.py`
- [ ] T027 [US1] Expose `POST /special-orders`, `GET /special-orders/{id}` and `PATCH /special-orders/{id}` in `services/procurement-service/src/api/special_orders.py`, with the response shape of `special_order.v1` and available stock with its date
- [ ] T028 [US1] Add gateway routes in `services/api-bff/src/routes/special_orders.py` (roles `shop`, `buyer`, `admin`; SKU in, SKU out) and include the router in `services/api-bff/src/main.py`
- [ ] T029 [US1] Build the registration form in `apps/web/src/features/orders/SpecialOrderForm.tsx` and its model in `apps/web/src/features/orders/ordersModel.ts`, with strings in `apps/web/src/i18n/es-ES.json`
- [ ] T030 [US1] Show the special quantity apart from the calculated one in `apps/web/src/features/proposals/ProposalLineExplanation.tsx` and `apps/web/src/features/proposals/proposalModel.ts`

**Checkpoint**: an order registered by a `shop` user is in the draft proposal with its own quantity; the MVP works without customers.

---

## Phase 4: User Story 3 - A "Pedidos" section to follow every order (Priority: P1)

**Goal**: staff list, search and filter orders, see each line's state, and complete the path to handed over or cancelled.

**Independent Test**: with synthetic orders in every state, filter by state, open one order, confirm its supplier order, simulate a partial receipt and hand it over.

### Tests for User Story 3

- [ ] T031 [P] [US3] State tests in `services/procurement-service/tests/test_special_order_states.py`: every transition of `data-model.md`; ordered lines cannot change quantity (`special_order_line_locked`); cancelling an ordered line needs `confirm: true`; cancelling a draft-included line removes its quantity from the draft; the order closes when every line is handed over or cancelled
- [ ] T032 [P] [US3] Flow tests in `services/procurement-service/tests/test_special_order_receipts.py`: `confirm_order` moves allocated units to ordered and sets `inbound_order_id`; `reconcile_receipts` covers the oldest orders first on a partial receipt; manual receipt works when matching fails; an ordered unit is never added to a later proposal
- [ ] T033 [P] [US3] List tests in `services/procurement-service/tests/test_special_orders_list.py`: filters by state and product, search by SKU and name, overdue and waiting-for-collection flags with days waiting (FR-024), concurrent edit gets 409 `special_order_conflict`, inactive product flagged not deleted
- [ ] T034 [P] [US3] Web tests in `apps/web/tests/unit/OrdersScreen.test.tsx`: list, filters, empty and error states, highlighted overdue rows, hand-over and cancel confirmations, keyboard access as in the other screens

### Implementation for User Story 3

- [ ] T035 [US3] Implement state transitions, hand-over, cancellation and closing in `services/procurement-service/src/special_orders/states.py`, with audit entries
- [ ] T036 [US3] Call the special-order module from `services/procurement-service/src/orders/confirm.py` (mark ordered) and `services/procurement-service/src/orders/reconcile.py` (cover oldest first), keeping their existing behaviour for other lines
- [ ] T037 [US3] Add list, search, line link (`buyer`, `admin`), manual receipt, hand-over and cancel routes to `services/procurement-service/src/api/special_orders.py` and `services/api-bff/src/routes/special_orders.py`
- [ ] T038 [US3] Build the "Pedidos" screen and order detail in `apps/web/src/features/orders/OrdersScreen.tsx` and `apps/web/src/features/orders/OrderDetail.tsx`, routed at `/pedidos`, Spanish dates and numbers

**Checkpoint**: an order can be followed from registration to hand-over without customers.

---

## Phase 5: User Story 2 - Link the order to a customer, or create one in Siweb (Priority: P1, behind Gate 0)

**Goal**: staff find an existing Siweb customer or create one, with a duplicate check and a recent second factor; customer data is limited, blocked at closing and deleted after 5 years.

**Independent Test**: with the Siweb mock serving synthetic contacts and the setting enabled, link an existing customer, create a new one after a duplicate warning, and repeat a creation after a timeout without a duplicate. With the setting off, every contact route answers `customers_unavailable`.

### Gate 0 (owner, real ERP, test record only)

- [ ] T039 [US2] Confirm contact search, detail and creation operations and how customers differ from suppliers (research R12, C1 to C4) on a test contact, and record the paths in `specs/001-mmi-purchase-intelligence/contracts/siweb-allowlist.md` (owner; no real data in the repository)

### Tests for User Story 2

- [ ] T040 [P] [US2] Writer allowlist tests in `services/siweb-cost-writer/tests/test_contacts_allowlist.py`: every contact request is refused while paths are `TBD` or the setting is off; only the confirmed paths and the single host are allowed; the cost allowlist in `test_allowlist.py` is unchanged
- [ ] T041 [P] [US2] Writer flow tests in `services/siweb-cost-writer/tests/test_contacts_flow.py`: creation refused without fresh MFA or a recent lookup; one contact per request; a timeout leads to a search before any retry and returns the existing contact; suppliers never returned; request and response bodies never logged; the audit holds only `customer_ref`
- [ ] T042 [P] [US2] Procurement tests in `services/procurement-service/tests/test_special_order_customers.py`: only reference and name stored; probable duplicate returned before creation; stale MFA refused and typed data kept; Siweb unavailable still lets the order be saved without a customer; deleted or merged contact marks `needs_review`
- [ ] T043 [P] [US2] Retention tests in `services/procurement-service/tests/test_special_order_retention.py` with a frozen clock: closing blocks the customer; blocked data is excluded from list, search and filters; erasure blocks all orders of a `customer_ref`; the admin view needs a reason and is audited; data is deleted 5 years after closing and not before
- [ ] T044 [P] [US2] Gateway tests in `services/api-bff/tests/test_customer_routes.py`: customer routes for `shop`, `buyer`, `admin`; creation needs fresh MFA (`mfa_step_up_required`); erasure and blocked view for `admin` only; no phone or e-mail in any response except the single-customer detail
- [ ] T045 [P] [US2] Web tests in `apps/web/tests/unit/CustomerPicker.test.tsx`: search, duplicate warning, step-up prompt keeps typed data, "Sin cliente" and "Datos bloqueados" labels, customer controls hidden while the setting is off

### Implementation for User Story 2

- [ ] T046 [P] [US2] Add synthetic contacts (customers and suppliers) and the confirmed contact endpoints to `packages/testing/src/siweb_mock/app.py` and `packages/testing/src/siweb_mock/state.py`
- [ ] T047 [US2] Implement `services/siweb-cost-writer/src/contacts/allowlist.py`, `client.py` and `flow.py` (fail closed, duplicate re-check, no body logging, audit) and the internal routes of `contracts/siweb-contacts-internal.md` in `services/siweb-cost-writer/src/main.py`
- [ ] T048 [US2] Implement the customers client and linking in `services/procurement-service/src/special_orders/customers.py` (service token, `MMI_CUSTOMERS_ENABLED`, MFA re-check, discard every field but reference and name)
- [ ] T049 [US2] Implement blocking at closing, erasure, the audited admin view and deletion after 5 years in `services/procurement-service/src/special_orders/retention.py`, and call the deletion step from the existing pass in `services/procurement-service/src/worker.py`
- [ ] T050 [US2] Add the customer, erasure and blocked-view routes to `services/procurement-service/src/api/special_orders.py` and `services/api-bff/src/routes/special_orders.py`, with fresh-MFA checks as in `services/api-bff/tests/test_sensitive_fresh_mfa.py`
- [ ] T051 [US2] Build `apps/web/src/features/orders/CustomerPicker.tsx` (search, create, duplicate warning, step-up) and the admin erasure action in `apps/web/src/features/admin/`
- [ ] T052 [US2] Add the contacts Container App (internal ingress, scale to zero, writer identity, `MMI_CUSTOMERS_ENABLED` off by default) in `infra/bicep/modules/costWriter.bicep` or a new module wired from `infra/bicep/main.bicep`, and update `infra/bicep/guardrails.json` and `infra/compose.yaml`
- [ ] T053 [US2] Verify creation on a non-production test contact with the real ERP before enabling the setting anywhere, and record the result in `specs/022-customer-special-orders/research.md` (owner)

**Checkpoint**: customers work against the mock; the real ERP stays disabled until T053.

---

## Phase 6: User Story 4 - The buyer sees and controls special orders in the proposal (Priority: P2)

**Goal**: the buyer sees which orders are behind a line and is warned when a reduction leaves orders uncovered.

**Independent Test**: reduce a line below its special quantity, see the warning naming the orders, approve, and check that those orders return to pending.

### Tests for User Story 4

- [ ] T054 [P] [US4] Tests in `services/procurement-service/tests/test_special_order_uncovered.py`: a buyer edit below the special quantity returns `uncovered_special_orders`; approval returns uncovered units to pending, newest first; orders without supplier, cost or with an inactive product are listed in `GET /special-orders/attention` with a reason (FR-010)
- [ ] T055 [P] [US4] Web tests in `apps/web/tests/unit/ProposalSpecialOrders.test.tsx`: the line explanation lists the orders and quantities; the reduction warning names them; the attention list shows reasons

### Implementation for User Story 4

- [ ] T056 [US4] Return uncovered orders from `edit_line` in `services/procurement-service/src/proposals/edit.py` and release them at approval in `services/procurement-service/src/approvals/workflow.py` through `services/procurement-service/src/special_orders/states.py`
- [ ] T057 [US4] Add the attention route to `services/procurement-service/src/api/special_orders.py` and `services/api-bff/src/routes/special_orders.py`
- [ ] T058 [US4] Show the orders behind a line, the reduction warning and the attention list in `apps/web/src/features/proposals/ProposalLineExplanation.tsx` and `apps/web/src/features/proposals/ProposalsScreen.tsx`

**Checkpoint**: all four stories work independently.

---

## Phase 7: Polish and cross-cutting

- [ ] T059 [P] Privacy scan test in `infra/tests/test_security_abuse.py`: a full synthetic journey leaves no customer name, phone, e-mail or order description in logs, exports, queue messages or audit (SC-006); extend `services/procurement-service/tests/test_no_outbound_requests.py` so special-order paths send nothing to suppliers or customers (FR-025)
- [ ] T060 [P] Extend `infra/tests/test_erp_boundary.py` so contact paths are allowed only in `services/siweb-cost-writer/src/contacts/` and the cost-write path stays single
- [ ] T061 [P] Playwright journey in `apps/web/tests/e2e/special-orders.spec.ts` following `quickstart.md` step 6, plus accessibility checks in `apps/web/tests/e2e/a11y-screens.spec.ts`
- [ ] T062 [P] Update `docs/architecture/integration/feature-status.json` and the README or user help that lists screens and roles
- [ ] T063 Run every step of `specs/022-customer-special-orders/quickstart.md` and `python -m gates run`; mark completed tasks `[X]` here

---

## Dependencies and execution order

### Phases

- Setup (T001 to T006): T001 and T002 are maintainer actions; T003 to T005 wait for T002; T006 after them.
- Foundational (T007 to T015): after Setup; blocks every story.
- US1 (T016 to T030): after Foundational. MVP.
- US3 (T031 to T038): after Foundational; T036 uses the allocations written by T024, so finish US1's T024 first.
- US2 (T039 to T053): after Foundational and T001. Tests and mock work (T040 to T048) can start before Gate 0 against the mock; the allowlist paths in T047 wait for T039; enabling against the real ERP waits for T053.
- US4 (T054 to T058): after US1 (needs `special_order_qty` and allocations).
- Polish (T059 to T063): after the stories being delivered.

### Within each story

Tests first and failing, then module, then procurement routes, then gateway, then web.

### Parallel opportunities

- Setup: T003, T004, T005 in parallel.
- Foundational: T007, T008, T009 in parallel; then T011, T012, T013, T014 in parallel.
- US1: T016 to T021 in parallel; T022 to T024 (proposal files) in sequence; T025 and T026 after T022; T029 and T030 in parallel with the back end once the contract is fixed.
- US3: T031 to T034 in parallel.
- US2: T040 to T046 in parallel.
- US4: T054 and T055 in parallel.
- Polish: T059 to T062 in parallel.

### Parallel example: User Story 1

```text
T016 test_special_qty_targets.py
T017 test_special_order_draft.py
T018 test_special_orders_api.py
T019 test_special_reserved_stock.py
T020 test_special_order_routes.py (api-bff)
T021 SpecialOrderForm.test.tsx (web)
```

## Implementation strategy

1. **MVP**: Setup, Foundational and US1. A `shop` user registers orders without a customer and they reach the proposal. Validate, then ship.
2. **Follow-up**: US3, so staff can track and hand over orders.
3. **Buyer control**: US4.
4. **Customers**: US2 against the mock as soon as T001 is merged; turn it on for the real ERP only after Gate 0 (T039) and the test-record check (T053).

Each increment keeps the existing proposal, approval and cost-write tests green.
