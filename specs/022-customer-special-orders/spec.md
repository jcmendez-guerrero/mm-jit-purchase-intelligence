# Feature Specification: Customer Special Orders

**Feature Branch**: `claude/serene-driscoll-cf5a1e`

**Created**: 2026-12-20

**Status**: Draft

**Input**: User description: "el sistema debe de implementar una forma de que el empleado pueda añadir productos que son a pedido para incluirlos en la lista de compra y también debe de poder vincularlo con un cliente del sistema en caso de que exista, si no existe el cliente debería de poder crearlo, con un objetivo final de que también exista una sección específica de pedidos"

## Context

Some products are bought only because somebody asked for them ("a pedido"). The weekly purchase proposal is calculated from past demand, so it cannot see these requests. This feature lets an employee register a special order, optionally for a customer, carries it into the purchase list (the weekly proposal, "Propuestas de compra"), and gives special orders their own section, "Pedidos", where staff can follow each one until it is handed over.

Out of scope: sending orders to suppliers; creating sales, tickets, invoices, deposits or payments; notifying customers; stock reservations in the ERP; grooming supplies, which an earlier decision leaves outside the system.

**Prerequisite**: the owner decided that customers are read from and created in Siweb. Constitution v1.6.0 (drafted as v1.4.0, reconciled with v1.5.0 on 2026-12-22) permits both within strict limits. The creation must be verified on a non-production record, before the customer functions are enabled. Story 1 does not depend on this.

## Clarifications

### Session 2026-12-20

- Q: Where are customers looked up and created? → A: In Siweb, which is the only customer list. This needs a constitution amendment (drafted as v1.4.0, in force as v1.6.0).
- Q: Does a shop employee need a recent second factor to create a customer? → A: Yes, the same as every other Siweb write.
- Q: Who is the "empleado" who manages special orders? → A: A new shop-employee role that manages special orders and customers but has no purchasing, cost or approval rights. Buyers and administrators can also manage special orders.
- Q: What happens when the product is not in the catalogue? → A: The order is accepted with a short product description and stays pending until someone links it to a SKU; then it enters the purchase list.

### Session 2026-12-21

- Q: How long is customer data kept with an order? → A: 5 years after the order closes, one fixed period matching the general limitation period for civil claims (Spanish Civil Code, art. 1964.2).
- Q: What happens to customer data between closing and deletion? → A: It is blocked (LOPDGDD, art. 32): hidden from daily use and kept only for legal claims or requests from authorities. An erasure request from the customer blocks it at once in all their orders.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Register a special order and see it in the purchase list (Priority: P1)

An employee finds a product by SKU or name, enters the quantity wanted and saves the special order. The quantity appears in the weekly purchase proposal, marked as a special order, without anyone copying it by hand.

**Why this priority**: This is the core need. Without it, requested products are missed or tracked on paper.

**Independent Test**: With synthetic data, register an order for a product with no calculated need, open the draft proposal and confirm a line with the ordered quantity and a "Pedido" mark.

**Acceptance Scenarios**:

1. **Given** a draft proposal and a product with no calculated need, **When** the employee registers an order for 2 units, **Then** the proposal has a line for 2 units, marked as a special order.
2. **Given** a product with a calculated need of 10 units, **When** an order for 3 units is registered, **Then** the line asks for 13 units before pack and minimum-order rules, and its explanation shows the 10 and the 3 separately.
3. **Given** the current proposal is already submitted, approved or exported, **When** an order is registered, **Then** that proposal and its approval do not change, the order waits for the next proposal, and the employee is told so.
4. **Given** no draft proposal exists, **When** an order is registered, **Then** it is kept as pending and included when the next proposal is generated.
5. **Given** a product with stock available, **When** the employee selects it, **Then** the available stock is shown before saving, and the employee can still register the order.
6. **Given** a product with no active supplier or no known cost, **When** an order is registered, **Then** it is kept and shown to the buyer as needing attention; it is never dropped.
7. **Given** a product that is not in the catalogue, **When** the employee registers the order with a short product description, **Then** it is saved as "pendiente de vincular" and stays out of the proposal; **when** someone links it to a SKU, **then** it enters the purchase list.
8. **Given** a person with only the shop-employee role, **When** they try to edit a proposal, see costs or approve, **Then** they are refused.

