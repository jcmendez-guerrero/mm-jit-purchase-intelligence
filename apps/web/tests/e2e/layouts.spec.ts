import { expect, test } from "@playwright/test";
import { drillPage, json, overview, signIn } from "./dashboard-mock";
import { mockProposal, mockScenario, mockSuppliers, pageAnswer, signInAs } from "./ui-helpers";

/** T094 / T095 — the screen layouts of design.md §8, and how they stack on narrow screens. Synthetic data. */

const line = (id: string, supplier: string, name: string) => ({
  id, sku: `SYN-${id}`, product_name: `Producto ${id}`, supplier_id: supplier, supplier_name: name, qty: 10, unit_cost_with_recargo: "5.2600", line_total: "52.6000",
  risk: "low", confidence: "high", manual_override: false, topup: false, constraints_applied: [],
  explanation: { policy: "forecast", forecast_eligible: true, service_level: "95", horizon_days: 14, expected_demand: 8, safety_stock: 2, order_up_to: 12, reorder_point: 5, need: 10, top_up: false, clinical_critical: false, position: { on_hand: 0, expiring: 0, usable: 0, inbound: 0, total: 0 }, supplier: { chosen: supplier, reason: "lowest_cost", alternatives: [], rejected: [] }, cost: { unit: "5.2600", source: "manual", status: "ok" }, constraints: [] },
});

test("each supplier of a proposal has a tab with its line count, its conditions and its lines", async ({ page }) => {
  await signInAs(page, "buyer");
  const summary = { id: "prop-1", week: "2026-W45", status: "draft", version: 3, created_by: "buyer-1", updated_at: "2026-11-04T10:00:00Z" };
  const group = (id: string, name: string, subtotal: string) => ({ supplier_id: id, supplier_name: name, subtotal, discount: "0.00", delivery_charge: "0.00", total_cost: subtotal, free_delivery: false, minimum_status: "ok", expected_delivery_date: null });
  await page.route("**/api/proposals", (r) => r.fulfill(json([summary])));
  await mockProposal(page, () => ({ ...summary, last_edited_by: null, terms_version_ids: null, approval: null, supplier_groups: [group("s1", "Proveedor A", "105.20"), group("s2", "Proveedor B", "52.60")], lines: [line("a", "s1", "Proveedor A"), line("b", "s2", "Proveedor B"), line("cc", "s1", "Proveedor A")] }));
  await page.goto("/propuestas");
  const table = page.getByRole("table", { name: "Tabla de propuestas de compra" });
  await expect(table.locator("tbody tr")).toHaveCount(3);
  await page.getByRole("tab", { name: "Proveedor A 2" }).click();
  await expect(table.locator("tbody tr")).toHaveCount(2);
  await expect(page.getByRole("article", { name: "Subtotal" })).toContainText("105,20");
  await page.getByRole("tab", { name: "Proveedor B 1" }).click();
  await expect(table.locator("tbody tr")).toHaveCount(1);
  await expect(table.getByText("Producto b")).toBeVisible();
});

test("scenarios: the form sits beside the comparison on wide screens and stacks below 1024 px", async ({ page }) => {
  await signInAs(page, "buyer");
  await page.route("**/api/scenarios", (r) => r.fulfill(json({ scenarios: [{ id: "sc1", name: "Sin proveedor A", status: "ready", created_by: "buyer-1", created_at: "2026-11-09T08:00:00Z", delta_total: "100.0000" }] })));
  await mockSuppliers(page, () => []);
  await mockScenario(page, () => ({
    id: "sc1", name: "Sin proveedor A", status: "ready", parameters: {}, result_hash: "h", created_by: "buyer-1", created_at: "2026-11-09T08:00:00Z",
    summary: { baseline: { total: "1000.0000", over_budget: "0.0000", lines: 4 }, scenario: { total: "1100.0000", over_budget: "0.0000", lines: 4, budget: null, utilisation: null }, delta_total: "100.0000", changes: [], binding: [], infeasible: null, notes: [] },
    results: [], sensitivity: [],
  }));
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/escenarios");
  await page.getByRole("button", { name: /Abrir Sin proveedor A/ }).click();
  const form = page.getByRole("form", { name: /Nuevo escenario|Escenario/ }).first();
  const detail = page.getByRole("article", { name: "Sin proveedor A" });
  await expect(detail).toBeVisible();
  const wide = await page.evaluate(() => {
    const f = document.querySelector("#scenario-form")!.getBoundingClientRect();
    const d = document.querySelector("article")!.getBoundingClientRect();
    return { formRight: f.right, detailLeft: d.left, formWidth: f.width };
  });
  expect(wide.detailLeft).toBeGreaterThanOrEqual(wide.formRight - 1);
  expect(wide.formWidth).toBeLessThan(420);
  await page.setViewportSize({ width: 900, height: 900 });
  const narrow = await page.evaluate(() => ({ formBottom: document.querySelector("#scenario-form")!.getBoundingClientRect().bottom, detailTop: document.querySelector("article")!.getBoundingClientRect().top }));
  expect(narrow.detailTop).toBeGreaterThanOrEqual(narrow.formBottom - 1);
  void form;
});

