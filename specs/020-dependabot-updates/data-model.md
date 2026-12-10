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

## Planned outcomes

| PR | Package | Planned outcome | Companions |
|----|---------|-----------------|------------|
| #4 | actions/upload-artifact 7.0.2 | applied | — |
| #23 | azure/login 3.1.0 | applied | — |
| #34 | astral-sh/setup-uv 10.4.2 | applied | — |
| #10 | @eslint/js 10 | applied | eslint 10, typescript-eslint ^8.75, eslint-plugin-react-hooks 7 |
| #8 | @vitejs/plugin-react 6 | applied | vite 8, vitest 4, `vite.config.ts` chunk setting |
| #9 | react-i18next 18 | applied | i18next 27, Node 22 (CI, Dockerfile, `engines`) |
| #11 | i18next 26.6.0 | superseded by #9 (i18next 27) | — |
| #7 | typescript 7.0.2 | deferred | blocked by typescript-eslint peer `<6.1.0` |

State change: `open` → (branch merged) → Dependabot PR closed with a link; deferred PRs stay open with a comment.