---

### User Story 2 - Link the order to a customer, or create one (Priority: P1)

While registering the order, the employee searches the Siweb customers. If the customer exists, the employee selects it. If not, the employee creates it in Siweb without leaving the order or losing what was typed.

**Why this priority**: Staff must know who the product is for when it arrives.

**Independent Test**: Against a simulated Siweb, register one order for an existing synthetic customer and one for a customer created during the order; confirm both orders show the right customer.

**Acceptance Scenarios**:

1. **Given** an existing customer, **When** the employee searches by part of the name, phone or e-mail, **Then** the customer is listed and can be linked.
2. **Given** a search with no match, **When** the employee creates the customer with a name and a phone or e-mail, **Then** the data is shown for confirmation, the customer is created in Siweb and linked, and the order data already typed is kept.
3. **Given** a new customer whose phone or e-mail already belongs to another customer, **When** the employee saves, **Then** the existing customer is offered instead and no duplicate is created unless the employee confirms.
4. **Given** an order with no customer, **When** it is saved, **Then** it is accepted and shown as "Sin cliente"; a customer can be linked later while the order is open.
5. **Given** Siweb does not respond, **When** the employee searches for or creates a customer, **Then** a clear message says so and the order can still be saved without a customer.
6. **Given** the creation request ends without a clear answer, **When** the employee tries again, **Then** the system first checks whether the customer was created, so no duplicate appears.
7. **Given** a user whose second-factor confirmation is not recent, **When** they confirm a new customer, **Then** they are asked to confirm it again, and the order data already typed is kept.

---

### User Story 3 - Follow orders in the "Pedidos" section (Priority: P1)

Staff open "Pedidos" from the navigation and see every special order with its product, quantity, customer, date and state. They can find an order, see whether the goods have arrived, and mark it as handed over or cancelled.

**Why this priority**: The requester named this section as the final goal.

**Independent Test**: With synthetic orders in every state, filter by state and customer, open one order, and complete its path to handed over.

**Acceptance Scenarios**:

1. **Given** orders in several states, **When** a user filters by state or searches by customer, SKU or product, **Then** only matching orders are listed.
2. **Given** an order included in a proposal, **When** the buyer confirms the supplier order and later the goods are matched as received, **Then** the order state moves to ordered and then to received without manual copying.
3. **Given** a received order, **When** the employee marks it as handed over, **Then** it closes, with who and when recorded, and its customer is shown as "Datos bloqueados" from then on.
4. **Given** an open order not yet ordered from the supplier, **When** it is cancelled, **Then** its quantity leaves the draft proposal and the history stays visible.
5. **Given** an order already ordered from the supplier, **When** it is cancelled, **Then** the user is warned that the goods are on their way and the buyer sees that those units have no customer.

---

### User Story 4 - The buyer sees and controls special orders in the proposal (Priority: P2)

The buyer can tell special-order quantities from calculated quantities, open the orders behind a line, and adjust the line as usual. If the final quantity no longer covers the orders, the system says so.

**Why this priority**: People decide purchases. The buyer needs the reason for each quantity, but the flow already works without this detail.

**Independent Test**: Reduce a line below its special-order quantity and confirm the warning and the affected orders.

**Acceptance Scenarios**:

1. **Given** a line with two special orders, **When** the buyer opens its explanation, **Then** both orders and their quantities are listed.
2. **Given** that line, **When** the buyer reduces it below the special-order total, **Then** a warning names the orders left uncovered, and those orders return to pending if the proposal is approved that way.

### Edge Cases

