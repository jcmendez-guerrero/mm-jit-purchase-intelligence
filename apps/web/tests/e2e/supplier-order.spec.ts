import { expect, test } from "@playwright/test";
import { json, overview, signIn } from "./dashboard-mock";

/** Feature 022, T092: once a proposal is approved, the buyer records the order placed with a supplier. Synthetic data, mocked backend. */

const line = (id: string, sku: string, qty: number) => ({ id, sku, product_name: `Producto sintético ${sku}`, supplier_id: "s1", qty, unit_cost_with_recargo: "3.5000", line_total: "35.00", explanation: {}, edited_from_id: null, manual_qty: false, locked: false });

test("the buyer confirms the order of an approved proposal", async ({ page }) => {
  await signIn(page, ["buyer"]);
  const summary = { id: "prop-12345678", week: "2026-W45", status: "approved", version: 3, created_by: "buyer-1", updated_at: "2026-11-04T10:00:00Z" };
  let confirmed: string | null = null;
  let sent: unknown = null;
  const group = () => ({ supplier_id: "s1", supplier_name: "Proveedor Sintético", supplier_name_short: "Proveedor Sintético", subtotal: "70.00", shipping: "0.00", total: "70.00", minimum_status: "met", free_delivery: true, confirmed_at: confirmed });
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview())));
  await page.route("**/api/proposals", (r) => r.fulfill(json([summary])));
  await page.route("**/api/proposals/prop-12345678", (r) =>
    r.fulfill(json({ ...summary, last_edited_by: null, terms_version_ids: null, approval: null, supplier_groups: [group()], lines: [line("l1", "SYN-1", 10), line("l2", "SYN-2", 10)] })),
  );
  await page.route("**/api/proposals/prop-12345678/orders/s1/confirm", (r) => {
    sent = r.request().postDataJSON();
    confirmed = "2026-11-05T10:00:00Z";
    return r.fulfill(json({ order_id: "o1", cost_writes: [] }, 201));
  });
  await page.goto("/");
  await page.getByRole("navigation").getByRole("link", { name: "Propuestas de compra", exact: true }).click();
  await page.getByRole("button", { name: "Confirmar pedido a Proveedor Sintético" }).click();
  await page.getByLabel(/Cantidad pedida de SYN-1/).fill("8");
  await page.getByLabel(/Cantidad pedida de SYN-2/).fill("0");
  await page.getByLabel(/Coste por unidad con recargo de SYN-1/).fill("3,25");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await page.getByRole("button", { name: "Confirmar pedido", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Confirmar pedido" }).click();
  await expect(page.getByText("Pedido confirmado el 05/11/2026")).toBeVisible();
  expect(sent).toEqual({ lines: [{ line_id: "l1", qty: 8, cost_with_recargo: "3.25" }, { line_id: "l2", qty: 0, cost_with_recargo: "3.5" }] });
});
