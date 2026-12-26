import React, { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { api, type LocalLoadReviewItem, type PageOf, type PageRequest } from "../../api/client";
import { Card } from "../../ui/Card";
import { DataTable, type Column } from "../../ui/DataTable";
import { useTableView } from "../../ui/useTableView";
import { REVIEW_CODES } from "./localLoadModel";

/** The rows of the local files that could not be loaded, a page at a time: in Carga local and in Calidad. A new `round` reads the list again from its first page. */
export const LocalReview: React.FC<{ title: string; round?: number }> = ({ title, round = 0 }) => {
  const { t } = useTranslation();
  const load = useCallback((query: PageRequest) => api.getPage<PageOf<LocalLoadReviewItem>>("/local-load/review", query), [round]);
  const view = useTableView<PageOf<LocalLoadReviewItem>>({
    id: "carga",
    load,
    prefixed: true,
    sorts: ["reason"],
    filters: [{ param: "motivo", query: "reason", label: t("localLoad.review.code"), options: REVIEW_CODES.map((c) => ({ value: c, label: t(`localLoad.code.${c}`) })) }],
  });
  const columns: Column<LocalLoadReviewItem>[] = [
    { id: "kind", header: t("localLoad.review.kind"), cell: (r) => (r.kind ? t(`localLoad.kind.${r.kind}`) : "—") },
    { id: "row", header: t("localLoad.review.row"), cell: (r) => r.row, align: "end" },
    { id: "reason", header: t("localLoad.review.code"), cell: (r) => t(`localLoad.code.${r.code}`, { defaultValue: r.code }) },
    { id: "source", header: t("localLoad.review.source"), cell: (r) => t(`localLoad.source.${r.source ?? "loader"}`) },
  ];
  return (
    <Card as="div">
      <h3>{title}</h3>
      <DataTable id={view.id} ariaLabel={title} columns={columns} rows={view.answer?.items ?? []} rowKey={(r) => `${r.kind}-${r.row}-${r.code}`} rowTone={() => "warning"} view={view} emptyTitle={t("localLoad.review.empty")} emptyHint="" />
    </Card>
  );
};