test("suppliers: the list sits beside the term editor on wide screens", async ({ page }) => {
  await signInAs(page, "buyer");
  const terms = { min_order_value: "150.0000", min_qty_for_delivery: null, free_delivery_threshold: null, delivery_charge: "9.5000", order_days: [1], delivery_schedule: null, lead_time_days: 3, order_cutoff_time: null, delivery_weekdays: [], discounts: [], payment_terms_days: null, preferred: false, reliability: null, disabled: false, valid_to: null };
  await mockSuppliers(page, () => [{ id: "s1", name: "Proveedor Sintético A", terms, version: 1 }]);
  await page.route("**/api/suppliers/s1/terms", (r) => r.fulfill(json({ supplier_id: "s1", version: 1, current: terms, history: [] })));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/proveedores");
  await page.getByRole("button", { name: "Proveedor Sintético A" }).click();
  await expect(page.locator("#terms-title")).toBeVisible();
  const geometry = await page.evaluate(() => {
    const list = document.querySelector(".mmi-split__aside")!.getBoundingClientRect();
    const editor = document.querySelector("#terms-title")!.getBoundingClientRect();
    return { listRight: list.right, editorLeft: editor.left };
  });
  expect(geometry.editorLeft).toBeGreaterThanOrEqual(geometry.listRight - 1);
});

test("configuration: the tabs are one row above the open section", async ({ page }) => {
  await signInAs(page, "buyer");
  const consoleData = {
    purchasing: { ok: true, data: { as_of: "2026-11-09", weekly_budget: null, policies: [] } },
    demand: { ok: true, data: { exclusions: [], rules: [] } },
    forecast: { ok: true, data: { as_of: "2026-11-09", parameters: [] } },
  };
  await page.route("**/api/policy-console*", (r) => r.fulfill(json(consoleData)));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/configuracion");
  const tabs = page.getByRole("tab");
  await expect(tabs).toHaveCount(4);
  const boxes = await tabs.evaluateAll((els) => els.map((e) => e.getBoundingClientRect()));
  expect(boxes[1]!.top).toBe(boxes[0]!.top);
  const panel = await page.getByRole("tabpanel").evaluate((e) => e.getBoundingClientRect().top);
  expect(panel).toBeGreaterThanOrEqual(boxes[0]!.bottom - 1);
});

test("imports: the steps are numbered because they really are a sequence", async ({ page }) => {
  await signInAs(page, "buyer");
  await page.route("**/api/imports", (r) => r.fulfill(json({ datasets: [] })));
  await page.route("**/api/imports/jobs", (r) => r.fulfill(json({ jobs: [], background_over_rows: 0 })));
  await page.goto("/importaciones");
  await expect(page.getByRole("heading", { name: /^1\. / })).toBeVisible();
  await expect(page.getByRole("heading", { name: /^2\. / })).toBeVisible();
});

