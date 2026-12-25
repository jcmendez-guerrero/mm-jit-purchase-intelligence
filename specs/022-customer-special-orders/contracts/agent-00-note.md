# Note for Agent 00: shared-contract changes from MMI 022 (draft)

> Draft. Not sent: Agent 00 coordinates shared contracts, and posting this is the maintainer's call. Record the answer in `research.md` R13 before any code that depends on it.

All changes are additive.

| Where | Change |
|---|---|
| `packages/contracts/dto/special_order.v1.schema.json` | new: order with lines, states and allocations; customer as `{customer_ref, customer_name, customer_state}`, both null when blocked or deleted |
| `packages/contracts/dto/customer_match.v1.schema.json` | new: `{customer_ref, name, phone_masked, email_masked}` for duplicate checks |
| `packages/contracts/dto/proposal_line.v1.schema.json` | new optional field `special_order_qty` (integer, default 0) |
| `packages/contracts/dto/user_token.v1.schema.json` | role enum gains `shop` |
| `packages/contracts/errors/error_codes.json` and `es-ES.json` | keys listed in `special-orders-api.md` |
| `contract-matrix.json` | owner procurement-service for both new DTOs; consumers api-bff and web |

## What to confirm

1. Adding `shop` to the `user_token.v1` enum is acceptable as additive, or a `v2` is needed for consumers that validate the enum strictly.
2. No event carries special-order or customer data; the existing `procurement.order.confirmed` is unchanged.
3. The masked phone and e-mail in `customer_match.v1` (last digits and domain only) are enough for staff to spot a duplicate.
