import type { TFunction } from "i18next";
import type {
  SpecialOrder,
  SpecialOrderRequest,
  StockFigure,
} from "../../api/client";
import { formatDate } from "../../i18n/formatters";

/** Feature 022: one line being typed in the order form. Either a catalogue SKU or, for a product not in the catalogue, a short name. */
export interface DraftLine {
  sku: string | null;
  name: string | null;
  description: string;
  qty: string;
  /** Read when the product is picked; undefined while it loads, null when it cannot be read. */
  stock?: StockFigure | null;
}

export const PAGE_SIZE = 50; // orders in one answer of the list
export const DESCRIPTION_MAX = 120;
export const ORDER_ROLES = ["shop", "buyer", "admin"];
export const LINE_STATES = [
  "pending_link",
  "pending",
  "in_proposal",
  "ordered",
  "received",
  "handed_over",
  "cancelled",
] as const;

export const emptyLine = (): DraftLine => ({
  sku: null,
  name: null,
  description: "",
  qty: "1",
});
export const canRegister = (roles: string[]): boolean =>
  ORDER_ROLES.some((r) => roles.includes(r));

export const day = (iso: string) =>
  formatDate(new Date(iso.length === 10 ? `${iso}T12:00:00` : iso));

/** "disponibles 4 a 09/11/2026", or that the figure cannot be read now. */
export const stockText = (t: TFunction, stock: StockFigure | null): string =>
  stock
    ? t("orders.stock", {
        available: stock.available,
        date: stock.as_of ? day(stock.as_of) : "—",
      })
    : t("orders.stock_unknown");

/** What the employee reads after registering: in the draft already, waiting for the next proposal, or waiting for a SKU. */
export const registeredKey = (o: SpecialOrder): string =>
  o.lines.some((l) => l.state === "pending_link")
    ? "orders.registered_link"
    : o.lines.some((l) => l.state === "pending")
      ? "orders.registered_next"
      : "orders.registered";

/** The customer's name, or why there is none to show. */
export const customerText = (
  t: TFunction,
  o: { customer_name: string | null; customer_state: string },
): string =>
  o.customer_name ??
  t(
    o.customer_state === "blocked" || o.customer_state === "deleted"
      ? "orders.detail.blocked"
      : "orders.customer.none",
  );

/** The i18n key of the first problem in a line, or null when it can be sent. */
export function lineError(line: DraftLine): string | null {
  if (!/^\d{1,6}$/.test(line.qty.trim()) || Number(line.qty) < 1)
    return "orders.error.qty";
  if (line.sku) return null;
  const d = line.description.trim();
  if (!d) return "orders.error.product";
  if (d.length > DESCRIPTION_MAX) return "orders.error.description_long";
  return null;
}

/** The request body, or the index of the first invalid line. */
export function toRequest(
  lines: DraftLine[],
  dateNeeded: string,
): SpecialOrderRequest | { invalid: number } {
  const bad = lines.findIndex((l) => lineError(l) !== null);
  if (bad >= 0) return { invalid: bad };
  return {
    lines: lines.map((l) =>
      l.sku
        ? { sku: l.sku, qty: Number(l.qty) }
        : { description: l.description.trim(), qty: Number(l.qty) },
    ),
    ...(dateNeeded ? { date_needed: dateNeeded } : {}),
  };
}