test("a 500-line proposal shows its lines in pages, with its total always in sight", async ({ page }) => {
  await signInAs(page, "buyer");
  const summary = { id: "prop-1", week: "2026-W45", status: "draft", version: 3, created_by: "buyer-1", updated_at: "2026-11-04T10:00:00Z" };
  const lines = Array.from({ length: 500 }, (_, i) => line(`l${i}`, i < 300 ? "s1" : "s2", i < 300 ? "Proveedor A" : "Proveedor B"));
  const group = (id: string, name: string, subtotal: string) => ({ supplier_id: id, supplier_name: name, subtotal, discount: "0.00", delivery_charge: "0.00", total_cost: subtotal, free_delivery: false, minimum_status: "ok", expected_delivery_date: null });
  await page.route("**/api/proposals", (r) => r.fulfill(json([summary])));
  await mockProposal(page, () => ({ ...summary, last_edited_by: null, terms_version_ids: null, approval: null, total_cost: "2630.00", supplier_groups: [group("s1", "Proveedor A", "1578.00"), group("s2", "Proveedor B", "1052.00")], lines }));
  const t0 = Date.now();
  await page.goto("/propuestas");
  const table = page.getByRole("table", { name: "Tabla de propuestas de compra" });
  await expect(table).toBeVisible();
  expect(Date.now() - t0).toBeLessThan(3000);
  await expect(table.locator("tbody tr")).toHaveCount(50);      // only the first page is in the page
  await expect(page.getByText("Página 1 de 10")).toBeVisible();
  const total = page.locator(".mmi-total-bar");
  await expect(total).toHaveText(/Total de la propuesta\s*2\.630,00\s*€/);
  await expect(total).toBeInViewport({ ratio: 1 });
  // what takes the focus is not hidden under the total (FR-047)
  const button = table.getByRole("button", { name: /Ver justificación/ }).nth(30);
  await button.focus();
  const [under, above] = [await total.boundingBox(), await button.boundingBox()];
  expect(above!.y + above!.height).toBeLessThanOrEqual(under!.y);
  await page.getByRole("button", { name: "Siguiente" }).click();
  await expect(page.getByText("Página 2 de 10")).toBeVisible();
  await expect(table.getByText("SYN-l50", { exact: true })).toBeVisible();
});

// T042 (feature 021, FR-012–FR-016): equal tabs, a standard gap between stacked blocks, aligned indicator cards; in both themes.
for (const appearance of ["light", "dark"] as const) {
  test.describe(`${appearance} theme`, () => {
    test.beforeEach(async ({ page }) => {
      await page.addInitScript((a) => localStorage.setItem("mmi.ui.appearance", a), appearance);
    });

    for (const width of [1280, 768]) {
      test(`configuration at ${width} px: every tab has the same height and width; card blocks keep a 16 px gap`, async ({ page }) => {
        await signInAs(page, "admin");
        const consoleData = {
          purchasing: { ok: true, data: { as_of: "2026-11-09", weekly_budget: null, policies: [] } },
          demand: { ok: true, data: { exclusions: [], rules: [] } },
          forecast: { ok: true, data: { as_of: "2026-11-09", parameters: [] } },
        };
        await page.route("**/api/policy-console*", (r) => r.fulfill(json(consoleData)));
        await page.setViewportSize({ width, height: 900 });
        await page.goto("/configuracion");
        const tabs = page.getByRole("tab");
        await expect(tabs).toHaveCount(5);
        const sizes = await tabs.evaluateAll((els) => els.map((e) => ({ h: (e as HTMLElement).offsetHeight, w: (e as HTMLElement).offsetWidth })));
        for (const s of sizes) {
          expect(Math.abs(s.h - sizes[0]!.h), `tab heights ${JSON.stringify(sizes)}`).toBeLessThanOrEqual(1);
          expect(Math.abs(s.w - sizes[0]!.w), `tab widths ${JSON.stringify(sizes)}`).toBeLessThanOrEqual(1);
        }
        await expect(page.getByRole("button", { name: "Cargar política" })).toBeVisible();
        const gaps = await page.locator("section[aria-labelledby='policies-title'] [role=tabpanel] > .mmi-card").evaluate((card) => {
          const inner = card.children.length === 1 ? card.children[0]! : card;           // a section may hold its blocks in one wrapper
          const blocks = [...inner.children].filter((c) => (c as HTMLElement).offsetParent !== null).map((c) => c.getBoundingClientRect());
          return blocks.slice(1).map((b, i) => b.top - blocks[i]!.bottom);
        });
        expect(gaps.length).toBeGreaterThan(0);
        for (const g of gaps) expect(g, `gaps ${JSON.stringify(gaps)}`).toBeGreaterThanOrEqual(15.5);
      });
    }

    test("dashboard: with every indicator failed, the retry buttons of one row share their top and height", async ({ page }) => {
      await signInAs(page, "buyer");
      const failed = overview(3);
      failed.indicators = failed.indicators.map((i) => ({ ...i, value: null, state: "error" }));
      await page.route("**/api/dashboard/overview**", (r) => r.fulfill(json(failed)));
      await page.setViewportSize({ width: 1280, height: 900 });
      await page.goto("/panel");
      const retries = page.locator(".mmi-figures").getByRole("button", { name: "Reintentar" });
      await expect(retries).toHaveCount(failed.indicators.length);
      const rows = await page.locator(".mmi-figures > .mmi-figure").evaluateAll((cards) => {
        const byRow = new Map<number, { top: number; height: number }[]>();
        for (const card of cards) {
          const found = [...card.querySelectorAll("button")].find((b) => b.textContent?.trim() === "Reintentar");
          if (!found) continue;
          const button = found.getBoundingClientRect();
          const rowTop = Math.round(card.getBoundingClientRect().top);
          byRow.set(rowTop, [...(byRow.get(rowTop) ?? []), { top: button.top, height: button.height }]);
        }
        return [...byRow.values()];
      });
      for (const row of rows) {
        for (const b of row) {
          expect(Math.abs(b.top - row[0]!.top), `retry tops ${JSON.stringify(row)}`).toBeLessThanOrEqual(1);
          expect(Math.abs(b.height - row[0]!.height)).toBeLessThanOrEqual(1);
        }
      }
    });
  });
}

