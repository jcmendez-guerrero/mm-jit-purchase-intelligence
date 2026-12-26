# Feature Specification: First real data visible in the deployed system

**Feature Branch**: `023-first-real-data-visible`

**Created**: 2026-12-25

**Status**: Draft

**Input**: User description: "I'm still not able to see any data in the system"

## Context: why the screens are empty

Checked in the deployed environment on 2026-12-25, read-only. The screens are empty because the system has never received any ERP data. Several links of the chain are broken, and repairing only the first one would still leave the screens empty:

| # | Observed | Consequence |
| --- | --- | --- |
| 1 | Every nightly collection in the 14 days reviewed stopped before its first request to the ERP, because the background process could not prove its own identity to the private stores it needs. The latest code has the same fault. | No product, stock, movement or supplier has ever arrived. |
| 2 | The processes that turn collected data into stock, forecasts and proposals fail for the same reason, every 10 minutes. | Data would stay unprocessed even if it arrived. |
| 3 | The back-office services are not registered as destinations that the others can ask for access to. The dashboard indicators already end in an error. | After 1 and 2 are repaired, calls between services are expected to keep failing. |
| 4 | The corrected collection (feature 022, Siweb data) is merged but not deployed. The deployed version misreads several ERP fields. | Loading with the deployed version would store wrong or incomplete stock. |
| 5 | The first-connection check of feature 022 has not been run. | The new version refuses to collect until it passes. |
| 6 | The failed-collection and out-of-date-data alerts are defined but not active in the deployed environment. | Nobody was told in two weeks of failures. |
| 7 | The screens say that there is no data, not that collection has never worked. | The owner cannot tell "nothing yet" from "broken". |

Feature 022 (Siweb data) defines **what** is collected and how it is interpreted. This feature makes that chain **run in the deployed environment** and makes its state visible.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Real products and stock appear on the screens (Priority: P1)

After the correction is deployed and the first-connection check passes, the owner signs in and sees the shop's own products, stock and suppliers, without loading any file.

**Why this priority**: This is the request. Without it no other function has any value.

**Independent Test**: In an environment that uses the same kind of identity as the deployed one, start a collection and follow a product from the ERP to the screen.

**Acceptance Scenarios**:

1. **Given** the deployed system and a valid ERP access, **When** a collection runs, **Then** it reaches the ERP and stores what it receives.
2. **Given** collected data is waiting, **When** the processing steps next run, **Then** each one reads its input and passes its result to the next without manual help.
3. **Given** the catalogue and stock have been processed, **When** the owner opens the dashboard and the product screens, **Then** they show real products by SKU with their stock.
4. **Given** the first-connection check has not passed for a kind of data, **When** the collection runs, **Then** that kind stays blocked and the status screen says that the check is pending.

---

### User Story 2 - Forecasts and proposals are calculated from that data (Priority: P1)

Once the movement history has arrived, products show a forecast or the reason they have none, and the buyer can generate a purchase proposal.

**Why this priority**: Stock alone is already in the ERP. The value of the system is the prediction and the proposal, and both depend on calls between services that fail today.

**Independent Test**: With synthetic history loaded in a deployed-like environment, open the dashboard and generate a proposal; no step ends in an identity error.

**Acceptance Scenarios**:

1. **Given** movement history has been processed, **When** forecasts are next calculated, **Then** each stocked product shows a forecast or the reason it has none.
2. **Given** forecasts exist, **When** the buyer generates a proposal, **Then** it uses the collected stock, forecast and costs.
3. **Given** a signed-in user, **When** they open the dashboard, **Then** every indicator shows a value or an honest "not enough data" state, never an error.

---

### User Story 3 - An empty screen explains itself (Priority: P2)

When a screen has no data because no collection has ever reported, the first load is still running or collection is failing, it says which, in plain Spanish. An administrator also gets a direct way to the collection status.

**Why this priority**: The owner has reported missing data without any means of knowing the cause. It does not produce data, so it follows the repair.

**Independent Test**: Put the system in each of the four states (never reported, loading, failing, collected with no results) and open the main screens.

**Acceptance Scenarios**:

1. **Given** no collection has ever reported, **When** any user opens a screen that depends on ERP data, **Then** it says that Siweb data has not been received and that no collection has reported.
2. **Given** a first load in progress, **When** the screen is opened, **Then** it says that data is still arriving and the figures are partial.
3. **Given** the latest collection failed, **When** the screen is opened, **Then** it says so, even if no collection has ever succeeded, and gives the age of the data shown, if there is any.
4. **Given** data is complete and a filter returns nothing, **When** the screen is opened, **Then** it shows the ordinary "no results" message.
5. **Given** a collection fails before it reaches the ERP but can still report, **When** an administrator opens the status screen, **Then** the failed attempt appears there with its time and a plain cause.
6. **Given** a collection fails so early that it cannot report at all, **When** an administrator opens the status screen, **Then** it says since when no collection has reported, instead of showing the previous result as current.

---

### User Story 4 - A broken chain is noticed within a day (Priority: P2)

If collection or processing stops working, the responsible person receives a message without having to open the application.

**Why this priority**: Two weeks of nightly failures went unnoticed. The same must not happen after the first load.

**Independent Test**: Cause a failure on purpose in each step and check that a message arrives.

