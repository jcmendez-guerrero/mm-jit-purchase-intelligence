# ADR-006: Siweb access control on our side

- Status: proposed (amended 2026-11-04; amended 2026-11-06 for MMI 002, constitution v1.2.0 accepted by the owner; amended 2026-12-22 for constitutions v1.5.0 and v1.6.0)

## Context and problem statement

Siweb issues one full-scope token per company, so read-only behaviour cannot be enforced by the ERP. It must be enforced by this system.

## Decision outcome

- Reader (`siweb-connector`): compiled-in closed list of GET paths, single approved host, no redirects, token from Key Vault only. Customer contacts may be read only on demand for a special order (MMI 022), never in bulk or on a schedule; contact paths stay refused until Gate 0 confirms them.
- **Supplier-cost write**, `PUT /inventory/products/{id}/suppliers/{contact_id}` (supplier cost), only in `siweb-cost-writer`, only when goods are received and matched to a confirmed order, or when the buyer enters a cost for a pair that has none in Siweb (MMI 002: the value is the median of the Recargo-inclusive lot acquisition costs with stock remaining; margin below 15 % blocks the release unless an admin sets a value with a reason; the admin who sets it cannot release it; a different buyer releases it with a fresh second factor; the writer's own checks and this allowlist are unchanged). It has its own identity and Key Vault access, a closed allowlist, buyer review with fresh MFA before sending, read-modify-write of the cost field only, read-after-write verification, hash-chained audit (who, when, previous, new, outcome) and visible bounded retries.
- **Supplier-conditions note block** (constitution v1.3.0): the writer may update only the app-owned block inside a supplier's note, with fresh MFA. It stays disabled until Gate 0 confirms the operation.
- **Other updates** (constitution v1.5.0, owner decision 2026-12-22): the writer may perform another create or update only once a feature spec and the write allowlist document it (method, path, purpose, changeable fields, pre-write checks), contract tests prove that everything else is refused, and it is verified on a non-production record. A buyer or admin reviews each one before sending and it is audited; a fresh second factor is not required. None is enabled yet.
- **Customer creation** (constitution v1.6.0, MMI 022), the first of these other updates and stricter than the rest: one customer contact per request, with a name and a phone or e-mail, after a duplicate check and review by the person registering the special order. It never updates, merges or deletes a contact and never creates a supplier. The audit holds the contact reference, not personal data. Disabled until Gate 0 confirms the operation and it is verified on a non-production record. It lives in the contacts module of `siweb-cost-writer` and needs a fresh second factor.
- **Reads** may be added to the GET list when a feature spec documents the path and purpose.
- **Forbidden:** deletions, and any write to invoices, tickets or accounting. Allowing one needs a constitution amendment.
- If Siweb has no product-supplier record, no call is made (`pending_link`).
- Everything else is refused before a request is built and counted as a security event.

### Consequences

- Good: ERP stays the source of truth for supplier cost; blast radius limited by code path, identity and egress rules.
- Bad: the writer holds a full-scope token (residual risk recorded in the internal threat model); PUT semantics had to be verified first (Gate 0, V4 / T135). Verified on 2026-11-04/05 on a test product (the ERP has no non-production environment): the PUT upserts, merges, ignores lead time, minimum order and unknown fields, and accepts fractional cents; see research.md V4.
- Bad: customer creation puts personal data in scope; it is limited to the Siweb reference and name stored with the order, blocked when the order closes or the customer asks for erasure (GDPR/LOPDGDD), and deleted 5 years after the order closes. Erasure in Siweb itself is done by a person in the ERP, because this system never deletes contacts.
- Bad: updates documented under v1.5.0, other than customer creation, rely on the allowlist, human review and audit, without a fresh second factor (accepted by the owner on 2026-12-22).
- Open: egress is restricted by the application (closed allowlist; today one host, one PUT, one supplier-list read). A network-level FQDN rule would need Azure Firewall, which does not fit the shared EUR 120/month budget. Revisit if the budget changes.
