# Feature Specification: Real ERP data for forecasts (Siweb360 documented interface)

**Feature Branch**: `022-siweb-api-data-extraction`

**Created**: 2026-12-20

**Status**: Draft

**Input**: User description: "Here is the specification of the Siweb360 API so that you can extract the data of suppliers, stock, products, etc. and the system can therefore have data with which to make the predictions" (translated from Spanish; supplied with the ERP's interface description, version 1.3.0, in two equivalent formats)

## Context: what exists and what the documentation reveals

The nightly collection from the ERP was built in feature 001 against a simulated ERP, before the full interface description was available. Comparing the two shows that the collection asks for the right kinds of data, but the simulation, and the code tested against it, differ from what the ERP documents:

| # | What the ERP documents | What the system expects today | Effect with real data |
| --- | --- | --- | --- |
| 1 | The lot list of a product gives lot code and expiry date, **no quantity and no warehouse**. Quantities per warehouse, lot and expiry come from the stock detail. | The lot list carries quantity and warehouse. | Every lot is discarded without notice: no stock per warehouse, no expiry risk. |
| 2 | Products with unlimited stock report **no stock figure** plus an "unlimited" mark. | A missing figure means zero. | False stockouts for those products. |
| 3 | Each product has a **type** (physical, service). | A "service" mark on the variant, which the ERP does not send. | Services are treated as stocked goods. |
| 4 | The sale and purchase **tax rates** come with the detail of each variant. | A tax rate on the product, which the ERP does not send. | No tax rate arrives; the buyer must type each one. |
| 5 | The unit of measure belongs to the product, and **no pack size** is documented. | Unit and pack size on the variant. | Both arrive empty. |
| 6 | The identifier of a movement's source document is **text**. | A whole number. | A movement with a non-numeric identifier is rejected, so a real sale may be missing from demand. |

The documentation describes shapes inferred from published examples, so it is strong evidence but not proof. The open live checks of feature 001 (Gate 0, task T129) still apply.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Stock, lots and catalogue arrive complete and correct (Priority: P1)

After the nightly collection, the buyer sees every active product with its real stock, split by warehouse, lot and expiry date. Services and unlimited-stock products are recognised as such.

**Why this priority**: Stock and expiry feed every proposal. Today this data would be lost without any warning.

**Independent Test**: Run the collection against a simulated ERP that answers exactly as documented, and compare the stored catalogue and stock with the simulated source.

**Acceptance Scenarios**:

1. **Given** a variant with stock in two warehouses and three lots, **When** the collection finishes, **Then** each lot appears with its warehouse, quantity and expiry date, and the sum equals the variant's total.
2. **Given** a variant with unlimited stock, **When** it is collected, **Then** it is shown as unlimited, and is never counted as a stockout nor proposed for purchase because of low stock.
3. **Given** a product of type service, **When** it is collected, **Then** it is excluded from stock, forecasts and proposals.
4. **Given** a variant whose stock detail has no lot code or expiry date, **When** it is collected, **Then** its quantity is kept with lot and expiry shown as unknown.
5. **Given** a variant whose stock detail arrives without a quantity, **When** it is processed, **Then** the last known stock is kept and an item appears in the review list.

---

### User Story 2 - Movement history feeds demand and forecasts (Priority: P1)

The system loads the ERP's available stock-movement history once and then adds each day's movements. Demand comes from sales minus customer returns, so forecasts rest on real history.

**Why this priority**: Without sales history there are no predictions, which is the purpose of the request.

**Independent Test**: Load a simulated history over several nights, including an interruption, then check that demand per product and day matches the source and that eligible products receive a forecast.

**Acceptance Scenarios**:

1. **Given** an empty system, **When** the history load needs several nights, **Then** it resumes where it stopped, without gaps or duplicates, and ends with the same number of movements the ERP reports.
2. **Given** a sale whose source document has a non-numeric identifier, **When** it is collected, **Then** it is stored and counts as demand.
3. **Given** any of the 15 documented movement reasons, **When** a movement is collected, **Then** it is classified by the existing rules, and losses never count as demand.
4. **Given** a movement with an undocumented reason, **When** it is collected, **Then** it goes to the review list and stays out of demand.
5. **Given** the history is loaded, **When** forecasts are next calculated, **Then** products with enough clean history receive one, and the rest state why they do not.

---

### User Story 3 - Suppliers and purchase costs arrive linked to products (Priority: P2)

The buyer sees which suppliers serve each product, with the supplier's own reference, cost, currency, lead time, minimum quantity and preferred mark. Tax rates arrive from the ERP instead of being typed in.

**Why this priority**: Costs and suppliers turn a forecast into a purchase proposal, but forecasts work without them.

**Independent Test**: Collect suppliers from the simulated ERP and compare each product's supplier list with the source.

**Acceptance Scenarios**:

1. **Given** a product with several suppliers, **When** the collection finishes, **Then** all are listed with their details, and the preferred one is marked.
2. **Given** a supplier link without a cost, **When** it is collected, **Then** the cost is shown as missing, never as zero.
3. **Given** a value the buyer has set (tax rate, pack size, lead time or minimum), **When** the ERP sends nothing for it, **Then** the buyer's value is kept.
4. **Given** a buyer-set tax rate that differs from the ERP's, **When** the collection finishes, **Then** the buyer's value stays in use and the difference is shown for review.
5. **Given** any supplier record, **When** it is collected, **Then** the supplier's tax identifier is discarded before anything is stored.

---

### User Story 4 - Safe first connection to the real ERP (Priority: P2)

Before the first real collection, the owner runs a short, read-only check. It reports whether the ERP answers as documented, without showing or keeping business data.

**Why this priority**: The documentation is inferred from examples. A mismatch found after a full load costs several nights.

**Independent Test**: Run the check against a simulated ERP with one field removed and one changed; the report names both and shows no values.

**Acceptance Scenarios**:

1. **Given** valid access, **When** the owner runs the check, **Then** the report states for each kind of data whether it matches, differs or could not be checked.
2. **Given** a required field is missing or has another type, **When** the check ends, **Then** the report names the field and the first collection of that kind stays blocked.
3. **Given** any result, **When** the report is produced, **Then** it contains field names, types and counts only.

---

### User Story 5 - The owner can see what data the system has (Priority: P3)

The existing data status screen shows, for each kind of data, when it was last collected, how complete it is, and how far the first load has progressed.

**Why this priority**: The first load takes several nights; without progress, partial data looks like an error.

**Independent Test**: Interrupt a simulated load halfway and read the status screen.

**Acceptance Scenarios**:

1. **Given** a first load in progress, **When** the owner opens the status screen, **Then** each kind shows records received, the expected total and that the load is still running.
2. **Given** one kind failed last night, **When** the screen is opened, **Then** that kind shows the failure in plain Spanish and the age of the data in use.

### Edge Cases

- The ERP changes a field later: that kind of data stops, the previous data stays in use, and an alert is raised. Other kinds continue.
- The request allowance runs out mid-collection: progress is saved and continues on the next run; a partial list never marks products as discontinued.
- Access is rejected or expired: the collection stops and alerts, without repeated attempts.
- A product is deleted between reading the list and its detail: it is skipped, recorded and does not stop the rest.
- Stock totals and lot detail disagree because a sale happened between the two reads: the total is used for proposals, and the difference is flagged only if it is still there the next time that item's stock detail is read.
- Stock is negative in the ERP: the value is kept as reported and flagged.
- The ERP stops listing a supplier for a product: the link is marked as removed and goes to review. Its costs and history are kept, and a person decides what to do. A failed or missing answer never removes a link.
- Only a handful of records arrive and all are defective: they go to review and nothing is replaced. That is too little evidence to say that the ERP changed.
- Two lots share a code but have different expiry dates: they stay separate.
- Locally loaded test data is present: collection from the real ERP is refused, as today.

## Requirements *(mandatory)*

### Functional Requirements

#### Catalogue and stock

- **FR-001**: System MUST collect all active warehouses, products and variants that the ERP reports, including product type, category, brand, unit of measure, selling price, reorder point, and stock on hand, reserved, allocated and available. Category is the product family the system already shows.
- **FR-002**: System MUST obtain quantities per warehouse, lot and expiry date from the ERP's stock detail, not from its lot list.
- **FR-003**: System MUST represent unlimited stock explicitly and MUST NOT treat a missing stock figure as zero.
- **FR-004**: System MUST derive whether an item is a service from the ERP's product type, and exclude services from stock indicators, forecasts and proposals.
- **FR-005**: System MUST keep the last known stock of a variant, and raise a review item, when its new detail is missing or unusable. An explicitly empty detail with a zero total means no stock.

#### Movements and demand

- **FR-006**: System MUST load all movement history the ERP makes available, then collect new movements at least once per day.
- **FR-007**: System MUST accept source-document identifiers as text and keep them unchanged.
- **FR-008**: System MUST recognise the 15 documented movement reasons and send any other to the review list.
- **FR-009**: System MUST make collected movements available to the existing demand and forecast calculations without manual file handling. The rules of feature 001 for demand, losses and eligibility stay unchanged.

#### Suppliers and costs

- **FR-010**: System MUST collect, for every active product, each linked supplier's name, reference, cost, currency, lead time, minimum quantity and preferred mark. When a successful answer no longer lists a known supplier, System MUST mark that link as removed and raise a review item, without deleting its costs.
- **FR-011**: System MUST keep costs as exact decimals, including fractions of a cent, and show an absent cost as missing.
- **FR-012**: System MUST collect the sale and purchase tax rates of each variant. The ERP's rate is used only where the buyer has set none; differences MUST be shown for review, including when variants of one product have different rates.
- **FR-013**: System MUST NOT overwrite a buyer-maintained value with an absent ERP value, nor with a different ERP value where the buyer's value wins (FR-012).
- **FR-014**: The unit cost in stock movements MUST NOT be used as a supplier cost (feature 002 established that it can hold the retail price).

#### Safety, privacy and limits

- **FR-015**: System MUST only read during collection, and only from the closed list of approved ERP operations. This feature MUST NOT add any write or widen that list without a recorded decision.
- **FR-016**: System MUST discard supplier tax identifiers and free-text notes before storage, keeping only a "has note" mark.
- **FR-017**: System MUST NOT collect the contact directory, customers, invoices, tickets, employees, time tracking or accounting data.
- **FR-018**: System MUST stay within its agreed share of the ERP's documented limit (at most 500 of 1,000 requests per hour, for reads and any future writes together) and MUST NOT request the same detail twice in one cycle.
- **FR-019**: When the allowance is short, System MUST collect in this order: catalogue and stock totals, movements, stock detail, suppliers. Once started, stock detail and suppliers take turns, one complete pass each, so that both meet SC-006.

#### Verification and visibility

- **FR-020**: System MUST provide a read-only check, started by the owner, that compares the ERP's answers with the documented fields and reports names, types and counts, never values.
- **FR-021**: System MUST block the first real collection of a kind of data until the check has passed for it. If the ERP holds no example with which to check a kind, the owner MAY accept it explicitly and the acceptance is recorded; a kind that differs can never be accepted.
- **FR-022**: System MUST verify required fields on every collection. On a mismatch it MUST stop that kind, keep the previous data and raise an alert. A defect in isolated records is not a mismatch: those records go to review and the rest continue.
- **FR-023**: System MUST account for every record received as stored, already known or in review, and show those counts.
- **FR-024**: The simulated ERP used in development and automated tests MUST answer with the documented fields and formats, using synthetic values only. Tests MUST cover each of the six differences listed in Context.
- **FR-025**: The status screen MUST show, per kind of data, the last successful collection, completeness and first-load progress, in Spanish.

#### Delivery in the deployed environment

- **FR-026**: In the deployed environment, every processing step MUST be able to read the data the previous step produced, from collection to stock, demand, forecast and costs. A step that cannot reach its input because of a temporary failure MUST retry it for at least 6 days. After that, the input MUST be set aside with an alert and recovered by collecting again; it MUST NOT expire or be deleted without notice.

### Key Entities

- **Product**: catalogue item with name, type, category, brand and unit; groups one or more variants.
- **Variant**: the sellable item, identified by the ERP's variant identifier and shown by SKU; has price, tax rates, reorder point and stock totals or an unlimited mark.
- **Stock level**: quantity of a variant in one warehouse, lot and expiry date at collection time.
- **Stock movement**: dated entry or exit of a variant, with reason, quantity and source document.
- **Supplier link**: relation between a product and a supplier, with reference, cost, lead time, minimum and preferred mark.
- **Collection run**: one execution per kind of data, with counts, completeness and outcome.
- **Conformity report**: result of comparing the ERP's answers with the documentation, without business values.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a test with documented-format answers, 100% of stock units, lots and expiry dates in the source appear in the system.
- **SC-002**: 100% of records received are accounted for as stored, already known or in review; none disappear.
- **SC-003**: Stored movement counts equal the ERP's reported totals on 7 consecutive nights.
- **SC-004**: 0 unlimited-stock items and 0 services appear as stockouts or in purchase proposals.
- **SC-005**: After the history load, 100% of stocked products show either a forecast or the reason they have none.
- **SC-006**: In normal operation the last successful collection of catalogue, stock totals and movements is never more than 30 hours old, and movements include everything up to the end of the day before that collection; once the first load is complete, stock detail and supplier data are never more than 7 days old.
- **SC-007**: The system never exceeds 500 ERP requests in any hour.
- **SC-008**: The pre-connection check finishes in under 5 minutes and finds 100% of deliberately introduced field differences in tests.
- **SC-009**: The buyer types no tax rate for products whose rate the ERP supplies.

## Assumptions

- This feature corrects and completes the collection built in feature 001. It does not create a second one.
- "Suppliers" means suppliers linked to products. The contact directory stays excluded by feature 001 (FR-007) because it mixes suppliers with customers and personal contact details. Suppliers with no linked product therefore do not appear.
- "Etc." covers warehouses, variants, lots, movements, costs and tax rates. Purchase documents are excluded: their documented lines carry free text and no product identifier, so they cannot be matched reliably. Receipts already arrive as movements.
- Sales come from stock movements, not tickets (owner decision, 2026-11-04).
- Pack size stays buyer-maintained because the ERP does not document one.
- Movement times without a time zone are Spanish local time (verified 2026-11-04). Times that state their own zone are read as stated.
- The supplied interface description is not added to this public repository. Planning will record only the fields used, with synthetic examples.
- Real ERP data is used only in the private deployed environment. Development and automated tests use synthetic data.

## Dependencies

- Gate 0 live checks (feature 001, task T129) must be completed and recorded in the internal wiki before the first real collection. FR-020 provides the means for the field checks; history depth, rate-limit behaviour and the loss-reason date still need the owner's confirmation.
- The owner must place a valid ERP access token in the secret store. It is never shared in chat, code or documents.
- In the deployed environment the processing steps exchange data through files that only exist inside each step's own container, so collected data would never reach stock, costs or forecasts (found while planning, 2026-12-20). FR-026 covers the correction; SC-005 depends on it. Forecasts already start by themselves when new demand arrives, so the separate daily forecast switch can stay off.
- One short collection per night is scheduled today. Planning must check that the schedule and the request allowance are enough for SC-006, given the number of active variants.
