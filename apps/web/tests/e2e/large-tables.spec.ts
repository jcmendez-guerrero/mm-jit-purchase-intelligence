import { expect, test, type Page } from "@playwright/test";
import { json, overview, signIn } from "./dashboard-mock";

/** Feature 023, T050 (contracts/ui-patterns.md §5): a list of 10,000 products searched, filtered, sorted and paged by the service. Synthetic data; the mock below answers as the service does. */

const ALL = Array.from({ length: 10_000 }, (_, i) => ({ sku: `SYN-${String(i + 1).padStart(5, "0")}`, name: `Producto sintético ${i + 1}`, available: (i * 7919) % 10_000, risk_type: i % 4 === 0 ? "expiry" : "stockout" }));

async function alerts(page: Page, path = "/panel") {
  const asked: URLSearchParams[] = [];
  const state = { version: "v1", status: 200 };
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
  await page.route("**/api/dashboard/risk/page*", (r) => {
    if (state.status !== 200) return r.fulfill(json({ detail: "session_expired" }, state.status));
    const p = new URL(r.request().url()).searchParams;
    asked.push(p);
    const q = p.get("q")?.toLowerCase(), size = Number(p.get("page_size")), n = Number(p.get("page"));
    const found = ALL.filter((x) => (!q || `${x.sku} ${x.name}`.toLowerCase().includes(q)) && (!p.get("type") || x.risk_type === p.get("type")));
    if (p.get("sort") === "available") found.sort((a, b) => (p.get("order") === "desc" ? b.available - a.available : a.available - b.available));
    const items = found.slice((n - 1) * size, n * size).map((x) => ({ ...x, explanation_key: `risk.${x.risk_type}.imminent`, severity: "imminent", expiry_date: null, params: { sku: x.sku, available: x.available } }));
    const changed = p.has("version") && p.get("version") !== state.version;
    return r.fulfill(json({ page_info: { total: found.length, total_all: ALL.length, page: n, page_size: size, sort: p.get("sort"), order: p.get("order"), version: state.version, changed }, items, severities: { out_of_stock: 0, imminent: found.length, below_reorder_point: 0 } }));
  });
  await page.goto(path);
  const table = page.getByRole("table", { name: "Tabla de riesgos detectados" });
  await expect(table).toBeVisible();
  return { table, asked, state, first: table.locator("tbody tr").first(), search: page.getByRole("searchbox", { name: /Tabla de riesgos detectados/ }) };
}

test("the order covers every record, and only one page of rows reaches the browser", async ({ page }) => {
  const { table, first } = await alerts(page);
  await expect(page.getByText("Filas: 10.000")).toBeVisible();
  expect(await table.locator("tbody tr").count()).toBe(50);
  await table.getByRole("button", { name: "Disponible" }).click();
  await expect(first).toContainText("SYN-00001");                                    // available 0
  await table.getByRole("button", { name: "Disponible" }).click();
  await expect(first).toContainText(ALL.reduce((a, b) => (b.available > a.available ? b : a)).sku);
  await expect(table.getByRole("columnheader", { name: "Disponible" })).toHaveAttribute("aria-sort", "descending");
});

test("a search and a filter show their count and pills; without a match the filters are named and can be removed", async ({ page }) => {
  const { first, search } = await alerts(page);
  await search.fill("syn-0012");
  await expect(page.getByText("10 de 10.000")).toBeVisible();
  await expect(first).toContainText("SYN-00120");
  await page.getByLabel("Tipo de alerta").selectOption({ index: 1 });
  const pills = page.getByRole("list", { name: /filtros/i }).filter({ hasText: "syn-0012" });
  await expect(pills.getByRole("listitem")).toHaveCount(3);                          // search, type, remove all
  await search.fill("no existe");
  await expect(page.getByText(/^Filtros activos: no existe, Tipo de alerta/)).toBeVisible();
  await pills.or(page.getByRole("list", { name: /filtros/i })).getByRole("button", { name: "Quitar filtros" }).last().click();
  await expect(page.getByText("Filas: 10.000")).toBeVisible();
  expect(new URL(page.url()).search).toBe("");
});

test("only the answer to the last search is shown, and typing asks once", async ({ page }) => {
  const { asked, search } = await alerts(page);
  const before = asked.length;
  await search.pressSequentially("SYN-00777", { delay: 20 });
  await expect(page.getByText("1 de 10.000")).toBeVisible();
  expect(asked.slice(before).map((p) => p.get("q"))).toEqual(["SYN-00777"]);
});

test("a shared link opens the same view, and back returns to the previous page", async ({ page }) => {
  const { first } = await alerts(page, "/panel?orden=available&sentido=descendente&pagina=3");
  const third = await first.textContent();
  await expect(page.getByRole("button", { name: "Ir a la página 3" })).toHaveAttribute("aria-current", "page");
  await page.getByRole("button", { name: "Siguiente" }).click();
  await expect(page.getByRole("button", { name: "Ir a la página 4" })).toHaveAttribute("aria-current", "page");
  await expect(first).not.toHaveText(third!);
  await page.goBack();
  await expect(first).toHaveText(third!);
});

