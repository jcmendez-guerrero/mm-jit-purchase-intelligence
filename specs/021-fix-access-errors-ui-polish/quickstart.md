# Quickstart: validating feature 021

Synthetic data and test accounts only. Never point any step at a real Siweb host.

## Prerequisites

- Python 3.12 with each service's test dependencies; Node 20+ for `apps/web`.
- For deployed checks: the test environment, a test account with only `admin`, one with only `buyer`, one with only `viewer` (registry roles set through Administración).

## 1. Role inclusion and separation of duties (local, automated)

```bash
cd services/api-bff && python -m pytest -q -k "role_inclusion or admin"
```

```bash
cd services/procurement-service && python -m pytest -q -k "separation_of_duties or admin_approves"
```

Expected: an admin-only principal passes viewer, buyer and approver checks. Approving a proposal the admin created or last edited fails with `separation_of_duties`. Releasing an override the admin set fails. A deactivated admin is refused.

## 2. User token issue and validation (local, automated)

```bash
cd packages/contracts && python -m pytest -q -k "user_token or effective_roles"
```

Expected: a token signed with the gateway key validates in a service configured with the matching public key. A wrong audience, an expired token, an unknown `kid` or a tampered signature gives 401. `granted_roles` equals the token's roles and `roles` is expanded. A token from the dev issuer and one from the Entra-style issuer still validate (two issuers trusted).

## 3. Missing signer fails readiness (local, automated)

```bash
cd services/api-bff && python -m pytest -q -k "readiness and signing"
```

Expected: with `MMI_ENV=prod` and no `MMI_BFF_SIGNING_KEY`, `/readyz` is not ready and the log names the missing setting without key material. With `MMI_ENV=dev` and `MMI_DEV_ISSUER_URL`, behaviour is unchanged.

## 4. Screen states and layout (local, automated plus visual)

```bash
cd apps/web && npm run typecheck && npm run lint && npm test
```

```bash
cd apps/web && npm run e2e -- --grep "no-access|indicator-layout|tabs"
```

Expected per [contracts/ui-states.md](contracts/ui-states.md): a viewer opening a buyer-only screen sees only `NoAccess`; a failed screen load shows one error with no placeholder; tabs in Configuración are equal height; indicator cards align their action rows. Then check visually in light and dark themes at 1280 px and 768 px.

## 5. Header

With dev login as a test user that has an e-mail, the header shows the e-mail and "Administrador" (not the id).

## 6. Deployed test environment (manual)

1. Run the key setup script for the environment (it writes the two Key Vault secrets; it prints no key material), then deploy.
2. Check that the revision is healthy. A deployment without the secrets must show as unhealthy (SC-005).
3. Sign in as the buyer test account and open every side-menu screen: no "No se pudo verificar la identidad" (SC-001).
4. Sign in as the admin-only test account: open every screen and save once on each editable screen. Approving another person's submitted proposal works after fresh MFA; approving your own is refused (SC-002).
5. Separately, check that a worker job's call to a service still validates (Entra managed-identity token). If it does not, record it as a follow-up; it is outside this feature (research R1).

## Deploying feature 021

1. Once per environment, before the first deploy that contains feature 021, create the gateway's signing key in that environment's Key Vault:

   ```bash
   scripts/setup-bff-signing-key.sh <key-vault-name>
   ```

   It writes `mmi-bff-signing-key` (read only by the gateway identity) and `mmi-bff-signing-pub` (read by inventory-, forecast- and procurement-service), and prints only those names and the key id.
2. Deploy as usual. Without the secrets the revisions fail readiness on `/readyz` and the deployment shows as unhealthy (FR-004).
3. To rotate, run the script with `--rotate`, deploy with `bffSigningPubPrevSecretName = 'mmi-bff-signing-pub-prev'`, and clear that parameter at the next deploy.

The cost writer is a job that calls procurement with its own managed identity; it does not check user tokens and needs neither secret.
