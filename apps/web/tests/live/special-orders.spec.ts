import { expect, test, type Page } from "@playwright/test";

/**
 * Feature 022 (quickstart step 6): the "Pedidos" journey against the real services, with the stack's synthetic products (MMI_DEMO_SEED=1).
 *   PLAYWRIGHT_BASE_URL=http://localhost:8080 npx playwright test --config playwright.live.config.ts special-orders
 * The customer steps need customers enabled against the synthetic mock; while they are off (the default, until Gate 0) that test is skipped with its reason.
 */

const signInAs = async (page: Page, userId: string) => {
  const res = await page.request.post("/api/auth/dev-login", { data: { user_id: userId, roles: [] } });       // the registry decides the roles
  expect(res.ok(), `dev login as ${userId}: ${res.status()}`).toBeTruthy();
};
const customersEnabled = async (page: Page) => ((await (await page.request.get("/api/customers/status")).json()) as { enabled: boolean }).enabled;
const pick = async (page: Page, sku: string) => {
  await page.getByLabel("Buscar producto").first().fill(sku);
  await page.getByRole("button", { name: "Buscar", exact: true }).first().click();
  await page.getByRole("button", { name: new RegExp(`Elegir ${sku}`) }).click();
};
const detail = (page: Page) => page.getByRole("table", { name: "Productos del pedido" });

test("an order goes from the shop to the draft proposal, and an uncatalogued product waits for its SKU", async ({ page }) => {
  await signInAs(page, "shop-1");
  await page.goto("/pedidos");
  const name = `Producto especial ${Date.now()}`;
  await pick(page, "SIN-002");
  await expect(page.getByText(/disponibles \d+ a|stock no disponible/)).toBeVisible();                        // before saving
  await page.getByRole("button", { name: "Añadir otro producto" }).click();
  await page.getByLabel("Nombre del producto si no está en el catálogo").fill(name);
  await page.getByRole("button", { name: "Registrar pedido" }).click();
  await expect(page.getByText(/entrarán en la compra cuando tengan un SKU/)).toBeVisible();
  await expect(page.getByRole("table", { name: "Pedidos registrados" })).toContainText(name);

  await signInAs(page, "buyer-1");
  await page.goto("/pedidos");
  await page.getByRole("row", { name: new RegExp(name) }).getByRole("button", { name: "Ver pedido" }).click();
  await detail(page).getByLabel("SKU del producto").fill("SIN-004");
  await detail(page).getByRole("button", { name: "Asignar SKU" }).click();
  await expect(detail(page)).toContainText("SIN-004");
  await expect(detail(page)).toContainText("Producto sintetico D");
  await expect(detail(page).getByText("Pendiente de SKU")).toHaveCount(0);

  await page.goto("/propuestas");
  await page.getByRole("row", { name: /SIN-002/ }).getByRole("button", { name: "Ver justificación" }).click();
  await expect(page.getByText(/unidades son de \d+ pedidos? de cliente/)).toBeVisible();                      // the special units apart from the calculated need
  await page.getByRole("list", { name: "Pedidos de clientes en esta línea" }).getByRole("link", { name: /SIN-002/ }).first().click();
  await expect(detail(page)).toBeVisible();                                                                   // the link opens the order itself
});

test("a new customer: the probable duplicate comes first, the data is confirmed, and is blocked at hand-over", async ({ page }) => {
  await signInAs(page, "shop-1");
  test.skip(!(await customersEnabled(page)), "customers are off on this stack (MMI_CUSTOMERS_ENABLED=0, the default until Gate 0)");
  const person = `Clara Inventada ${Date.now()}`;
  await page.goto("/pedidos");
  const started = Date.now();
  await pick(page, "SIN-003");
  await page.getByRole("button", { name: "Crear cliente nuevo" }).click();
  await page.getByLabel("Nombre del cliente").fill(person);
  await page.getByLabel("Teléfono").fill("600000001");                                                        // the synthetic mock already holds this phone
  await page.getByRole("button", { name: "Crear cliente en Siweb" }).click();
  await expect(page.getByRole("dialog")).toContainText(person);
  await page.getByRole("dialog").getByRole("button", { name: "Crear cliente en Siweb" }).click();
  await expect(page.getByRole("list", { name: "Clientes parecidos" })).toContainText("Ana Sintética");
  await page.getByRole("button", { name: "Es otra persona: crear igualmente" }).click();
  await expect(page.getByText(`Cliente: ${person}`)).toBeVisible();
  await page.getByRole("button", { name: "Registrar pedido" }).click();
  await expect(page.getByText(/Pedido registrado/)).toBeVisible();
  console.log(`order with a new customer registered in ${((Date.now() - started) / 1000).toFixed(1)} s (scripted, no typing time)`);

  const found = Date.now();
  await page.getByLabel("Buscar por SKU, producto o cliente").fill(person);
  await page.getByRole("button", { name: "Filtrar" }).click();
  const row = page.getByRole("row", { name: new RegExp(person) });
  await expect(row).toHaveCount(1);
  console.log(`order found by customer in ${((Date.now() - found) / 1000).toFixed(1)} s (scripted)`);
  await row.getByRole("button", { name: "Ver pedido" }).click();
  await page.getByRole("button", { name: "Ver teléfono y correo" }).click();
  await expect(page.getByText("600000001")).toBeVisible();
  await page.getByRole("button", { name: "Cancelar pedido" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancelar pedido" }).click();
  await expect(page.getByText(/Datos bloqueados/).first()).toBeVisible();                                     // closing the order blocks its customer data
  await expect(page.getByRole("cell", { name: person })).toHaveCount(0);
});
