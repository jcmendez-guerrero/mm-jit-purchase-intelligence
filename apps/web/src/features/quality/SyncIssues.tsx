import React from "react";
import { useTranslation } from "react-i18next";
import { api, type PageInfo, type PageRequest, type SyncIssueItem } from "../../api/client";
import { formatDateTime } from "../../i18n/formatters";
import { Card } from "../../ui/Card";
import { DataTable, type Column } from "../../ui/DataTable";
import { useTableView, type TableView } from "../../ui/useTableView";

const KINDS = ["warehouses", "products", "variants", "movements", "lots", "supplier_costs"] as const;
/** Two rejected movements can share every visible field, so the position tells rows apart. */
type Row = SyncIssueItem & { position: number };
interface Answer {
  items: SyncIssueItem[];
  page_info: PageInfo;
}
const load = (query: PageRequest) => api.getPage<Answer>("/data-quality/sync-issues", query);

export function useSyncIssues(): TableView<Answer> {
  const { t } = useTranslation();
  return useTableView<Answer>({
    id: "incidencias",
    load,
    prefixed: true,
    sorts: ["sku", "kind", "code", "first_seen", "last_seen"],
    filters: [{ param: "tipo", query: "kind", label: t("quality.sync_issues.kind"), options: KINDS.map((k) => ({ value: k, label: t(`quality.sync_issues.kinds.${k}`) })) }],
  });
}

/** Feature 022: catalogue and stock problems found while collecting from the ERP, by SKU only, a page at a time. */
export const SyncIssues: React.FC<{ view: TableView<Answer> }> = ({ view }) => {
  const { t } = useTranslation();
  const columns: Column<Row>[] = [
    { id: "sku", header: t("common.variant"), cell: (i) => <strong>{i.sku ?? t("quality.sync_issues.no_product")}</strong> },
    { id: "kind", header: t("quality.sync_issues.kind"), cell: (i) => t(`quality.sync_issues.kinds.${i.kind}`) },
    { id: "code", header: t("quality.sync_issues.code"), cell: (i) => t(`quality.sync_issues.codes.${i.code}`) },
    { id: "first_seen", header: t("quality.sync_issues.first_seen"), cell: (i) => formatDateTime(i.first_seen_at) },
    { id: "last_seen", header: t("quality.sync_issues.last_seen"), cell: (i) => formatDateTime(i.last_seen_at) },
  ];
  return (
    <Card aria-labelledby="sync-issues-title">
      <h3 id="sync-issues-title">{t("quality.sync_issues.title")}</h3>
      <DataTable
        id={view.id}
        ariaLabel={t("quality.sync_issues.title")}
        columns={columns}
        rows={(view.answer?.items ?? []).map((item, position) => ({ ...item, position }))}
        rowKey={(i) => i.position}
        rowTone={() => "warning"}
        view={view}
        emptyTitle={t("quality.sync_issues.empty")}
        emptyHint=""
      />
    </Card>
  );
};
