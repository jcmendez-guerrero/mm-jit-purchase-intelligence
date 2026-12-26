import type { TFunction } from "i18next";
import React from "react";
import { useTranslation } from "react-i18next";
import { api, AUDIT_SCOPES, type PageRequest, type PolicyAuditPage } from "../../api/client";
import { formatCurrencyEUR, formatDate, formatDateTime, formatNumber, formatPercent, formatPlain } from "../../i18n/formatters";
import { DataTable } from "../../ui/DataTable";
import { useTableView } from "../../ui/useTableView";

/** A short "field: value" list of the values an audit event holds; empty values and the scope bookkeeping are left out. */
const HIDDEN = new Set(["scope", "key", "scope_key", "valid_from"]);
/** Codes with their own Spanish names, by field. */
const CODES: Record<string, string> = { mode: "safety.mode", field: "safety.field", reason_code: "demand.reason", status: "policies.audit.status", period: "policies.audit.period" };
const shown = (field: string, x: unknown, t: TFunction): string => {
  if (typeof x === "boolean") return t(x ? "suppliers.override.yes" : "suppliers.override.no");
  const text = String(x);
  if (CODES[field]) return t(`${CODES[field]}.${text}`, { defaultValue: text });
  if (field === "amount") return formatCurrencyEUR(text);
  if (field === "service_level") return formatPercent(text, 2, 0);
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return formatDate(`${text}T12:00:00`);
  return field !== "sku" && /^-?\d+(\.\d+)?$/.test(text) ? formatPlain(text) : text;
};
const summary = (v: unknown, name: (field: string) => string, t: TFunction): string => {
  if (v === null || typeof v !== "object") return "—";
  const parts = Object.entries(v as Record<string, unknown>).filter(([k, x]) => !HIDDEN.has(k) && x !== null && x !== undefined && x !== "").map(([k, x]) => `${name(k)}: ${shown(k, x, t)}`);
  return parts.length === 0 ? "—" : parts.join(", ");
};
const load = (query: PageRequest) => api.getPage<PolicyAuditPage>("/policy-audit", query);

/** Who changed which rule, and who was refused, newest first. Admin only; the gateway never sends free-text detail. */
export const PolicyAudit: React.FC = () => {
  const { t } = useTranslation();
  const view = useTableView<PolicyAuditPage>({
    id: "auditoria",
    load,
    search: false,
    sorts: [],
    filters: [
      { param: "ambito", query: "scope", label: t("policies.audit.scope"), options: AUDIT_SCOPES.map((s) => ({ value: s, label: t(`policies.audit.scope.${s}`) })) },
      { param: "resultado", query: "outcome", label: t("policies.audit.outcome"), options: (["accepted", "refused"] as const).map((o) => ({ value: o, label: t(`policies.audit.${o}`) })) },
      { param: "desde", query: "from", label: t("policies.audit.from"), type: "date" },
      { param: "hasta", query: "to", label: t("policies.audit.to"), type: "date" },
    ],
  });
  const data = view.answer;
  const sources = (names: string[]) => names.map((s) => t(`policies.audit.source.${s}`, { defaultValue: s })).join(", ");
  const field = (k: string) => t(`policies.f.${k}`, { defaultValue: k });
  const openable = data ? data.reachable * data.page_info.page_size : 0;

  return (
    <>
      <h3>{t("policies.audit.title")}</h3>
      <p className="mmi-muted">{t("policies.audit.help")}</p>
      {data && data.unavailable.length > 0 && <p role="alert">{t("policies.audit.unavailable", { sources: sources(data.unavailable) })}</p>}
      {data && data.page_info.total > openable ? (
        <p role="status">{t("policies.audit.beyond", { total: formatNumber(data.page_info.total), shown: formatNumber(openable) })}</p>
      ) : (
        data && data.truncated.length > 0 && <p role="status">{t("policies.audit.truncated", { sources: sources(data.truncated) })}</p>
      )}
      <DataTable
        id={view.id}
        ariaLabel={t("policies.audit.title")}
        rows={data?.items ?? []}
        rowKey={(i) => `${i.at}|${i.action}|${i.entity_id ?? ""}|${i.actor}`}
        view={view}
        lastPage={data?.reachable}
        emptyTitle={t("policies.audit.empty")}
        columns={[
          { id: "time", header: t("policies.audit.at"), cell: (i) => formatDateTime(i.at) },
          { id: "actor", header: t("policies.audit.actor"), cell: (i) => i.actor },
          { id: "action", header: t("policies.audit.action"), cell: (i) => t(`policies.audit.action.${i.action}`, { defaultValue: i.action }) },
          { id: "target", header: t("policies.audit.target"), cell: (i) => i.entity_id ?? "—" },
          { id: "before", header: t("policies.audit.before"), cell: (i) => summary(i.before, field, t) },
          { id: "after", header: t("policies.audit.after"), cell: (i) => summary(i.after, field, t) },
          { id: "outcome", header: t("policies.audit.outcome"), cell: (i) => (i.outcome === "refused" ? `${t("policies.audit.refused")}${i.reason_code ? ` (${t(`policies.audit.reason.${i.reason_code}`, { defaultValue: i.reason_code })})` : ""}` : t("policies.audit.accepted")) },
        ]}
      />
    </>
  );
};