/** Feature 023, T010 (contracts/ui-patterns.md §2): the blocks of the reference screens come in the agreed order, wide beside narrow from 1024 px and stacked below. */
const box = (loc: import("@playwright/test").Locator) => loc.evaluate((e) => { const r = e.getBoundingClientRect(); return { top: r.top + scrollY, left: r.left, right: r.right, bottom: r.bottom + scrollY, width: r.width }; });

for (const width of [1280, 768, 375]) {
  test(`Panel at ${width} px: figures, demand beside ABC/XYZ, alerts beside the weekly budget, then the other charts`, async ({ page }) => {
    await signIn(page);
    await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/panel");
    const card = (name: string) => page.locator(".mmi-card, .mmi-figure").filter({ has: page.getByRole("heading", { name, exact: true, level: 3 }) });
    await expect(card("Productos por días de cobertura")).toBeVisible();
    const [stock, demand, matrix, alerts, spend, others] = await Promise.all(["Valor del stock", "Demanda diaria real y previsión", "Variantes por grupo ABC/XYZ", "Alertas de inventario", "Gasto propuesto", "Productos por días de cobertura"].map((n) => box(card(n))));
    expect(demand!.top).toBeGreaterThan(stock!.bottom);
    expect(alerts!.top).toBeGreaterThan(demand!.bottom);
    expect(others!.top).toBeGreaterThan(alerts!.bottom);
    if (width >= 1024) {
      expect([matrix!.top, spend!.top]).toEqual([demand!.top, alerts!.top]);
      expect(demand!.width).toBeGreaterThan(matrix!.width);
      expect(alerts!.width).toBeGreaterThan(spend!.width);
    } else {
      expect(matrix!.top).toBeGreaterThanOrEqual(demand!.bottom);
      expect(alerts!.top).toBeGreaterThan(matrix!.bottom);
      expect(spend!.top).toBeGreaterThanOrEqual(alerts!.bottom);
    }
  });

  test(`product page at ${width} px: figures, demand beside the diagnosis, then the lots`, async ({ page }) => {
    await signIn(page);
    await page.route("**/api/dashboard/skus/SYN-1", (r) => r.fulfill(json({ sku: "SYN-1", name: "Producto sintético", stock: { on_hand: 15 }, coverage: null, demand: { units: 84, days: 28 }, forecast: null, supplier: null, expiry_lots: [{ batch: "L1", quantity: 10, expiry_date: "2027-12-20", band: "later" }], states: ["no_cost"] })));
    await page.route("**/api/dashboard/skus/SYN-1/demand*", (r) => r.fulfill(json({ sku: "SYN-1", from: "2026-11-01", to: "2026-11-02", series: [{ day: "2026-11-01", actual: 4, censored_rows: 0, kind: "actual_erp" }, { day: "2026-11-02", actual: 2, censored_rows: 0, kind: "actual_erp" }], estimated: [] })));
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/panel/skus/SYN-1");
    const card = (name: string) => page.locator(".mmi-card, .mmi-figure").filter({ has: page.getByRole("heading", { name, exact: true, level: 3 }) });
    const [stock, demand, diagnosis, lots] = await Promise.all(["Existencias", "Demanda diaria real y previsión", "Diagnóstico del stock", "Lotes y caducidades"].map((n) => box(card(n))));
    expect(demand!.top).toBeGreaterThan(stock!.bottom);
    if (width >= 1024) expect(diagnosis!.top).toBe(demand!.top);
    else expect(diagnosis!.top).toBeGreaterThanOrEqual(demand!.bottom);
    expect(lots!.top).toBeGreaterThanOrEqual(Math.max(demand!.bottom, diagnosis!.bottom));
  });
}

