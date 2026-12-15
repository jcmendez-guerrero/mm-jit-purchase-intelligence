# Feature Specification: Working screens for signed-in users and a consistent layout

**Feature Branch**: `021-fix-access-errors-ui-polish`

**Created**: 2026-12-15

**Status**: Draft

**Input**: User description: "There are multiple problems that are needed to be fixed, the app as itself have the UI unorganized with not correct padding and spaces buttons with different sizes, etc, I'm not capable to perform stuff even that I'm admin. Multiple panels show that there are errors"

## Context: what the deployed app shows today

Observed in the deployed environment while signed in with the `admin` role (screenshots supplied with the request):

1. **Propuestas de compra**, **Costes y proveedores** and the dashboard indicators (Valor del stock, Cobertura, Demanda) all show "No se han podido cargar los datos. No se pudo verificar la identidad para completar la acción." Every panel that needs data from the back-office services fails the same way, so the app cannot be used once deployed.
2. **Configuración → Políticas de compra y previsión** tells an administrator "No tienes permiso para realizar esta acción" and still draws the section tabs with a loading skeleton that never resolves. Screens that list `admin` among their allowed roles work for an administrator; screens that list only a lower role (for example "anyone who can view") refuse the administrator.
3. The header shows the user's internal identifier (a long code) instead of a readable name or e-mail.
4. Layout is inconsistent: section tabs of different heights (a two-line label makes one tab taller than its siblings), error boxes touching the content below them, a section heading glued to the error box above it, "Reintentar" buttons of different sizes and vertical positions across neighbouring cards, the retry button placed between the value and its caption, and "Cómo se calcula" not looking like an action.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Data panels load for a signed-in user in the deployed app (Priority: P1)

A buyer or administrator signs in through the company sign-in and opens the dashboard, purchase proposals, costs and suppliers. Each panel shows its data (or an honest "no data yet" message), not an identity error.

**Why this priority**: Today no data screen works in the deployed app; nothing else matters until this does.

**Independent Test**: In the deployed test environment, sign in with a test account that has the buyer role and open every screen in the side menu. No panel shows "No se pudo verificar la identidad".

**Acceptance Scenarios**:

1. **Given** a user signed in through the company sign-in in the deployed environment, **When** they open Propuestas de compra, **Then** the list of proposals (or the empty-list message) appears and no identity error is shown.
2. **Given** the same user, **When** they open the dashboard, **Then** Valor del stock, Cobertura and Demanda each show a value or the documented "not enough data" state, never an error caused by identity.
3. **Given** the back-office services are reachable but the system cannot obtain a service credential, **When** any panel loads, **Then** the user sees one clear message that the service is temporarily unavailable, and operators find the cause recorded in the logs; the user is not told their own identity failed.
4. **Given** a signed-in user, **When** a back-office service receives a request on that user's behalf, **Then** the service still sees who the user is, their roles and how recently they confirmed their second factor (the existing rules on fresh confirmation, self-approval and audit keep working).

---

### User Story 2 - An administrator can do everything a viewer, buyer and approver can (Priority: P1)

An administrator opens Configuración, Proveedores, Calidad y datos, Datos predictivos and every other screen. Anything a viewer may see, a buyer may change or an approver may approve, an administrator may also do, except approving their own items.

**Why this priority**: The user is the administrator and cannot configure purchasing policies, which blocks the purchasing workflow.

**Independent Test**: With a test account holding only the `admin` role, open every screen and perform one save on each editable screen (policies, supplier terms, stocking flags). None is refused for lack of role.

**Acceptance Scenarios**:

1. **Given** a user whose only role is admin, **When** they open Configuración → Políticas de compra y previsión, **Then** the sections load and they can save a change.
2. **Given** a user whose only role is admin, **When** they open any screen that a viewer may open, **Then** it loads.
3. **Given** a user whose only role is admin, **When** they try to approve a proposal they created or last edited, **Then** it is still refused (separation of duties is unchanged).
6. **Given** a user whose only role is admin, **When** they approve a proposal or release a cost update created by another person, after a fresh second-factor confirmation, **Then** it is accepted.
4. **Given** a user whose role was revoked or who was deactivated, **When** they next act, **Then** they are refused as today (role inclusion never restores a revoked or inactive account).
5. **Given** an administrator acting under an included role, **When** the action is audited, **Then** the audit entry shows the actual user and their actual role.

