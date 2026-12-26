import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type AuditQuery, type AuditRow, type AuditVerify, errorMessage, type PageOf, type PageRequest } from "../../api/client";
import { formatDateTime } from "../../i18n/formatters";
import { useActionNotice } from "../../ui/NoticeProvider";
import { Button } from "../../ui/Button";
import { Card as Panel } from "../../ui/Card";
import { DataTable } from "../../ui/DataTable";
import { useTableView } from "../../ui/useTableView";

const load = (query: PageRequest) => api.getPage<PageOf<AuditRow>>("/admin/audit", query);
const PERSON = ["persona"];                                 // a staff user id: personal data, never in the address

/** Admin audit viewer: filter, verify the hash chain and export. Rows hold identifiers, codes and times only. */
export const AuditScreen: React.FC = () => {
  const { t } = useTranslation();
  const [verify, setVerify] = useState<AuditVerify | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [, setNotice] = useActionNotice();
  const view = useTableView<PageOf<AuditRow>>({
    id: "registro",
    load,
    search: false,
    sorts: ["time"],
    inMemory: PERSON,
    filters: [
      { param: "persona", query: "actor", label: t("admin.audit.actor") },
      { param: "accion", query: "action", label: t("admin.audit.action") },
      { param: "resultado", query: "outcome", label: t("admin.audit.outcome"), options: (["allowed", "refused"] as const).map((o) => ({ value: o, label: t(`admin.audit.outcome.${o}`) })) },
      { param: "desde", query: "from", label: t("admin.audit.from"), type: "date" },
      { param: "hasta", query: "to", label: t("admin.audit.to"), type: "date" },
    ],
  });

  const doVerify = async () => {
    setError(null);
    try {
      setVerify(await api.verifyAudit());
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };

  const doExport = async () => {
    setError(null);
    try {
      const { blob, truncated } = await api.exportAudit(Object.fromEntries(view.filters.map((f) => [f.query, view.values[f.param] ?? ""])) as AuditQuery);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "auditoria.csv";
      a.click();
      URL.revokeObjectURL(url);
      setNotice(truncated ? t("admin.audit.export_truncated") : t("admin.audit.export_done"));
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };

  return (
    <Panel aria-label={t("admin.audit.title")}>
      <h3 id="audit-title">{t("admin.audit.title")}</h3>
      <p className="mmi-muted mmi-text-sm">{t("admin.audit.subtitle")}</p>
      <div className="mmi-actions">
        <Button variant="secondary" onClick={() => void doVerify()}>{t("admin.audit.verify")}</Button>
        <Button variant="secondary" onClick={() => void doExport()}>{t("admin.audit.export")}</Button>
      </div>
      {error && <p className="mmi-error" role="alert">{error}</p>}
      {verify && <p role={verify.ok ? "status" : "alert"}>{verify.ok ? t("admin.audit.verify_ok", { count: verify.checked }) : t("admin.audit.verify_broken", { id: String(verify.first_broken_id) })}</p>}
      <DataTable
        id={view.id}
        ariaLabel={t("admin.audit.title")}
        rows={view.answer?.items ?? []}
        rowKey={(r) => r.id}
        view={view}
        emptyTitle={t("admin.audit.empty")}
        columns={[
          { id: "time", header: t("admin.audit.when"), cell: (r) => formatDateTime(r.ts) },
          { id: "actor", header: t("admin.audit.actor"), cell: (r) => r.actor },
          { id: "action", header: t("admin.audit.action"), cell: (r) => t(`admin.audit.action.${r.action}`, { defaultValue: r.action }) },
          { id: "entity", header: t("admin.audit.entity"), cell: (r) => `${r.entity} ${r.entity_id}` },
          { id: "outcome", header: t("admin.audit.outcome"), cell: (r) => t(`admin.audit.outcome.${r.outcome}`) },
          { id: "reason", header: t("admin.audit.reason"), cell: (r) => (r.reason_code ? t(`errors.${r.reason_code}`, { defaultValue: r.reason_code }) : "—") },
        ]}
      />
    </Panel>
  );
};
