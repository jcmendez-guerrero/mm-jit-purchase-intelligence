import React, { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, SyncIssueItem } from "../../api/client";
import { formatDateTime } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { DataTable, type Column } from "../../ui/DataTable";
import { EmptyState } from "../../ui/EmptyState";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";

const PAGE = 50;
/** Two rejected movements can share every visible field, so the position tells rows apart. */
type Row = SyncIssueItem & { position: number };

/** Feature 022: catalogue and stock problems found while collecting from the ERP, by SKU only, a page at a time. */
export const SyncIssues: React.FC = () => {
  const { t } = useTranslation();
  const [pages, setPages] = useState(1);
  const load = useCallback(async () => {
    const parts = await Promise.all(Array.from({ length: pages }, (_, i) => api.getSyncIssues(PAGE, PAGE * i)));
    const items = parts.flatMap((p) => p.items).map((item, position) => ({ ...item, position }));
    return { total: parts[0]?.total ?? 0, items };
  }, [pages]);
  const screen = useScreenLoad(load);

  const columns: Column<Row>[] = [
    { id: "sku", header: t("common.variant"), cell: (i) => <strong>{i.sku ?? t("quality.sync_issues.no_product")}</strong>, sortValue: (i) => i.sku ?? "" },
    { id: "kind", header: t("quality.sync_issues.kind"), cell: (i) => t(`quality.sync_issues.kinds.${i.kind}`) },
    { id: "code", header: t("quality.sync_issues.code"), cell: (i) => t(`quality.sync_issues.codes.${i.code}`) },
    { id: "first", header: t("quality.sync_issues.first_seen"), cell: (i) => formatDateTime(i.first_seen_at), sortValue: (i) => i.first_seen_at },
    { id: "last", header: t("quality.sync_issues.last_seen"), cell: (i) => formatDateTime(i.last_seen_at), sortValue: (i) => i.last_seen_at },
  ];

  const blocked = renderScreenState(screen, { skeletonShape: "table", skeletonLines: 3 });
  const items = screen.data?.items ?? [];
  return (
    <section aria-labelledby="sync-issues-title">
      <h3 id="sync-issues-title">{t("quality.sync_issues.title")}</h3>
      {blocked}
      {!blocked && items.length === 0 && <EmptyState title={`✓ ${t("quality.sync_issues.empty")}`} hint="" />}
      {!blocked && items.length > 0 && (
        <DataTable
          ariaLabel={t("quality.sync_issues.title")}
          columns={columns}
          rows={items}
          rowKey={(i) => i.position}
          rowTone={() => "warning"}
        />
      )}
      {!blocked && (screen.data?.total ?? 0) > items.length && (
        <Button variant="secondary" small onClick={() => setPages((n) => n + 1)}>
          {t("quality.sync_issues.more")}
        </Button>
      )}
    </section>
  );
};