test("a list that changed while it was read says so and can be updated", async ({ page }) => {
  const { state } = await alerts(page);
  await expect(page.getByRole("button", { name: "Siguiente" })).toBeVisible();
  state.version = "v2";
  await page.getByRole("button", { name: "Siguiente" }).click();
  const notice = page.getByRole("status").filter({ hasText: /ha cambiado/i });
  await expect(notice).toBeVisible();
  await notice.getByRole("button").click();
  await expect(notice).toBeHidden();
});

test("a hidden column stays hidden after a reload, the SKU cannot be hidden, and the export is asked for as before", async ({ page }) => {
  const { table } = await alerts(page);
  const card = page.locator(".mmi-card", { has: table });
  await card.getByRole("button", { name: "Columnas" }).click();
  await expect(card.getByRole("checkbox", { name: "SKU" })).toBeDisabled();
  await card.getByRole("checkbox", { name: "Disponible" }).uncheck();
  await expect(table.getByRole("columnheader", { name: "Disponible" })).toHaveCount(0);
  await page.reload();
  await expect(table.getByRole("columnheader", { name: "SKU" })).toBeVisible();
  await expect(table.getByRole("columnheader", { name: "Disponible" })).toHaveCount(0);
  const asked = page.waitForRequest(/dashboard\/export/);
  await page.getByRole("button", { name: "Exportar indicadores" }).click();
  const request = await asked;
  expect(`${request.url()} ${request.postData() ?? ""}`).not.toMatch(/column|hidden/i);
});

test("a session that ends while filtering is said, and the address keeps the place", async ({ page }) => {
  const { state, search } = await alerts(page);
  await page.unroute("**/api/me");
  await page.route("**/api/me", (r) => r.fulfill(json({ detail: "not_authenticated" }, 401)));
  state.status = 401;
  await search.fill("SYN-00777");
  await expect(page.getByText("La sesión ha caducado.").first()).toBeVisible();
  expect(new URL(page.url()).pathname).toBe("/panel");
});

test("a customer's name typed in Pedidos is asked for, but is not in the address, the history or the browser's storage", async ({ page }) => {
  await signIn(page, ["shop"]);
  const asked: string[] = [];
  const line = { id: "l-1", sku: "SYN-1", product_name: "Pienso sintético", description: null, qty: 2, state: "pending", flags: [] };
  await page.route("**/api/special-orders*", (r) => {
    const p = new URL(r.request().url()).searchParams;
    asked.push(p.get("q") ?? "");
    return r.fulfill(json({ orders: [{ id: "o-1", version: 1, registered_by: "shop-1", registered_at: "2026-11-04T10:00:00Z", date_needed: null, customer_ref: 501, customer_name: "Ana Sintética", customer_state: "active", closed_at: null, lines: [line] }], total: 1, page: 1,
      page_info: { total: 1, total_all: 1, page: 1, page_size: 50, sort: null, order: null, version: "v1", changed: false } }));
  });
  await page.goto("/pedidos");
  const before = await page.evaluate(() => history.length);
  await page.getByRole("searchbox").fill("Ana Sint");
  await expect.poll(() => asked).toContain("Ana Sint");
  const kept = await page.evaluate(() => JSON.stringify([location.href, history.state, { ...localStorage }, { ...sessionStorage }]));
  expect(decodeURIComponent(kept)).not.toContain("Ana");
  expect(await page.evaluate(() => history.length)).toBe(before);
});

test("a viewer who opens a link ordered by cost sees the list without that order, and is told", async ({ page }) => {
  await signIn(page, ["viewer"]);
  const asked: Array<string | null> = [];
  await page.route("**/api/suppliers*", (r) => r.fulfill(json([])));
  await page.route("**/api/cost-writes/page*", (r) => r.fulfill(json({ page_info: { total: 0, total_all: 0, page: 1, page_size: 50, sort: null, order: null, version: "v1", changed: false }, items: [] })));
  await page.route("**/api/costs/page*", (r) => {
    const sort = new URL(r.request().url()).searchParams.get("sort");
    asked.push(sort);
    if (sort === "cost") return r.fulfill(json({ detail: "role_not_allowed" }, 403));
    return r.fulfill(json({ page_info: { total: 1, total_all: 1, page: 1, page_size: 50, sort: null, order: null, version: "v1", changed: false },
      items: [{ id: "c1", sku: "SYN-1", product_name: "Pienso sintético", supplier_id: "s1", version: 1, cost_net: null, cost_with_recargo: null, recargo_rate: null, source: "manual", verified_at: null, status: "ok", lead_time_days: null, min_order_qty: null, pack_size: null, supplier_reference: null, is_preferred: false, link_removed_at: null }] }));
  });
  await page.goto("/costes?costes.orden=cost&costes.sentido=descendente");
  await expect(page.getByRole("cell", { name: /SYN-1/ })).toBeVisible();
  expect(asked[0]).toBe("cost");
  expect(asked.at(-1)).toBeNull();
  await expect(page.getByRole("note").filter({ hasText: "costes.orden" })).toBeVisible();
  expect(new URL(page.url()).search).not.toContain("orden");
});

test("removing all the filters of the Panel removes the warehouse too", async ({ page }) => {
  await alerts(page, "/panel?almacen=1&categoria=A&desde=2026-10-01&hasta=2026-10-31");
  await page.getByRole("button", { name: "Quitar filtros" }).first().click();
  await expect.poll(() => new URL(page.url()).search).toBe("");
});
