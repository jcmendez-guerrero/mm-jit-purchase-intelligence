import React, { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { api, errorMessage, type LocalLoadDifference, type PageOf, type PageRequest } from "../../api/client";
import { formatPlain } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { DataTable, type Column } from "../../ui/DataTable";
import { useActionNotice } from "../../ui/NoticeProvider";
import { useTableView } from "../../ui/useTableView";
import { DIFFERENCE_FIELDS } from "./localLoadModel";

/** Values edited in the application that the file would change: a person keeps one of the two. A new `round` reads the list again from its first page. */
export const Differences: React.FC<{ round: number }> = ({ round }) => {
  const { t } = useTranslation();
  const [notice, setNotice] = useActionNotice();
  const load = useCallback((query: PageRequest) => api.getPage<PageOf<LocalLoadDifference>>("/local-load/differences", query), [round]);
  const view = useTableView<PageOf<LocalLoadDifference>>({
    id: "carga-diferencias",
    load,
    prefixed: true,
    sorts: ["sku", "reason"],
    filters: [{ param: "motivo", query: "reason", label: t("localLoad.diff.field"), options: DIFFERENCE_FIELDS.map((f) => ({ value: f, label: t(`localLoad.field.${f}`) })) }],
  });

  const decide = async (id: string, decision: "accept" | "ignore") => {
    try {
      await api.decideLocalLoadDifference(id, decision);
      view.refresh();
    } catch (err) {
      setNotice(errorMessage(err, t("common.error")), "error");
    }
  };

  const columns: Column<LocalLoadDifference>[] = [
    { id: "sku", header: t("common.sku"), cell: (d) => <strong>{d.sku}</strong> },
    { id: "reason", header: t("localLoad.diff.field"), cell: (d) => t(`localLoad.field.${d.field}`, { defaultValue: d.field }) },
    { id: "app", header: t("localLoad.diff.app"), cell: (d) => formatPlain(d.app_value), align: "end" },
    { id: "file", header: t("localLoad.diff.file"), cell: (d) => formatPlain(d.file_value), align: "end" },
    {
      id: "actions", header: t("common.actions"),
      cell: (d) => d.status === "open" ? (
        <div className="mmi-actions">
          <Button small variant="secondary" onClick={() => void decide(d.id, "accept")}>{t("localLoad.diff.accept")}</Button>
          <Button small variant="quiet" onClick={() => void decide(d.id, "ignore")}>{t("localLoad.diff.ignore")}</Button>
        </div>
      ) : t(`localLoad.diff.status.${d.status}`),
    },
  ];
  return (
    <Card as="div">
      <h3>{t("localLoad.differences")}</h3>
      {notice && <p role="status" className="mmi-notice">{notice}</p>}
      <DataTable id={view.id} ariaLabel={t("localLoad.differences")} columns={columns} rows={view.answer?.items ?? []} rowKey={(d) => d.id} view={view} emptyTitle={t("localLoad.differences_empty")} emptyHint="" />
    </Card>
  );
};
