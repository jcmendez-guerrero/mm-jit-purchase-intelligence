import React, { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { api, type PageInfo, type PageRequest, type SeedQuarantineRow } from "../../api/client";
import { formatNumber } from "../../i18n/formatters";
import { DataTable } from "../../ui/DataTable";
import { useTableView } from "../../ui/useTableView";
import { QUARANTINE_REASONS } from "./importsModel";

interface Answer {
  rows: SeedQuarantineRow[];
  page_info: PageInfo;
}

/** Every row of the file that was set aside, a page at a time. `round` changes with each validation. */
export const QuarantineTable: React.FC<{ datasetId: string; round: unknown }> = ({ datasetId, round }) => {
  const { t } = useTranslation();
  const load = useCallback((query: PageRequest) => api.getPage<Answer>(`/imports/${datasetId}/quarantine`, query), [datasetId, round]);
  const reason = (key: string) => t(`errors.${key}`, { defaultValue: key });
  const view = useTableView<Answer>({
    id: "cuarentena",
    load,
    sorts: ["row", "reason"],
    filters: [{ param: "motivo", query: "reason", label: t("imports.quarantine_reason"), options: QUARANTINE_REASONS.map((k) => ({ value: k, label: reason(k) })) }],
  });
  return (
    <DataTable
      id={view.id}
      ariaLabel={t("imports.quarantine")}
      columns={[
        { id: "row", header: t("imports.quarantine_row"), cell: (r: SeedQuarantineRow) => formatNumber(r.row_no), align: "end" },
        { id: "reason", header: t("imports.quarantine_reason"), cell: (r: SeedQuarantineRow) => reason(r.reason_key) },
      ]}
      rows={view.answer?.rows ?? []}
      rowKey={(r) => `${r.row_no}-${r.reason_key}`}
      view={view}
      emptyTitle={t("imports.quarantine_none")}
      emptyHint=""
    />
  );
};
