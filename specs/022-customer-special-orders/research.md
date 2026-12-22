# Research: Customer Special Orders

Phase 0 decisions. Each names what was chosen, why, and what else was considered. Code references are to `main` as of 2026-12-22.

## R1 Which service owns special orders

- **Decision**: procurement-service, in its own schema.
- **Rationale**: it already owns proposals (`proposals`, `proposal_lines`), supplier orders (`inbound_orders`, `confirm_order`) and receipt matching (`reconcile_receipts`). Every state change of an order line is driven by those flows, so keeping them together avoids cross-service SQL (constitution IV).
- **Alternatives**: a new orders service (one more deployable and schema, events for every state change, against the budget); inventory-service (owns stock, not purchasing).

## R2 Where Siweb customer lookup and creation run

- **Decision**: a second, HTTP entrypoint of the existing `siweb-cost-writer` image (`src/main.py` already builds a FastAPI app), deployed as an internal-ingress Container App that scales to zero and uses the writer identity. A new module `src/contacts/` holds its own closed allowlist, separate from the cost allowlist in `writer/allowlist.py`. Only procurement-service calls it, with a service token. The cost-write job is unchanged.
- **Rationale**: lookup and duplicate checks need an answer while the employee waits, and the writer today runs only as a cron job (`costWriter.bicep`, every 5 minutes). The constitution requires an identity separate from the reader for the write; reusing the writer identity adds no new Key Vault access or token. A separate allowlist module keeps the cost write's code path exactly as it is.
- **Alternatives**: a new service with its own identity (more infrastructure and secrets for the same token); the reader connector (a batch job, and its identity must stay GET-only for inventory); a queued creation with the 5-minute job (the employee could not see duplicates or the result).
- **Fail closed**: while the contact paths are `TBD` in `siweb-allowlist.md`, the module refuses every request before building it, and procurement reports `customers_unavailable`. A setting `MMI_CUSTOMERS_ENABLED` (default off) hides the customer controls until Gate 0 passes.

## R3 How special quantities reach the proposal

- **Decision**: `VariantInput` gains `special_qty` (open special-order units not yet ordered from a supplier). `compute_target` adds it to the calculated need after the existing rules, and the proposal line stores it in a new column `special_order_qty`. Variants with stocking mode `on_request`, or without a forecast, are included when `special_qty > 0`, with need equal to `special_qty`. Pack, minimum-order, supplier and budget rules apply to the total as today. The value is part of the inputs hash.
- **Rationale**: one place computes the need, so explanations, determinism and the inputs hash keep working. The `on_request` mode (`policies/stocking.py`) already describes products bought only when asked for; today they are skipped.
- **Alternatives**: a fixed-quantity override (`Overrides.fixed_qty`), which would replace the calculated need instead of adding to it; a second list (rejected in the spec).
- **Budget**: special-order units are marked so that `defer_for_cap` never drops them silently; if a cap binds, the shortfall is shown and the buyer decides (FR-010, FR-011).

## R4 Updating the current draft

- **Decision**: registering, editing or cancelling an order updates the current editable draft in the same transaction. If the draft has a line for the variant, its `qty` and `special_order_qty` change by the delta. If not, a line is added using single-variant offer resolution (`resolve_cost` and `resolve_effective`, preferred supplier first, then lowest cost), with pack rounding, and the supplier group totals are recomputed (`_group_totals`). The proposal `version` increases and `last_edited_by` becomes the person who made the change (FR-009). Because that overwrites the previous editor, a new column `proposals.edited_by` (JSON list) keeps everyone who edited the proposal, and `submit` and `decide` in `approvals/workflow.py` exclude the creator and every listed editor. Without it, a buyer who edited a line could approve after a later special-order edit replaced them as last editor. If no draft is editable, nothing changes now and the next generation includes the order.
- **Rationale**: matches FR-006 and FR-008 and reuses the existing edit rules (optimistic version, superseded and status checks in `edit.py`).
- **Alternatives**: regenerating the draft (would discard buyer edits); waiting for the next generation only (fails FR-006).
- **Buyer reduction**: when the buyer sets a line below its special quantity, the response lists the uncovered orders (FR-011). On approval, the uncovered units return to pending, oldest last.

## R5 Ordered and received states

- **Decision**: `special_order_allocations` links order-line units to a proposal line and, after `confirm_order`, to the `inbound_orders` row. Confirmation moves covered units to ordered. `reconcile_receipts` passes received units to the special-order module, which covers the oldest orders first and moves them to received. An authorised user can mark a line received when matching fails (FR-022).
- **Rationale**: no new receipt source; both flows already run in procurement-service.