---

### User Story 3 - Refusals and errors are shown once, cleanly (Priority: P2)

When a user really lacks permission, the screen shows the refusal and nothing else: no tabs, forms or loading placeholders behind it. When one panel fails, the error sits inside that panel with normal spacing and a single, consistently placed retry action.

**Why this priority**: Mixed states (refusal plus an endless loading placeholder) make users think the app is broken and hide the real problem.

**Independent Test**: With a viewer-only test account, open a screen that needs the buyer role; with the back-office stopped, open the dashboard. Compare against the rules in FR-009–FR-011.

**Acceptance Scenarios**:

1. **Given** a user without the required role, **When** they open a restricted screen, **Then** only the refusal message and the "Ir al panel de control" action are shown; no section tabs or loading placeholders are shown.
2. **Given** a panel whose data failed to load, **When** it shows the error, **Then** the order is: title, message, "Reintentar"; the retry action has the same size and position in every card; the period, update-time and source lines stay below in their usual place.
3. **Given** a loading placeholder, **When** loading ends in success or failure, **Then** the placeholder disappears.

---

### User Story 4 - A consistent, tidy layout across all screens (Priority: P2)

Every screen follows the same spacing, button sizing and alignment rules, so the app looks organised and predictable.

**Why this priority**: The user reports the UI as disorganised; it erodes trust in the numbers shown.

**Independent Test**: Visual review of every screen in the side menu at desktop and tablet widths, in light and dark themes, against FR-012–FR-017.

**Acceptance Scenarios**:

1. **Given** a group of section tabs, **When** one label is longer than the others, **Then** all tabs in the group keep the same height and the long label wraps or is shortened without breaking alignment.
2. **Given** any two stacked blocks (heading, message box, card, list), **When** they are shown, **Then** there is a visible, uniform gap between them; no block touches another.
3. **Given** buttons of the same kind (primary, secondary, retry) on one screen, **When** they are shown, **Then** they have the same height, padding and text size.
4. **Given** a row of indicator cards, **When** they are shown side by side, **Then** labels, values, actions and captions line up across the cards.
5. **Given** the "Cómo se calcula" control, **When** it is shown, **Then** it looks and behaves like an action (pointer, visible focus, keyboard operable).

---

### User Story 5 - The header shows who is signed in, readably (Priority: P3)

The header shows the signed-in person's display name or e-mail and role, not an internal identifier.

**Why this priority**: Cosmetic, but visible on every screen.

**Independent Test**: Sign in with a test account and read the header.

**Acceptance Scenarios**:

1. **Given** a signed-in user with a known name, **When** any screen is shown, **Then** the header shows the name (or the e-mail if no name is known) and the Spanish role label.
2. **Given** a user with no name or e-mail available, **When** the header is shown, **Then** a short neutral label ("Usuario") is shown instead of the identifier.

### Edge Cases

- A user holds several roles (for example buyer and approver): the union of their permissions applies, as today.
- The back-office services are starting from zero: the first request may be slow; the panel shows its loading state, then data, not an identity error.
- A service credential expires mid-session: the next request obtains a new one without the user signing in again.
- The user's second-factor confirmation is older than allowed for a sensitive action (cost release, approval): they are asked to confirm again, as today; this is not shown as a generic error.
- A screen is viewed at tablet width: tabs may stack, but stay equal in width and height within the stack.
- Local development (dev login and local credential issuer) keeps working exactly as before.

## Clarifications

### Session 2026-12-15

- Q: Can an administrator approve proposals and release cost updates? → A: Yes, admin also acts as approver, never for items they created or last edited.

## Requirements *(mandatory)*

### Functional Requirements

**Access in the deployed environment**

