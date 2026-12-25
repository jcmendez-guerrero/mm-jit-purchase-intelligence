import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ImportErrorItem, LocalLoadReviewItem, errorMessage } from "../../api/client";
import { formatDateTime } from "../../i18n/formatters";
import { DataTable, type Column } from "../../ui/DataTable";
import { EmptyState } from "../../ui/EmptyState";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { StatusBadge } from "../../ui/StatusBadge";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { BacktestView } from "./BacktestView";
import { PortfolioView } from "./PortfolioView";
import { QualitySummary } from "./QualitySummary";
import { SyncIssues } from "./SyncIssues";

interface Props {
  userRoles: string[];
  /** The local-only loader is available: also show the rows it could not express (source: loader). */
  showLocalReview?: boolean;
}

const loadImportErrors = async (): Promise<ImportErrorItem[]> => (await api.getImportErrors()).items || [];

export const QualityScreen: React.FC<Props> = ({ userRoles, showLocalReview = false }) => {
  const { t } = useTranslation();
  const screen = useScreenLoad(loadImportErrors);
  const [resolved, setResolved] = useState<number[]>([]);
  const items = (screen.data ?? []).filter((i) => !resolved.includes(i.id));
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [resolving, setResolving] = useState<{ item: ImportErrorItem; decision: "release" | "ignore" } | null>(null);

  const [localReview, setLocalReview] = useState<LocalLoadReviewItem[]>([]);

  const canResolve = userRoles.includes("buyer") || userRoles.includes("admin");

  useEffect(() => {
    if (!showLocalReview) {
      setLocalReview([]);
      return;
    }
    api
      .getLocalLoadReview()
      .then(setLocalReview)
      .catch(() => setLocalReview([]));
  }, [showLocalReview]);


  const handleResolve = async (id: number, decision: "release" | "ignore") => {
    try {
      setResolveError(null);
      await api.resolveImportError(id, decision);
      setResolved((prev) => [...prev, id]);
    } catch (err) {
      setResolveError(errorMessage(err, t("common.error")));
    }
  };

  const columns: Column<ImportErrorItem>[] = [
    { id: "id", header: "ID", cell: (i) => `#${i.id}`, sortValue: (i) => i.id },
    { id: "variant", header: t("common.variant"), cell: (i) => <strong>{i.sku ?? t("common.no_sku")}</strong>, sortValue: (i) => i.sku ?? "" },
    { id: "reason", header: t("quality.movement_reason"), cell: (i) => i.reason || "—", sortValue: (i) => i.reason },
    {
      id: "codes",
      header: t("quality.codes"),
      cell: (i) => (
        <span className="mmi-badges">
          {i.codes.map((code: string) => (
            <StatusBadge key={code} domain="quarantine" code={code} />
          ))}
        </span>
      ),
    },
    { id: "created", header: t("quality.created_at"), cell: (i) => formatDateTime(i.created_at), sortValue: (i) => i.created_at },
    ...(canResolve
      ? [
          {
            id: "actions",
            header: t("common.actions"),
            cell: (i: ImportErrorItem) => (
              <div className="mmi-actions">
                <Button small onClick={() => setResolving({ item: i, decision: "release" })}>
                  {t("quality.release")}
                </Button>
                <Button variant="secondary" small onClick={() => setResolving({ item: i, decision: "ignore" })}>
                  {t("quality.ignore")}
                </Button>
              </div>
            ),
          },
        ]
      : []),
  ];

  const blocked = renderScreenState(screen, { skeletonShape: "table", skeletonLines: 4 });
  if (blocked) {
    return (
      <Card aria-labelledby="quality-title">
        <h2 id="quality-title">{t("quality.title")}</h2>
        {blocked}
      </Card>
    );
  }

  return (
    <Card aria-labelledby="quality-title">
      <ConfirmDialog
        open={resolving !== null}
        tone={resolving?.decision === "ignore" ? "danger" : "default"}
        title={resolving?.decision === "ignore" ? t("quality.confirm.ignore.title") : t("quality.confirm.release.title")}
        objectLabel={resolving ? t("quality.confirm.object", { variant: (resolving.item.sku ?? t("common.no_sku")), id: resolving.item.id }) : ""}
        effect={resolving?.decision === "ignore" ? t("quality.confirm.ignore.effect") : t("quality.confirm.release.effect")}
        confirmLabel={resolving?.decision === "ignore" ? t("quality.ignore") : t("quality.release")}
        onCancel={() => setResolving(null)}
        onConfirm={() => {
          const r = resolving;
          setResolving(null);
          if (r) void handleResolve(r.item.id, r.decision);
        }}
      />
      <h2 id="quality-title">{t("quality.title")}</h2>
      <p className="mmi-muted">{t("quality.quarantine_heading")}</p>

      {resolveError && (
        <p role="alert" className="mmi-error">
          {resolveError}
        </p>
      )}
      {items.length === 0 && <EmptyState title={`✓ ${t("quality.quarantine_empty")}`} hint="" />}
      {items.length > 0 && <DataTable ariaLabel={t("quality.title")} columns={columns} rows={items} rowKey={(i) => i.id} rowTone={() => "warning"} />}
      {showLocalReview && localReview.length > 0 && (
        <>
          <h3>{t("quality.local_review_title")}</h3>
          <DataTable
            ariaLabel={t("quality.local_review_title")}
            columns={[
              { id: "kind", header: t("localLoad.review.kind"), cell: (r: LocalLoadReviewItem) => (r.kind ? t(`localLoad.kind.${r.kind}`) : "—") },
              { id: "row", header: t("localLoad.review.row"), cell: (r: LocalLoadReviewItem) => r.row, sortValue: (r: LocalLoadReviewItem) => r.row },
              { id: "code", header: t("localLoad.review.code"), cell: (r: LocalLoadReviewItem) => t(`localLoad.code.${r.code}`, { defaultValue: r.code }) },
              { id: "source", header: t("localLoad.review.source"), cell: (r: LocalLoadReviewItem) => t(`localLoad.source.${r.source ?? "loader"}`) },
            ]}
            rows={localReview}
            rowKey={(r) => `${r.kind}-${r.row}-${r.code}`}
            rowTone={() => "warning"}
          />
        </>
      )}
      <SyncIssues />
      <PortfolioView />
      <QualitySummary userRoles={userRoles} />
      <BacktestView userRoles={userRoles} />
    </Card>
  );
};
