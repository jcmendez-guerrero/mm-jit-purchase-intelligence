import { expect, test } from "@playwright/test";
import { ROUTES, signInAs } from "./ui-helpers";

/** Feature 023, T011 (spec, "Left out"): nothing from the mock-ups that the project forbids or does not have, and at most one primary action per screen. */

const LEFT_OUT = /recepción de mercancía|ajustar (el )?stock|recuento ciego|dispensa(r|ción)|punto de venta|historia clínica|\bcitas?\b|reclamaci(ón|ones)|devoluci(ón|ones) a proveedor|imprimir etiquetas|notificaciones|en vivo|en directo|tiempo real|calibraci(ón|ones)|certificad[oa]|cumplimiento|\d+\s?°C|\bv\d+\.\d+\.\d+|\b(am|pm)\b/i;

for (const path of [...ROUTES, "/panel/skus/SYN-1", "/pedidos"]) {
  test(`${path} has no left-out element and at most one primary action`, async ({ page }) => {
    await signInAs(page, "admin");
    await page.goto(path);
    await expect(page.getByRole("heading").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    const text = await page.evaluate(() => [document.body.innerText, ...[...document.querySelectorAll("[aria-label],[title]")].map((e) => `${e.getAttribute("aria-label") ?? ""} ${e.getAttribute("title") ?? ""}`)].join("\n"));
    expect(text.match(LEFT_OUT)?.[0]).toBeUndefined();
    expect(await page.locator(".mmi-button--primary:visible").count()).toBeLessThanOrEqual(1);
  });
}