test("the ABC/XYZ matrix prints nine cells, opens the products of one, and shows a viewer no amount", async ({ page }) => {
  await signIn(page, ["viewer"]);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview(1, { abc_xyz: { ok: true, data: { cells: [{ abc: "C", xyz: "Z", variant_count: 7 }] } } }))));
  const asked: string[] = [];
  await page.route("**/api/dashboard/drilldown*", (r) => {
    asked.push(new URL(r.request().url()).search);
    return r.fulfill(json(drillPage("abc_xyz", [])));
  });
  await page.goto("/panel");
  const cells = page.getByRole("table", { name: "Variantes por grupo ABC/XYZ" }).getByRole("button");
  await expect(cells).toHaveCount(9);
  expect((await cells.allInnerTexts()).join(" ")).not.toContain("€");
  await cells.last().click();
  await expect(page.getByRole("complementary", { name: "Productos del grupo CZ" })).toBeVisible();
  expect(asked[0]).toContain("abc=C&xyz=Z");
});

for (const width of [1280, 768, 375]) {
  test(`Propuestas, Calidad and Administración at ${width} px: their blocks come in the agreed order`, async ({ page }) => {
    const inOrder = async (blocks: Array<import("@playwright/test").Locator>) => {
      for (const b of blocks) await expect(b).toBeVisible();
      const boxes = await Promise.all(blocks.map((b) => box(b)));
      boxes.slice(1).forEach((b, i) => expect(b.top, `block ${i + 1} is below block ${i}`).toBeGreaterThanOrEqual(boxes[i]!.bottom - 1));
    };
    await signInAs(page, "admin");
    await page.setViewportSize({ width, height: 900 });
    const summary = { id: "prop-1", week: "2026-W45", status: "draft", version: 3, created_by: "buyer-1", updated_at: "2026-11-04T10:00:00Z" };
    const group = { supplier_id: "s1", supplier_name: "Proveedor A", subtotal: "52.60", discount: "0.00", delivery_charge: "0.00", total_cost: "52.60", free_delivery: false, minimum_status: "ok", expected_delivery_date: null };
    await page.route("**/api/proposals", (r) => r.fulfill(json([summary])));
    await mockProposal(page, () => ({ ...summary, last_edited_by: null, terms_version_ids: null, approval: null, total_cost: "52.60", supplier_groups: [group], lines: [line("a", "s1", "Proveedor A")] }));
    await page.route("**/api/data-quality/import-errors**", (r) => r.fulfill(json({ count: 0, ...pageAnswer([], r.request().url()) })));
    const none = { ok: false, error: "data_not_available" };
    await page.route("**/api/admin/ops/summary", (r) => r.fulfill(json({ backup: none, cost: none })));
    const title = page.getByRole("heading", { level: 1 });

    await page.goto("/propuestas");
    await page.getByRole("tab", { name: "Proveedor A 1" }).click();
    await inOrder([title, page.getByRole("tablist"), page.getByRole("article", { name: "Subtotal" }), page.getByRole("table", { name: "Tabla de propuestas de compra" })]);
    await expect(page.locator(".mmi-total-bar")).toBeInViewport({ ratio: 1 });

    await page.goto("/calidad");
    await inOrder([title, page.locator("main .mmi-figures").first(), page.getByRole("heading", { name: "Movimientos en cuarentena", level: 3 })]);

    await page.goto("/administracion/estado");
    await inOrder([title, page.getByRole("tablist"), page.locator("main .mmi-figures").first()]);
  });
}