- Two orders for the same product: quantities add up in one line per supplier, and each order keeps its own state.
- Only part of the goods arrives: the oldest orders are covered first; the rest stay as ordered and the shortage is shown.
- The same order is saved twice (double click or retry): one order is created.
- Two people edit the same order at once: the second save is refused with a "reload" message.
- The product becomes inactive after the order is registered: the order is flagged for the buyer, not deleted.
- The quantity is changed after the order was included in a draft: the draft follows. Once ordered from the supplier, the quantity can no longer be edited.
- Pack rounding buys more than requested: the surplus is normal stock and is not assigned to the customer.
- Received units waiting for a customer: they are not counted as available when the next proposal is calculated.
- A received order is never collected: it stays visible with the number of days waiting until staff hand it over or cancel it.
- A linked customer is deleted or merged in Siweb: there is no scheduled check, so this is detected when an on-demand lookup or detail read for that customer finds no contact. The order stays, marked as needing a customer review.
- The SKU linked to an uncatalogued order already has other orders: the quantities add up as usual.

## Requirements *(mandatory)*

### Functional Requirements

**Registering orders**

- **FR-001**: Authorised employees MUST be able to register a special order with one or more products, each with a whole quantity of at least 1 and an optional date needed.
- **FR-002**: The system MUST provide a shop-employee role that can manage special orders and their customers but cannot see costs, edit proposals directly, approve, or change configuration. Buyers and administrators MUST also be able to manage special orders; viewers and approvers MUST NOT by those roles alone.
- **FR-003**: Users MUST identify products by SKU or name; internal identifiers MUST never be shown or asked for.
- **FR-004**: When the product is not in the catalogue, the system MUST accept the order with a short product name (at most 120 characters), keep it out of the proposal, and list it as pending link until an authorised user links it to a SKU. The name identifies the product only: it is not a note, is shown only in "Pedidos" until a SKU is linked, is never logged, exported or used in purchasing decisions, and is cleared when the SKU is linked. The form MUST warn against typing customer or health data in it.
- **FR-005**: The form MUST show the product's available stock and the date of that figure before saving.

**Purchase list**

- **FR-006**: Every open special order MUST be included automatically in the current draft proposal, or in the next one generated when there is no draft.
- **FR-007**: Special-order quantities MUST be added to the calculated need, shown separately from it, and stated in the line explanation. Existing supplier, pack and minimum-order rules apply to the total. A budget cap MUST NOT silently drop special-order units: when a cap binds, the shortfall is shown and the buyer decides (FR-010, FR-011).
- **FR-008**: A special order MUST NOT change a submitted, approved or exported proposal.
- **FR-009**: A change made to a draft by registering, editing or cancelling an order MUST be recorded as an edit by that person, so the existing rule against self-approval applies.
- **FR-010**: Orders that cannot become a proposal line (no supplier, no cost, inactive product) MUST be listed for the buyer with the reason.
- **FR-011**: The system MUST warn the buyer when a line no longer covers its special orders and MUST name the affected orders.
- **FR-012**: Each order unit MUST be purchased once: an order already ordered from a supplier MUST NOT be added to a later proposal, and received units waiting for a customer MUST NOT count as available stock.

**Customers**

- **FR-013**: Users MUST be able to link an order to one existing Siweb customer, create a customer in Siweb during the order, or leave the order without a customer.
- **FR-014**: Siweb MUST be the only customer list. Customer lookup and creation MUST stay disabled until the constitution permits them and the creation has been verified on a non-production record. Suppliers MUST NOT be offered as customers.
- **FR-015**: The system MUST request only a name and at least one of phone or e-mail, and MUST keep only the customer's Siweb reference and name with the order; phone and e-mail are read from Siweb when needed. All other customer data returned by Siweb MUST be discarded. Tax identifiers, addresses, prescriptions, animal health data and free-text notes MUST NOT be requested or stored.
- **FR-016**: Before creating a customer, the system MUST check Siweb for a probable duplicate by phone or e-mail and show the data to the user for confirmation. The person registering the order reviews it, and a recent second-factor confirmation MUST be required. A retry MUST NOT create a second customer. Every creation attempt MUST be audited with its outcome.
- **FR-017**: Customer data MUST be visible only to people who can manage special orders, and MUST NOT appear in proposal exports, logs or operational messages.
- **FR-018**: The application MUST NOT change or delete Siweb customers; corrections are made in Siweb. When a customer asks for erasure, an administrator MUST be able to block that customer's reference and name in all their orders, open or closed, in one action. Open orders can still be completed, and the audit records who did it and when, without the customer's name. The system MUST remind the administrator that the contact in Siweb has to be handled there.
- **FR-019**: The customer's reference and name MUST be blocked automatically when an order closes, and deleted automatically 5 years after it closes. Blocked data MUST NOT appear in lists, searches or filters. Only an administrator may open it, for a legal claim or a request from a competent authority, and the audit MUST record who, when and the reason, without the customer's name. The order itself remains, without a customer.

