# Quickstart: validating feature 023

Prerequisites: Docker, Python 3.12 environment, Node 22 with Playwright browsers. Synthetic data only; never point any of this at a real Siweb host. In a worktree set `PYTHONPATH=$PWD/packages/testing/src:$PWD/packages/contracts/python`, and run `npm ci` in `apps/web` before building.

1. **Contracts**: `pytest packages/contracts/tests`, then `python -m gates run` from `scripts/`. Expected: no breaking change reported, every new endpoint registered.
2. **Services**: `pytest` in `services/inventory-service`, `services/procurement-service`, `services/forecast-service` and `services/api-bff`. Expected: list results equal the independent calculation; answers without the new parameters are unchanged; no hidden amount reaches a role without cost access.
3. **Web**: in `apps/web`, `npm run lint`, `npm test`, `npm run build`, `npm run check:bundle`. Expected: total at most 350 kB, charts at most 160 kB.
4. **End to end**: `npx playwright test`. Expected: existing journeys pass, plus navigation, tabs, tables, charts and search, with 0 serious or critical axe findings in both appearances.
5. **Scale**: start the live stack (`scripts/live-stack/README.md`), load the large dataset with `seed.py --large`, and run the live scale test. Expected: SC-004 and SC-005 times.

## Scenarios to try by hand

| Story | Do this | Expect |
|---|---|---|
| US1 | Open each screen in light and dark beside its Stitch pattern | The checklist in [ui-patterns.md](contracts/ui-patterns.md) sections 1 and 2 holds |
| US2 | Filter a table, collapse the navigation panel, reload | Filter kept, narrow panel from the first moment, labels on focus |
| US3 | Edit a value in Compras, choose Demanda | Asked to keep editing or discard |
| US3 | Open `/configuracion` and `/administracion/registro` | First permitted tab; the audit tab |
| US4 | Sort a products list by coverage, go to page 3, open a product, go back | Same order and page |
| US4 | Open a link with a cost sort as a viewer on the Panel | No amounts, a notice names what was ignored |
| US4 | Search a customer in Pedidos | The address does not change |
| US5 | Request three years, move the period with the keyboard, choose Semanas | Peaks and stockouts still visible, grouping stated |
| US6 | From three screens, press Ctrl+K and type part of a SKU | Product found and opened without the mouse |

## Checks that need people

The owner reviews the five screens named in SC-001, and team members try the three tasks of SC-003.