- **FR-001**: In every deployed environment, the system MUST be able to call the back-office services on behalf of the signed-in user without a development-only credential source.
- **FR-002**: The credential passed to a back-office service MUST carry the signed-in user's identity, the roles the user holds after the role-registry check (revoked roles removed, inactive users refused), and their second-factor time, so existing rules (fresh confirmation, no self-approval, audit) keep working.
- **FR-003**: When a service credential cannot be obtained, the system MUST show a "servicio no disponible temporalmente" message (not a message about the user's identity) and MUST record the cause for operators without exposing secrets.
- **FR-004**: A missing credential configuration MUST be detected when the system starts in a deployed environment and reported as a failed health check, so the problem shows up at deployment, not on first use.

**Roles**

- **FR-005**: An administrator MUST be allowed every screen and action allowed to a viewer, a buyer or an approver.
- **FR-006**: An administrator MUST also be allowed to act as an approver (approve proposals, release cost updates), never for items they created or last edited.
- **FR-007**: Role inclusion MUST NOT bypass separation of duties (no self-approval), fresh second-factor requirements, deactivation or role revocation.
- **FR-008**: Audit entries MUST NOT record an included role (for example approver or buyer for an admin) as a role the user holds; where an audit entry records roles, it records only the roles granted to the user.

**Error and refusal states**

- **FR-009**: When access to a screen is refused, the screen MUST show only the refusal message and the way back; no tabs, forms or loading placeholders.
- **FR-010**: Each panel MUST show at most one error at a time, inside the panel, in the order title → message → retry action.
- **FR-011**: Loading placeholders MUST be removed once a request succeeds or fails.

**Layout consistency**

- **FR-012**: All screens MUST use one spacing scale for gaps between stacked blocks and for padding inside cards and message boxes.
- **FR-013**: Buttons of the same kind MUST share height, padding and text size on every screen.
- **FR-014**: Tabs in one group MUST share height and width; long labels MUST wrap or be shortened without changing the group's alignment.
- **FR-015**: Cards shown side by side MUST align their label, value, actions and captions on common lines.
- **FR-016**: Interactive text ("Cómo se calcula", help icons) MUST look and behave as an action: pointer, visible focus, keyboard operable.
- **FR-017**: The layout rules MUST hold in light and dark themes and at desktop and tablet widths.

**Header**

- **FR-018**: The header MUST show the user's display name, or e-mail if no name is known, and the Spanish role label; it MUST NOT show the internal user identifier.

**General**

- **FR-019**: All new or changed user-facing text MUST be Spanish (es-ES) and come from the shared text catalogue.
- **FR-020**: Automated checks MUST cover: an admin reaching viewer- and buyer-level screens; separation of duties still refusing an admin's own items; the refusal-only screen; and the service-credential failure message.

### Key Entities

- **Signed-in session**: who the user is, their display name or e-mail, their roles, and when they last confirmed their second factor.
- **Role**: viewer, buyer, approver, admin; defines which screens and actions are allowed, with admin including viewer, buyer and approver.
- **Service credential**: the short-lived proof, issued on the user's behalf, that a back-office service accepts; carries user, roles and second-factor time.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In the deployed test environment, 100% of screens in the side menu load for a signed-in buyer with no identity error.
- **SC-002**: A user with only the admin role can open 100% of screens and complete a save on every editable screen, except approving their own items.
- **SC-003**: 0 screens show a refusal message together with tabs, forms or loading placeholders.
- **SC-004**: A visual review of every screen in both themes at desktop and tablet widths finds 0 cases of touching blocks, mismatched button sizes within a kind, or unequal tabs in a group.
- **SC-005**: A deployment with missing credential configuration is reported unhealthy by the deployment's health check, before any user opens the app.
- **SC-006**: The header shows a readable name or e-mail for 100% of signed-in users who have one.

## Assumptions

- The company sign-in already deployed stays the way users authenticate; this feature does not change sign-in.
- The deployed platform can issue short-lived credentials for service-to-service calls with its existing managed identities and directory, within the shared EUR 120/month budget (no new paid service).
- Admin includes viewer, buyer and approver (decided 2026-12-15); separation of duties still applies.
- The design system from features 003 and 012 (tokens, components, themes) is the basis for the layout rules; this feature tidies its use and adds no new visual style.
- Local development (dev login, local credential issuer, local loader) keeps its current behaviour.
- Only synthetic test accounts and data are used to verify the fixes.