## R6 Received units are not available stock

- **Decision**: when building inputs, units received for special orders and not yet handed over or cancelled are subtracted from `on_hand` for that variant (not below 0).
- **Rationale**: FR-012; the stock snapshot counts them as stock.

## R7 The shop role

- **Decision**: a new role value `shop` (Spanish label "Tienda"). It can manage special orders and their customers and nothing else. Special-order routes accept `shop`, `buyer` and `admin`. The role is added to every role list: Entra app roles, `auth/entra.py`, `db/roles.py`, `routes/rbac.py`, `user_token.v1` (through Agent 00), the procurement role mirror and the web role list. Navigation items with no role list become visible to `viewer`, `buyer`, `approver` and `admin` only, so a `shop`-only user sees just "Pedidos".
- **Rationale**: FR-002. Existing gateway read routes already list their roles explicitly, so a `shop`-only user gets 403 there without further change; tests prove it.

## R8 Customer data retention

- **Decision**: the order stores `customer_ref` and `customer_name` with a `customer_state` (`none`, `active`, `blocked`, `deleted`, `needs_review`). Closing an order (all lines handed over or cancelled) blocks it in the same transaction. An administrator's erasure action blocks it in all orders with that `customer_ref`. The existing procurement worker pass deletes both fields from orders closed more than 5 years ago (dates in UTC) and records the count in the audit. Blocked data is excluded from lists, search and filters; an administrator can open it with a reason, which is audited.
- **Rationale**: constitution II (v1.4.0) and FR-018, FR-019. The worker already runs other housekeeping (`fx.rates.purge`); `infra/tests/test_retention_job.py` is the pattern for the test.

## R9 Audit and idempotency

- **Decision**: procurement `audit_events` records every create, edit, state change, cancellation, block, unblock view and deletion, with `customer_ref` but never the name, phone or e-mail. Order creation takes an `Idempotency-Key` header (pattern of `terms_idempotency`); edits carry the order `version` and a stale version gets 409.
- **Rationale**: FR-016, FR-023 and the double-click edge case.
- **Deleted or merged customers**: there is no scheduled contact read, so a missing contact is noticed only when an on-demand search or detail read for that `customer_ref` finds nothing; the order is then marked `needs_review`.

## R10 Second factor for customer creation

- **Decision**: reuse the step-up check of approvals (`auth_time` within 5 minutes), verified at the gateway and again in procurement-service before calling the writer.
- **Rationale**: same rule as the other writes (constitution I); spec Story 2 scenario 7 keeps the typed data when the factor is stale.

## R11 Uncatalogued products

- **Decision**: a line holds either a `variant_id` or a `description`: a short product name (1 to 120 characters, plain text), not a note. Lines with a description stay `pending_link` and out of the proposal until a buyer or admin links a SKU; linking clears the description. It is shown only in "Pedidos" and never logged, exported, sent in events or used in purchasing decisions.
- **Rationale**: FR-004. Constitution III forbids storing or displaying free-text notes. The name only identifies a product until it is linked, is never used in a decision and is cleared once a SKU exists; if the owner reads the principle as covering it too, the constitution needs a clarification before T025.

## R12 Gate 0 items for customers (open)

These are assumptions until verified with the real ERP on a test record. Until then customers stay disabled.

| Id | Question |
|---|---|
| C1 | The contact search operation and whether it filters by phone and e-mail |
| C2 | The contact detail operation and its fields |
| C3 | The contact creation operation, its minimum fields and its response |
| C4 | How a customer is told apart from a supplier, and which fixed field marks a new contact as a customer |

Results go to `specs/001-mmi-purchase-intelligence/contracts/siweb-allowlist.md` before the allowlist code changes.

## R13 Shared contracts

- **Decision**: additive DTOs `special_order.v1` and `customer_match.v1`, the field `special_order_qty` in `proposal_line.v1`, new error keys, and the role value `shop` in `user_token.v1`.
- **Outcome (2026-12-22)**: the owner decided that Agent 00 no longer takes part and that the constitution amendment ships in this same change. The contracts were changed directly in this branch, the baseline was refreshed with `update_baseline.py`, and the contracts and isolation gates pass. [contracts/agent-00-note.md](contracts/agent-00-note.md) is kept as the record of what changed.
