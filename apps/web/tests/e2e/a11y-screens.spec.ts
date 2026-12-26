import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { drillPage, freshness, json, pageInfo, overview, signIn } from "./dashboard-mock";
import { mockScenario, mockSuppliers } from "./ui-helpers";

/** T171: WCAG 2 A and AA (colour contrast included) on the screens added by MMI 002. Synthetic data, mocked backends. */

const recent = new Date(Date.now() - 2 * 3_600_000).toISOString();
const SUMMARY = {
  baseline: { total: "1000.0000", over_budget: "0.0000", lines: 4 },
  scenario: { total: "1100.0000", over_budget: "50.0000", lines: 4, budget: "1200.0000", utilisation: "0.9167" },
  delta_total: "100.0000",
  changes: [{ sku: "SYN-9001", supplier_before: "s1", supplier_after: "s2", qty_before: 12, qty_after: 12, reasons: ["supplier_disabled"] }],
  binding: [{ key: "min_order:s2", params: { status: "topped_up" } }],
  infeasible: { over_by: "50.0000", clinical_critical_skus: ["SYN-9001"] },
  notes: [],
};
const DETAIL = {
  id: "sc1", name: "Sin proveedor A", status: "ready", parameters: {}, result_hash: "h", created_by: "buyer-1", created_at: recent, summary: SUMMARY,
  results: [{ supplier_id: "s2", supplier_name: "Proveedor B", order_total: "102.5000", subtotal: "108.00", delivery_charge: "4.50", discount: "10.00", free_delivery: false, expected_delivery: "2026-11-16", budget_utilisation: "0.9167", lines: [{ sku: "SYN-9001", qty: 12, unit_cost: "5.0000", line_total: "60.0000", clinical_critical: true }, { sku: null, qty: 6, unit_cost: "8.0000", line_total: "48.0000", clinical_critical: false }] }],
  sensitivity: [{ constraint_key: "budget", delta: "100.0000", cost_impact: "-20.0000" }],
};

/** Runs axe in the light and then the dark appearance (the app follows the emulated device preference). */
async function check(page: Page) {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await expect.poll(() => page.evaluate(() => document.documentElement.getAttribute("data-theme"))).toBe(scheme);
    await page.waitForTimeout(300); // let colour transitions finish before measuring contrast
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
    const bad = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(bad.flatMap((v) => v.nodes.map((n) => `${scheme} ${v.id}: ${n.target.join(" ")} ${JSON.stringify(n.any[0]?.data ?? {})}`))).toEqual([]);
  }
}

test("scenarios", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
  await mockSuppliers(page, () => [{ id: "s1", name: "Proveedor A" }, { id: "s2", name: "Proveedor B" }]);
  await page.route("**/api/scenarios", (r) => r.fulfill(json({ scenarios: [{ id: "sc1", name: "Sin proveedor A", status: "ready", created_by: "buyer-1", created_at: recent, delta_total: "100.0000" }] })));
  await mockScenario(page, () => (DETAIL));
  await page.goto("/");
  await page.getByRole("navigation").getByRole("link", { name: "Escenarios", exact: true }).click();
  await page.getByRole("button", { name: "Abrir Sin proveedor A" }).click();
  await page.getByText("Qué cambia y por qué").waitFor();
  await check(page);
});

test("predictive data import", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
  await page.route("**/api/imports", (r) => r.fulfill(json({ datasets: [] })));
  await page.route("**/api/imports/jobs", (r) => r.fulfill(json({ jobs: [], background_over_rows: 10000 })));
  await page.goto("/");
  await page.getByRole("navigation").getByRole("link", { name: "Datos predictivos", exact: true }).click();
  await page.getByRole("link", { name: "Plantilla CSV" }).waitFor();
  await check(page);
});

test("administration", async ({ page }) => {
  await signIn(page, ["viewer", "admin"]);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
  await page.route("**/api/admin/roles**", (r) => r.fulfill(json({ users: [], eligible_approvers_count: 2, valid_roles: ["viewer", "buyer", "approver", "admin"], pending: 0, failed: 0, sent: 0, oldest_pending_seconds: 0, items: [] })));
  await page.route("**/api/admin/status", (r) => r.fulfill(json({
    freshness: { ok: true, data: { stock_snapshots: { latest_day: "2026-11-09", rows: 40 }, movements: { rows: 900, quarantined: 3, latest_at: recent }, aggregates: { refreshed_at: recent } } },
    import_jobs: { ok: true, data: { jobs: [] } }, model_runs: { ok: true, data: { runs: [] } }, policy_history: { ok: true, data: [] },
    role_mirror: { ok: true, data: { pending: 0, failed: 0, sent: 4, oldest_pending_seconds: 0 } },
    cost: { budget_eur: 120, estimate_eur: 0, guardrails: { min_replicas: 0, max_replicas: 1, job_parallelism: 1 } },
  })));
  await page.goto("/");
  await page.getByRole("navigation").getByRole("link", { name: "Administración", exact: true }).click();
  await page.getByRole("heading", { name: /Estado del sistema/ }).waitFor();
  await check(page);
});

