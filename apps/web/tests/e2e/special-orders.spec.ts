import { expect, test, type Route } from "@playwright/test";
import { json, pageInfo, signIn } from "./dashboard-mock";

/** T062 (feature 022, quickstart step 6): a shop employee registers a special order with a Siweb customer and finds it in "Pedidos". Synthetic data, mocked backend. */

const now = new Date().toISOString();
const ORDER = {
  id: "o-1", version: 1, registered_by: "shop-1", registered_at: now, date_needed: null, customer_ref: null, customer_name: null, customer_state: "none", closed_at: null,
  lines: [{ id: "l-1", sku: "SYN-1", product_name: "Pienso sintético", description: null, qty: 2, state: "in_proposal", flags: [], stock: { available: 4, as_of: now } }],
};
const LINKED = { ...ORDER, version: 2, customer_ref: 501, customer_name: "Ana Sintética", customer_state: "active" };

test("register an order with a customer and see it in Pedidos", async ({ page }) => {
  await signIn(page, ["shop"]);
  let created = false;
  const orders: unknown[] = [];
  await page.route("**/api/special-orders?*", (r) => r.fulfill(json({ orders, page_info: pageInfo(orders.length) })));
  await page.route("**/api/special-orders", (r: Route) => {
    if (r.request().method() !== "POST") return r.fulfill(json({ orders, page_info: pageInfo(orders.length) }));
    expect(r.request().headers()["idempotency-key"]).toBeTruthy();
    created = true;
    orders.push({ ...LINKED, lines: LINKED.lines.map((l) => ({ ...l, stock: undefined })) });
    return r.fulfill(json(ORDER, 201));
  });
  await page.route("**/api/special-orders/products?*", (r) => r.fulfill(json({ products: [{ sku: "SYN-1", name: "Pienso sintético" }] })));
  await page.route("**/api/special-orders/products/stock?*", (r) => r.fulfill(json({ sku: "SYN-1", stock: { available: 4, as_of: now } })));
  await page.route("**/api/customers/status", (r) => r.fulfill(json({ enabled: true })));
  await page.route("**/api/customers/search?*", (r) => r.fulfill(json({ matches: [{ customer_ref: 501, name: "Ana Sintética", phone_masked: "••••••001", email_masked: null }] })));
  await page.route("**/api/special-orders/o-1", (r) => r.fulfill(json(LINKED)));
  await page.goto("/");
  await page.getByRole("heading", { name: "Pedidos de clientes" }).waitFor();
  await page.getByLabel("Buscar producto").fill("pien");
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.getByRole("button", { name: "Elegir SYN-1 · Pienso sintético" }).click();
  await expect(page.getByText(/disponibles 4 a/)).toBeVisible();          // before the order is saved
  await page.getByLabel("Cantidad").fill("2");
  await page.getByLabel("Buscar cliente en Siweb").fill("ana");
  await page.getByRole("button", { name: "Buscar cliente" }).click();
  await page.getByRole("button", { name: "Elegir Ana Sintética · ••••••001" }).click();
  await page.getByRole("button", { name: "Registrar pedido" }).click();
  await expect(page.getByText(/ya están en la propuesta de compra/)).toBeVisible();
  expect(created).toBe(true);
  await expect(page.getByRole("cell", { name: /Ana Sintética/ }).first()).toBeVisible();
});
