import type { TFunction } from "i18next";
import type { CoveredOrder, ProposalLine, ProposalStatus } from "../../api/client";
import { formatDate } from "../../i18n/formatters";

/** Pure rules for what the signed-in user may do with a proposal; the server enforces them again. */
export function canEditLines(roles: string[], status: ProposalStatus): boolean {
  return roles.includes("buyer") && status === "draft";
}

export function canSubmit(roles: string[], status: ProposalStatus): boolean {
  return roles.includes("buyer") && status === "draft";
}

/** Buyers, approvers and admins may download an approved proposal; a viewer may not (the server refuses and audits it too). */
export const canDownload = (roles: string[]): boolean => ["buyer", "approver", "admin"].some((r) => roles.includes(r));

export function canExport(roles: string[], status: ProposalStatus): boolean {
  return (status === "approved" || status === "exported") && canDownload(roles);
}

/** The buyer records what was really ordered from a supplier once the proposal is approved. */
export function canConfirmOrder(roles: string[], status: ProposalStatus): boolean {
  return roles.includes("buyer") && (status === "approved" || status === "exported");
}

/** Only approvers decide; an admin role alone does not approve. */
export function canApprove(roles: string[], status: ProposalStatus): boolean {
  return roles.includes("approver") && status === "submitted";
}

/** Whole non-negative units only. */
/** Feature 022: the units customers asked for, kept apart from the calculated need (which already includes them). */
export function specialSplit(line: ProposalLine): { special: number; calculated: number; orders: number } | null {
  const special = line.special_order_qty ?? line.explanation.special_qty ?? 0;
  if (special <= 0) return null;
  return { special, calculated: Math.max(line.explanation.need - special, 0), orders: Math.max(line.explanation.special_orders?.length ?? 1, 1) };
}

/** "Pedido del 02/11/2026 · SYN-1: 2 uds.": what staff recognise, never the internal id. */
export const orderLabel = (t: TFunction, o: CoveredOrder, sku: string | null | undefined): string =>
  t("proposals.why.special_order", { order: [o.registered_at ? formatDate(new Date(o.registered_at)) : null, sku].filter(Boolean).join(" · "), qty: o.qty });

export function parseQty(raw: string): number | null {
  const text = raw.trim();
  if (!/^\d+$/.test(text)) return null;
  const n = Number(text);
  return Number.isSafeInteger(n) ? n : null;
}
