import type { IconName } from "../ui/icons/paths";

/**
 * Route table and navigation registry (contracts/ui-contracts.md §1, data-model.md).
 * Single source for the navigation rail, the quick-jump palette and the route table.
 * `roles` only decides what is offered; the backend remains the authority on permissions.
 */

export type GroupId = "seguimiento" | "compras" | "configuracion" | "administracion";

/** A section of a screen with its own address, /<screen>/<tab> (feature 023). Shown in the order of the list. */
export interface TabDef {
  id: string;
  labelKey: string;
  /** Empty means every role that may open the screen. */
  roles: string[];
}

export interface NavItem {
  id: string;
  path: string;
  labelKey: string;
  descriptionKey: string;
  group: GroupId;
  icon: IconName;
  /** Empty means any office role (viewer, buyer, approver, admin); a shop-only user sees only items that name "shop". */
  roles: string[];
  order: number;
  /** Offered only when the application reports this optional capability (for example the local-only loader). */
  feature?: string;
  tabs?: TabDef[];
  /** The figures come from the ERP: the shell explains when they are missing, partial or old (feature 023). */
  erpData?: boolean;
}

export interface NavGroup {
  id: GroupId;
  labelKey: string;
}

export const GROUPS: NavGroup[] = [
  { id: "seguimiento", labelKey: "nav.group.seguimiento" },
  { id: "compras", labelKey: "nav.group.compras" },
  { id: "configuracion", labelKey: "nav.group.configuracion" },
  { id: "administracion", labelKey: "nav.group.administracion" },
];

export const DEFAULT_PATH = "/panel";

export const NAV_ITEMS: NavItem[] = [
  { id: "panel", path: "/panel", labelKey: "nav.dashboard", descriptionKey: "nav.desc.dashboard", group: "seguimiento", icon: "dashboard", roles: [], order: 1, erpData: true },
  { id: "calidad", path: "/calidad", labelKey: "nav.quality", descriptionKey: "nav.desc.quality", group: "seguimiento", icon: "quality", roles: [], order: 2, erpData: true },
  { id: "propuestas", path: "/propuestas", labelKey: "nav.proposals", descriptionKey: "nav.desc.proposals", group: "compras", icon: "proposals", roles: [], order: 1, erpData: true },
  { id: "escenarios", path: "/escenarios", labelKey: "nav.scenarios", descriptionKey: "nav.desc.scenarios", group: "compras", icon: "scenarios", roles: [], order: 2, erpData: true },
  { id: "costes", path: "/costes", labelKey: "nav.costs", descriptionKey: "nav.desc.costs", group: "compras", icon: "costs", roles: [], order: 3, erpData: true },
  { id: "proveedores", path: "/proveedores", labelKey: "nav.suppliers", descriptionKey: "nav.desc.suppliers", group: "configuracion", icon: "suppliers", roles: [], order: 1, erpData: true },
  { id: "importaciones", path: "/importaciones", labelKey: "nav.imports", descriptionKey: "nav.desc.imports", group: "configuracion", icon: "imports", roles: [], order: 2 },
  { id: "configuracion", path: "/configuracion", labelKey: "nav.config", descriptionKey: "nav.desc.config", group: "configuracion", icon: "config", roles: [], order: 3,
    tabs: [
      { id: "compras", labelKey: "policies.section.purchasing", roles: [] },
      { id: "stock-seguridad", labelKey: "policies.section.safety", roles: [] },
      { id: "demanda", labelKey: "policies.section.demand", roles: [] },
      { id: "prevision", labelKey: "policies.section.forecast", roles: [] },
      { id: "auditoria", labelKey: "policies.section.audit", roles: ["admin"] },
    ] },
  { id: "carga-local", path: "/carga-local", labelKey: "nav.localLoad", descriptionKey: "nav.desc.localLoad", group: "configuracion", icon: "local-load", roles: ["buyer", "admin"], order: 4, feature: "localLoad" },
  { id: "pedidos", path: "/pedidos", labelKey: "nav.orders", descriptionKey: "nav.desc.orders", group: "compras", icon: "orders", roles: ["shop", "buyer", "admin"], order: 4 },
  { id: "administracion", path: "/administracion", labelKey: "nav.admin", descriptionKey: "nav.desc.admin", group: "administracion", icon: "admin", roles: ["admin"], order: 1,
    tabs: [
      { id: "estado", labelKey: "admin.tab.status", roles: [] },
      { id: "alertas", labelKey: "admin.tab.alerts", roles: [] },
      { id: "usuarios", labelKey: "admin.tab.users", roles: [] },
      { id: "registro", labelKey: "admin.tab.audit", roles: [] },
    ] },
];

const OFFICE_ROLES = ["viewer", "buyer", "approver", "admin"];

/** A shop-only user (feature 022) has no office role; a user with no role at all still gets the office screens, as before. */
function isShopOnly(roles: readonly string[]): boolean {
  return roles.includes("shop") && !roles.some((r) => OFFICE_ROLES.includes(r));
}

export function canSee(item: NavItem, roles: readonly string[], features: readonly string[] = []): boolean {
  if (item.feature !== undefined && !features.includes(item.feature)) return false;
  if (item.roles.length === 0) return !isShopOnly(roles);
  return item.roles.some((r) => roles.includes(r));
}

export function homePath(roles: readonly string[]): string {
  return isShopOnly(roles) ? "/pedidos" : DEFAULT_PATH;
}

export function itemsFor(roles: readonly string[], features: readonly string[] = []): NavItem[] {
  return NAV_ITEMS.filter((i) => canSee(i, roles, features));
}

export function groupedItems(roles: readonly string[], features: readonly string[] = []): Array<NavGroup & { items: NavItem[] }> {
  const visible = itemsFor(roles, features);
  return GROUPS.map((g) => ({ ...g, items: visible.filter((i) => i.group === g.id).sort((a, b) => a.order - b.order) })).filter((g) => g.items.length > 0);
}

/** The destination an address belongs to: its own path or a page below it (a product, a tab). */
export function findItem(pathname: string): NavItem | undefined {
  return NAV_ITEMS.find((i) => pathname === i.path || pathname.startsWith(`${i.path}/`));
}

export function tabsFor(itemId: string, roles: readonly string[]): TabDef[] {
  return (NAV_ITEMS.find((i) => i.id === itemId)?.tabs ?? []).filter((tab) => tab.roles.length === 0 || tab.roles.some((r) => roles.includes(r)));
}

/** Lower-case and strip accents so "configuracion" finds "Configuración". */
export function normalizeText(text: string): string {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
}