**Acceptance Scenarios**:

1. **Given** a nightly collection fails, **When** the night ends, **Then** the responsible person receives a message naming what failed.
2. **Given** a processing step fails repeatedly, **When** one hour has passed, **Then** the responsible person receives one message, not one per attempt.
3. **Given** a new version is deployed in which a background process cannot reach something it needs, **When** the deployment ends, **Then** it is reported as failed.

### Edge Cases

- The identity is accepted but lacks permission on one store: the failure names that dependency; it is not reported as "no data".
- The ERP access is rejected or expired: collection stops without repeated attempts, as in feature 022, and the status shows it.
- The check finds that one kind of data differs from the documentation: that kind stays blocked, the others load, and screens that need it say what is missing.
- The first load lasts several nights: screens say that their figures are partial, including the screens where proposals and scenarios are generated.
- An earlier version left a saved position without its data: the first load starts from the beginning, with no gaps or duplicates.
- The other application that shares the ERP access uses up the hourly allowance: the load pauses and continues later.

## Requirements *(mandatory)*

### Functional Requirements

#### Chain in operation

- **FR-001**: Every background process and service in the deployed environment MUST be able to prove its own identity to each store, queue and secret it is meant to use, and to nothing else.
- **FR-002**: Every service that needs another service MUST be able to obtain access to it in the deployed environment, and the receiving service MUST keep verifying who is calling.
- **FR-003**: The deployed system MUST run the collection defined in feature 022 (Siweb data) before any real ERP data is loaded. Its rules, including the read-only limits and the first-connection check, stay unchanged.
- **FR-004**: The first load MUST start from the beginning of the available history, regardless of any position saved by an earlier version.
- **FR-005**: Collected data MUST pass through stock, demand, forecasts and costs to the screens without manual steps.
- **FR-006**: An administrator with access to the platform MUST be able to start a collection without waiting for the night, within the same hourly limit.

#### Visible state

- **FR-007**: Screens that depend on ERP data MUST distinguish, in Spanish, between: no collection has ever reported, first load in progress, collection failing or blocked, and no results. A failure MUST take precedence over the first two whenever a collection has reported.
- **FR-008**: The message for administrators MUST lead to the existing collection status screen. Other roles MUST see the message without a link they cannot open.
- **FR-009**: The status screen MUST show the latest collection attempt, including one that failed before reaching the ERP, with time and a plain cause. When no attempt has reported for 30 hours, it MUST say so and since when. It MUST NOT show internal identifiers, addresses or credentials.
- **FR-010**: During the first load, every screen that depends on ERP data MUST say that its figures are partial, including those where proposals and scenarios are generated. Exported files are not marked.

#### Detection

- **FR-011**: The responsible person MUST be notified of a failed collection, of a processing step that keeps failing, and of data older than 30 hours. Repeated failures with one cause MUST produce one message per day at most.
- **FR-012**: Each deployment MUST verify that every background process and service can reach what it needs, without contacting the ERP, and MUST be reported as failed otherwise.
- **FR-013**: Automated tests MUST fail if a process or service is configured without the means to identify itself in the deployed environment.

#### Limits

- **FR-014**: No real business data may appear in the repository, tests, deployment output or alert messages. Tests use synthetic data only.
- **FR-015**: The correction MUST NOT add stored passwords or keys, and MUST stay within the shared monthly budget.

### Key Entities

- **Collection attempt**: one start of the collection, with time, outcome, plain cause of failure and counts per kind of data. An attempt that could not report is known only by its absence.
- **Data availability state**: what a screen can truthfully say about its data: never reported, loading, failing or complete, with the age of the data.
- **Deployment verification**: result, per process and service, of checking that each dependency can be reached.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the morning after the first successful night, the owner sees real products and their total stock without loading any file.
- **SC-002**: 7 consecutive nights finish without an identity or permission failure in any step.
- **SC-003**: Once the history load has finished, 100% of stocked products show a forecast or the reason they have none.
- **SC-004**: A signed-in administrator can open every screen in the menu with 0 errors caused by identity or by calls between services.
- **SC-005**: In each of the four data states, 100% of the screens that depend on ERP data show the matching message.
- **SC-006**: A deliberately caused failure in any step reaches the responsible person in under 24 hours, and in under 2 hours for processing steps.
- **SC-007**: 100% of deliberately misconfigured processes are detected before the deployment is reported as successful.

## Assumptions

- "The system" is the deployed application. No local environment was running when this was checked.
- "Data" is the shop's real ERP data. Showing demonstration data in the deployed system is excluded, because it could be mistaken for real stock.
- Link 3 in Context is inferred from the deployed configuration and the indicator errors; it can only be confirmed once links 1 and 2 are repaired.
- The first load may take several nights (feature 022). Catalogue and total stock come first, so something is visible before the load is complete.
- The interpretation of ERP data, the order of collection and the hourly allowance are those of feature 022 and are not reopened here.
- Resource names, detailed permissions and log extracts belong in the internal wiki, not in this public repository.

## Dependencies

- Feature 022 (Siweb data), tasks T085 to T087: deployment, first-connection check and follow-up of the first load. This feature removes what blocks them.
- Gate 0 (feature 001, T129), completed by the owner before the first real collection.
- The owner's approval of the production deployment and of any new service registration in the company directory.
