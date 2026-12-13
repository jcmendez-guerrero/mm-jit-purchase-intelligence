# Data model: Apply open Dependabot updates

No application data changes. The only "data" is the outcome record the PR description must carry (FR-009).

## Dependency update

| Field | Values |
|-------|--------|
| pr | Dependabot PR number |
| package | package or action name |
| from / to | versions; `to` is what was actually applied |
| group | actions, eslint, vite, i18n |
| companions | other packages or files changed for it |
| outcome | `applied` · `superseded` (another update covers it) · `deferred` |
| reason | required when outcome is not `applied` |

## Outcomes (2026-12-10)

| PR | Package | Outcome | Applied version | Companions |
|----|---------|---------|-----------------|------------|
| #4 | actions/upload-artifact | applied | v7.0.2 (`cf430e0`) | — |
| #23 | azure/login | applied | v3.1.0 (`a641126`), same OIDC inputs | — |
| #34 | astral-sh/setup-uv | applied | v10.4.2 (`36300ba`) | — |
| #10 | @eslint/js | applied | ^10.0.1 | eslint ^10.16.0, typescript-eslint ^8.75.0, eslint-plugin-react-hooks ^7.1.1 |
| #8 | @vitejs/plugin-react | applied | ^6.3.1 | vite ^8.4.2, vitest ^4.1.12, `vite.config.ts` (`codeSplitting` group, `vitest/config` types) |
| #9 | react-i18next | applied | ^18.0.3 | i18next ^27.2.11 |
| #11 | i18next | superseded by #9 | ^26.7.2 in the intermediate commit, then ^27.2.11 | — |
| #7 | typescript | deferred | stays ^5.6 (5.9.3) | blocked: typescript-eslint 8.75.0 peer `typescript >=4.8.4 <6.1.0`; unblocked when a typescript-eslint release accepts TypeScript 7 |

All web updates also rely on Node 22 (CI `node-version`, `apps/web/Dockerfile` build stage `node:22-alpine@sha256:2dcba0c…`, `engines.node >=22`).

State change: `open` → (branch merged) → Dependabot PR closed with a link; deferred PRs stay open with a comment.
