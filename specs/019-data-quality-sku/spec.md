# Feature Specification: SKU on Data-Quality Review Items

**Feature Branch**: `claude/festive-volhard-89fd7c`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "implement jira MMI-13" (Jira MMI-13, "SKU in data-quality items (GET /data-quality/import-errors) so the web app never shows the Siweb variant id", epic MMI-1; owner request 1 in `specs/012-ux-navigation-localization/evidence/owner-requests.md`).

## Context

Project rule 5: people see and enter the SKU; Siweb ids stay inside the platform. Feature 012 asked the owner of the data-quality review list to add the SKU to every item, so the quality screen can stop showing "Variante #id".

State found on 2026-12-10 (before this feature):

- The inventory review list already returns `sku` next to `variant_id` for each item (added with MMI-11), and the gateway already strips `variant_id` before the browser sees the answer.
- The quality screen already shows the SKU (or "sin SKU") in both places, and the variant-id display baseline no longer lists it.
- What is still missing from the ticket's "Done when": the list has **no published, versioned contract** (rule 9, contract-first), and the existing test only checks that the `sku` key is present, not that a known product returns its own SKU or that a product without a SKU returns empty.

So this feature closes the ticket by making the existing behaviour a frozen contract and proving it with tests. It adds no new screen behaviour.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The review list identifies each product by its SKU, by contract (Priority: P1)

A buyer opens the data-quality review list (movements quarantined at import) and recognises each product by the SKU they use every day. The list's shape is published as a versioned contract, so any service or screen change that drops or renames the SKU fails before it reaches the buyer.

**Why this priority**: It is the whole ticket. The behaviour exists, but without a contract and a value-level test it can regress silently, bringing back the internal id on screen.

**Independent Test**: Seed a synthetic catalogue with one product that has a SKU and one that has none, quarantine one movement for each, and read the review list: the first item shows its exact SKU, the second shows an empty SKU, and both answers match the published contract.

**Acceptance Scenarios**:

1. **Given** a quarantined movement for a product whose SKU is in the synced catalogue, **When** the review list is read, **Then** that item carries exactly that product's SKU.
2. **Given** a quarantined movement for a product that has no SKU in the synced catalogue, **When** the review list is read, **Then** that item's SKU is empty (null), the item is still listed, and the screen shows "sin SKU".
3. **Given** any review-list answer, **When** it is checked against the published contract, **Then** it is valid, and an item without the SKU field is invalid.
4. **Given** the answer reaches the browser, **When** it is inspected, **Then** it contains the SKU and never the Siweb variant id.

---

### User Story 2 - Integration owners can see and gate the contract (Priority: P2)

The integration owner (Agent 00) finds the review-list contract registered next to the existing endpoint entry, so the release gates check it like every other shared interface.

**Why this priority**: Required by the repository workflow (contract matrix and gates), but it delivers no buyer-visible change by itself.

**Independent Test**: Run the release gates; they pass and report the review-list contract as known and versioned.

**Acceptance Scenarios**:

1. **Given** the new contract, **When** the release gates run, **Then** they pass and the endpoint's matrix entry points at it.

---

### Edge Cases

- A product whose SKU is blank or whitespace in the catalogue is treated as "no SKU" (null), not as an empty string shown to the buyer.
- A quarantined movement whose product is not in the synced catalogue at all still appears, with a null SKU; it is never dropped (rule 6).
- An empty review list is valid against the contract (count 0, no items).
- Several items for the same product all show the same SKU.
- A locally loaded product (surrogate id from the reserved 9,000,000 range) shows its SKU like any other; the surrogate id is never shown.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Every item in the data-quality review list MUST carry the product's SKU from the synced catalogue, or null when the product has no SKU there.
- **FR-002**: The review list's shape (count, and per item: id, SKU, reason, quantity, original creation time, codes) MUST be published as a versioned contract before or with any code change, and SKU MUST be a required field that may be null.
- **FR-003**: The answer the browser receives MUST NOT contain the Siweb variant id; services behind the gateway may keep it.
- **FR-004**: Tests MUST prove, with synthetic data only, that a known product returns its exact SKU, that a product without a SKU returns null, and that answers match the contract.
- **FR-005**: The contract MUST be registered for the existing review-list endpoint in the shared contract matrix through the integration owner, and the release gates MUST pass.
- **FR-006**: The quality screen MUST keep showing the SKU, or "sin SKU" when it is null, in both places it names the product (list row and confirmation dialog); the variant-id display baseline MUST stay free of this screen.
- **FR-007**: No item may be dropped or hidden because its SKU is missing.
- **FR-008**: The quality screen MUST read the movement reason and the quality codes under the field names the contract defines, so both show real values in the running system (found during planning: the screen and the service used different names; see research R4).

### Key Entities

- **Review item**: A movement quarantined at import, waiting for a buyer decision. Identified to people by the product SKU; carries the reason, quantity, original timestamp string and quality codes. Never shows free-text notes.
- **Review list**: The open review items plus their count.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of items in the review list show either the product's SKU or "sin SKU"; 0 show the Siweb variant id.
- **SC-002**: A change that removes or renames the SKU in the review list fails the automated checks before merge, every time.
- **SC-003**: The release gates pass with the review-list contract registered.
- **SC-004**: Jira MMI-13's "Done when" is met in full: the contract and its tests include the SKU, and a row for a known product returns its SKU.

## Assumptions

- The inventory service owns the review list (it serves the quarantined movements); the gateway route only passes it through. The connector's `import_errors` table named in the ticket is not what this screen reads, so it is out of scope.
- The existing runtime behaviour (SKU in the inventory answer, variant id removed at the gateway, screen showing the SKU) stays as is; this feature formalises and tests it rather than rebuilding it.
- The contract is a new version 1 for the list; nothing else consumes it today besides the web app.
- The decision route (resolve an item) is unchanged.
- Agent 00 registers or approves the matrix entry change, as the ticket says.