**"Pedidos" section**

- **FR-020**: The navigation MUST include a "Pedidos" section listing special orders with customer, SKU, product, quantity, date registered, date needed and state. It MUST support search and filters by state, customer and product; the customer is shown and searchable only while the order is open (FR-019).
- **FR-021**: Each order line MUST have one state: pending link, pending, in proposal, ordered, received, handed over or cancelled. The order MUST show a summary of its lines.
- **FR-022**: The ordered and received states MUST follow the existing supplier-order confirmation and goods-receipt matching. If receipt cannot be matched automatically, an authorised user MUST be able to mark it received.
- **FR-023**: Every creation, change of state, edit and cancellation MUST record who and when. Audit entries MUST refer to the customer without copying personal data.
- **FR-024**: Orders past their date needed, and received orders not yet handed over, MUST stand out in the list.

**General**

- **FR-025**: This feature MUST NOT send anything to suppliers or customers.
- **FR-026**: All visible text MUST be Spanish (es-ES) with Spanish date and number formats, and the section MUST meet the accessibility level of the existing screens.
- **FR-027**: Tests and examples MUST use synthetic products and customers only.

### Key Entities

- **Special order (pedido)**: a request registered by an employee; has an optional customer, date registered, optional date needed, who registered it and one or more lines.
- **Special-order line**: one product (or a description until it is linked to a SKU), a quantity and a state; related to the proposal line and supplier order that cover it.
- **Customer (cliente)**: the person the order is for; owned by Siweb, referenced by the order; may have many orders.
- **Proposal line (existing)**: now distinguishes the calculated quantity from the special-order quantity.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An employee can register an order for an existing customer in under 1 minute, and for a new customer in under 2 minutes, not counting the second-factor confirmation.
- **SC-002**: 100 % of open special orders are either in the purchase list, waiting for the next proposal, or listed as needing attention with a reason.
- **SC-003**: No special-order unit is purchased twice or missed across a complete cycle of proposal, supplier order, receipt and hand-over in tests.
- **SC-004**: Staff can find any customer's open order and state its situation in under 30 seconds.
- **SC-005**: No approved proposal changes because of an order registered later.
- **SC-006**: No customer data appears in exports, logs or repository content in automated checks.

## Assumptions

- "Lista de compra" is the existing weekly purchase proposal; no second list is created.
- Linking a customer is optional, because the request says the order "can" be linked.
- The existing sign-in, approval, supplier-order confirmation and receipt matching are reused.
- Buyers keep full control of the final quantity; a special order is a request, not an approval to purchase.
- Sales of special-order products keep counting as demand under the existing rules; changing the forecast is outside this feature.
- Invoices and tax records, with their own legal periods, stay in Siweb and are outside this feature. Customer data is not used for commercial communications.
- Returns and warranty claims after hand-over are handled with the invoice in Siweb, so the order can be blocked as soon as it closes, with no extra waiting period.
- The 5-year period is the owner's decision (2026-12-21). Before real customer data is used, a privacy adviser should confirm the civil-claims basis (Spanish Civil Code, art. 1964.2), blocking at closing, and the privacy notice given to customers.
- It is not yet verified that Siweb can search customers by phone or e-mail, distinguish them from suppliers, or create one with only a name and a phone or e-mail. These are open assumptions to check (Gate 0) before implementing the customer functions.
- Customer requests share the existing Siweb request limit.
- This is the first feature that stores customer personal data, so the plan needs an explicit privacy review under constitution Principle II.
