import { describe, expect, it } from "vitest";
import esJson from "../../src/i18n/es-ES.json";
import { GROUPS, NAV_ITEMS, findItem, groupedItems, itemsFor, normalizeText, tabsFor } from "../../src/app/routes";
import { ICON_NAMES } from "../../src/ui/icons/paths";

/** T017 — route/navigation registry (contracts/ui-contracts.md §1, data-model.md "Navigation item"). */

const catalogue = esJson as Record<string, string>;
const KNOWN_ROLES = ["viewer", "buyer", "approver", "admin", "shop"];

describe("navigation registry", () => {
  it("has unique ids and paths, and paths equal ids with a leading slash", () => {
    expect(new Set(NAV_ITEMS.map((i) => i.id)).size).toBe(NAV_ITEMS.length);
    expect(new Set(NAV_ITEMS.map((i) => i.path)).size).toBe(NAV_ITEMS.length);
    for (const i of NAV_ITEMS) expect(i.path).toBe(`/${i.id}`);
  });

  it("lists the nine screens of the contract, the optional local-load screen and Pedidos (feature 022)", () => {
    expect(NAV_ITEMS.map((i) => i.id).sort()).toEqual(
      ["administracion", "calidad", "carga-local", "configuracion", "costes", "escenarios", "importaciones", "panel", "pedidos", "propuestas", "proveedores"].sort(),
    );
  });

  it("offers the local-load screen only when the capability is reported and only to buyers and admins", () => {
    const ids = (roles: string[], features?: string[]) => itemsFor(roles, features).map((i) => i.id);
    expect(ids(["viewer", "buyer"])).not.toContain("carga-local");
    expect(ids(["viewer", "buyer"], ["localLoad"])).toContain("carga-local");
    expect(ids(["viewer", "admin"], ["localLoad"])).toContain("carga-local");
    expect(ids(["viewer"], ["localLoad"])).not.toContain("carga-local");
    expect(groupedItems(["buyer"]).flatMap((g) => g.items.map((i) => i.id))).not.toContain("carga-local");
    expect(groupedItems(["buyer"], ["localLoad"]).flatMap((g) => g.items.map((i) => i.id))).toContain("carga-local");
  });

  it("resolves every label, description and group label key in es-ES.json", () => {
    for (const i of NAV_ITEMS) {
      expect(catalogue[i.labelKey], i.labelKey).toBeTruthy();
      expect(catalogue[i.descriptionKey], i.descriptionKey).toBeTruthy();
    }
    for (const g of GROUPS) expect(catalogue[g.labelKey], g.labelKey).toBeTruthy();
  });

  it("uses only icons that exist", () => {
    for (const i of NAV_ITEMS) expect(ICON_NAMES, i.id).toContain(i.icon);
  });

  it("has every group non-empty, in the documented order", () => {
    expect(GROUPS.map((g) => g.id)).toEqual(["seguimiento", "compras", "configuracion", "administracion"]);
    for (const g of GROUPS) expect(NAV_ITEMS.some((i) => i.group === g.id), g.id).toBe(true);
  });

  it("references only known roles, and administration requires admin", () => {
    for (const i of NAV_ITEMS) for (const r of i.roles) expect(KNOWN_ROLES).toContain(r);
    expect(NAV_ITEMS.find((i) => i.id === "administracion")?.roles).toEqual(["admin"]);
  });

  it("offers only permitted sections per role", () => {
    expect(itemsFor(["viewer"]).map((i) => i.id)).not.toContain("administracion");
    expect(itemsFor(["viewer", "buyer"]).map((i) => i.id)).not.toContain("administracion");
    expect(itemsFor(["viewer", "admin"]).map((i) => i.id)).toContain("administracion");
    expect(itemsFor([]).length).toBeGreaterThan(0);
  });

  it("groups visible items in order and omits empty groups", () => {
    const viewer = groupedItems(["viewer"]);
    expect(viewer.map((g) => g.id)).toEqual(["seguimiento", "compras", "configuracion"]);
    expect(groupedItems(["admin"]).map((g) => g.id)).toContain("administracion");
    for (const g of viewer) expect(g.items.length).toBeGreaterThan(0);
  });

  it("normalises text for accent- and case-insensitive search", () => {
    expect(normalizeText("Configuración")).toBe("configuracion");
    expect(normalizeText("PANEL")).toBe("panel");
  });

  it("marks the destination a page belongs to, and nothing for a lookalike address (023)", () => {
    expect(findItem("/panel")?.id).toBe("panel");
    expect(findItem("/panel/skus/SYN-001")?.id).toBe("panel");
    expect(findItem("/configuracion/demanda")?.id).toBe("configuracion");
    expect(findItem("/panel-x")).toBeUndefined();
    expect(findItem("/")).toBeUndefined();
  });

  it("gives every destination its own icon (023)", () => {
    expect(new Set(NAV_ITEMS.map((i) => i.icon)).size).toBe(NAV_ITEMS.length);
  });

  it("offers the rule audit tab to administrators only and names every tab in Spanish (023)", () => {
    expect(tabsFor("configuracion", ["viewer"]).map((x) => x.id)).toEqual(["compras", "stock-seguridad", "demanda", "prevision"]);
    expect(tabsFor("configuracion", ["admin"]).map((x) => x.id)).toContain("auditoria");
    expect(tabsFor("administracion", ["admin"]).map((x) => x.id)).toEqual(["estado", "alertas", "usuarios", "registro"]);
    for (const i of NAV_ITEMS) for (const x of i.tabs ?? []) expect(catalogue[x.labelKey], x.labelKey).toBeTruthy();
  });
});