test("dashboard drill-down and supplier panels", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview(1, { spend: { ok: true, data: { proposal_id: "p1", week: "2026-W46", status: "draft", total: "300.00", by_supplier: [{ supplier_id: "s1", supplier_name: "Proveedor Sintético A", total: "300.00" }], budget: null, over_budget: false } } }))));
  await page.route("**/api/dashboard/drilldown*", (r) => r.fulfill(json({ kind: "inventory_value", truncated: true, total: 80, rows: [{ sku: "SYN-100", name: "Variante sintética", figure: "40.00" }] })));
  await page.route("**/api/suppliers/s1/terms", (r) => r.fulfill(json({ supplier_id: "s1", version: 1, history: [], current: null })));
  await page.goto("/");
  await page.getByLabel("Valor del stock").getByRole("button", { name: "Ver productos" }).click();
  await page.getByRole("complementary", { name: "Productos que forman el valor del inventario" }).waitFor();
  await page.getByRole("button", { name: "Ver proveedor Proveedor Sintético A" }).click();
  await page.getByRole("complementary", { name: "Proveedor: Proveedor Sintético A" }).waitFor();
  await check(page);
});

test("dashboard trend chart with the forecast and its notes", async ({ page }) => {
  await signIn(page);
  const base = overview();
  const estimated = Array.from({ length: 5 }, (_, i) => ({ day: `2026-11-${10 + i}`, mean: "3.50", upper: "5.00", kind: "forecast" }));
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json({ ...base, trend: { ok: true, data: { ...base.trend.data, estimated, estimated_basis: { variants: 12, seed_assisted: 2, reason: null, upper_level: "0.95" } } } })));
  await page.goto("/");
  await page.getByText(/Previsión para los próximos 5 días/).waitFor();
  await check(page);
  await page.getByRole("button", { name: "Ver como tabla" }).first().click();
  await check(page);
});


/** Feature 014 (T061): the charts with their tables and export buttons, the trust banner, the drill-down panel with its export, and the SKU page. */
const SKU_PAGE = {
  sku: "SYN-001", name: "Producto sintético", stock: { on_hand: 15 }, coverage: { days: "5.00", basis: "actual_90d" }, demand: { units: 84, days: 28 }, forecast: { daily_mean: "2.00", days: 28 },
  supplier: { id: "sup-a" }, expiry_lots: [{ batch: "L1", quantity: 10, expiry_date: "2027-12-20", band: "later" }, { batch: "L2", quantity: 5, expiry_date: "2026-11-19", band: "d0_30" }],
  states: ["cost_estimated"], cost: { value: "40.00", estimated: true, unit_cost: "2.00" },
};

test("dashboard charts, export buttons and trust banner", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
  await page.route("**/api/dashboard/freshness*", (r) => r.fulfill(json({ ...freshness({ excluded_records: 3, local_load_excluded: 2 }, "2026-10-01T08:00:00Z"), sources: freshness().sources.map((x) => ({ ...x, refreshed_at: "2026-10-01T08:00:00Z", state: "stale" })) })));
  await page.goto("/panel");
  await page.getByRole("heading", { name: "Valor que caduca por tramo" }).waitFor();
  await page.getByRole("alert").filter({ hasText: "Los datos están desactualizados" }).waitFor();
  await page.getByRole("figure", { name: "Valor que caduca por tramo" }).getByRole("button", { name: "Ver como tabla" }).click();   // the table view is scanned too
  await check(page);
});

test("dashboard drill-down panel with export", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
  await page.route("**/api/dashboard/drilldown*", (r) => r.fulfill(json(drillPage("inventory_value", [{ sku: "SYN-001", name: "Producto sintético", figure: "40.00" }], { sum: "40.00" }))));
  await page.goto("/panel");
  await page.getByRole("button", { name: "Ver productos" }).first().click();
  await page.getByRole("button", { name: "Exportar productos", exact: true }).waitFor();
  await check(page);
});

test("SKU page", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/dashboard/skus/SYN-001", (r) => r.fulfill(json(SKU_PAGE)));
  await page.goto("/panel/skus/SYN-001");
  await page.getByText("15 uds.").first().waitFor();
  await check(page);
});

test("special orders (feature 022)", async ({ page }) => {
  await signIn(page, ["viewer", "buyer"]);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
  const order = { id: "o-1", version: 1, registered_by: "shop-1", registered_at: recent, date_needed: null, customer_ref: 501, customer_name: "Ana Sintética", customer_state: "active",
    overdue: true, waiting_for_collection: false, days_waiting: 9, lines: [{ id: "l-1", sku: "SYN-1", product_name: "Pienso sintético", description: null, qty: 2, state: "pending", flags: [] }] };
  await page.route("**/api/special-orders?*", (r) => r.fulfill(json({ orders: [order], page_info: pageInfo(1) })));
  await page.route("**/api/special-orders", (r) => r.fulfill(json({ orders: [order], page_info: pageInfo(1) })));
  await page.route("**/api/special-orders/attention", (r) => r.fulfill(json({ lines: [{ order_id: "o-1", line_id: "l-1", sku: "SYN-1", qty: 2, reason: "no_supplier_or_cost" }] })));
  await page.goto("/");
  await page.getByRole("navigation").getByRole("link", { name: "Pedidos", exact: true }).click();
  await page.getByRole("heading", { name: "Pedidos que necesitan atención" }).waitFor();
  await check(page);
});
