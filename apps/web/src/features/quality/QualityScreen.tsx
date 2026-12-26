import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { AddressNotice } from "../../ui/AddressNotice";
import { api, ImportErrorItem, errorMessage, type PageOf, type PageRequest } from "../../api/client";
import { formatDateTime, formatNumber } from "../../i18n/formatters";
import { DataTable, type Column } from "../../ui/DataTable";
import { FigureCard } from "../../ui/FigureCard";
import { renderScreenState } from "../../ui/ScreenState";
import { useTableView } from "../../ui/useTableView";
import { StatusBadge } from "../../ui/StatusBadge";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { LocalReview } from "../localload/LocalReview";
import { BacktestView } from "./BacktestView";
import { PORTFOLIO_PARAMS, PortfolioView, unresolvedPortfolio } from "./PortfolioView";
import { QualitySummary } from "./QualitySummary";
import { SyncIssues, useSyncIssues } from "./SyncIssues";

interface Props {
  userRoles: string[];
  /** The local-only loader is available: also show the rows it could not express (source: loader). */
  showLocalReview?: boolean;
}

/** The movement reasons the ERP documents. A movement with any other reason is found by its order or its SKU. */
const REASONS = [
  "purchase_receipt", "sale_shipment", "adjustment_positive", "adjustment_negative", "transfer_out", "transfer_in", "production_consumption", "production_output",
  "return_customer", "return_supplier", "damage", "theft", "expiry", "count_adjustment", "initial_stock",
] as const;
const KNOWN = ["errores.", "incidencias.", "carga.", ...PORTFOLIO_PARAMS];
const loadErrors = (query: PageRequest) => api.getPage<PageOf<ImportErrorItem>>("/data-quality/import-errors", query);

export const QualityScreen: React.FC<Props> = ({ userRoles, showLocalReview = false }) => {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const reasonLabel = (code: string) => t(`quality.reason.${code}`, { defaultValue: code || "—" });
  const errors = useTableView<PageOf<ImportErrorItem>>({
    id: "errores",
    load: loadErrors,
    prefixed: true,
    sorts: ["sku", "reason", "quantity", "created"],
    filters: [{ param: "motivo", query: "reason", label: t("quality.movement_reason"), options: REASONS.map((c) => ({ value: c, label: reasonLabel(c) })) }],
  });
  const issues = useSyncIssues();
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [resolving, setResolving] = useState<{ item: ImportErrorItem; decision: "release" | "ignore" } | null>(null);

  const canResolve = userRoles.includes("buyer") || userRoles.includes("admin");

  const handleResolve = async (id: number, decision: "release" | "ignore") => {
    try {
      setResolveError(null);
      await api.resolveImportError(id, decision);
      errors.refresh();
    } catch (err) {
      setResolveError(errorMessage(err, t("common.error")));
    }
  };

  const columns: Column<ImportErrorItem>[] = [
    { id: "sku", header: t("common.variant"), cell: (i) => <strong>{i.sku ?? t("common.no_sku")}</strong> },
    { id: "reason", header: t("quality.movement_reason"), cell: (i) => reasonLabel(i.reason) },
    { id: "quantity", header: t("common.quantity"), cell: (i) => formatNumber(i.quantity), align: "end" },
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
    { id: "created", header: t("quality.created_at"), cell: (i) => formatDateTime(i.created_at) },
    ...(canResolve
      ? [
          {
            id: "actions",
            header: t("common.actions"),
            cell: (i: ImportErrorItem) => (
              <div className="mmi-actions">
                <Button variant="secondary" small onClick={() => setResolving({ item: i, decision: "release" })}>
                  {t("quality.release")}
                </Button>
                <Button variant="quiet" small onClick={() => setResolving({ item: i, decision: "ignore" })}>
                  {t("quality.ignore")}
                </Button>
              </div>
            ),
          },
        ]
      : []),
  ];

  // Only the first load stands in for the screen; later ones show their state inside the table.
  const blocked = renderScreenState(
    { state: errors.answer || errors.state === "ready" ? "loaded" : errors.state, error: errors.error, retry: async () => errors.refresh() },
    { skeletonShape: "table", skeletonLines: 4 },
  );
  if (blocked) {
    return (
      <Card aria-labelledby="quality-title">
        <h2 id="quality-title">{t("quality.title")}</h2>
        {blocked}
      </Card>
    );
  }

  return (
    <section aria-labelledby="quality-title">
      <ConfirmDialog
        open={resolving !== null}
        tone={resolving?.decision === "ignore" ? "danger" : "default"}
        title={resolving?.decision === "ignore" ? t("quality.confirm.ignore.title") : t("quality.confirm.release.title")}
        objectLabel={resolving ? t("quality.confirm.object", { variant: resolving.item.sku ?? t("common.no_sku"), date: formatDateTime(resolving.item.created_at) }) : ""}
        effect={resolving?.decision === "ignore" ? t("quality.confirm.ignore.effect") : t("quality.confirm.release.effect")}
        confirmLabel={resolving?.decision === "ignore" ? t("quality.ignore") : t("quality.release")}
        onCancel={() => setResolving(null)}
        onConfirm={() => {
          const r = resolving;
          setResolving(null);
          if (r) void handleResolve(r.item.id, r.decision);
        }}
      />
      <h2 id="quality-title" className="mmi-visually-hidden">{t("quality.title")}</h2>
      <AddressNotice known={KNOWN} unresolved={unresolvedPortfolio(params)} />
      <div className="mmi-figures">
        <FigureCard label={t("quality.figure.quarantine")} icon="warning" value={errors.info ? formatNumber(errors.info.total_all) : "—"}>
          <p className="mmi-figure__note">{t("quality.figure.quarantine_note")}</p>
        </FigureCard>
        <FigureCard label={t("quality.figure.issues")} icon="quality" value={issues.info ? formatNumber(issues.info.total_all) : "—"}>
          <p className="mmi-figure__note">{t("quality.figure.issues_note")}</p>
        </FigureCard>
      </div>

      <Card as="div">
        <h3>{t("quality.quarantine_heading")}</h3>
        {resolveError && (
          <p role="alert" className="mmi-error">
            {resolveError}
          </p>
        )}
        <DataTable id={errors.id} ariaLabel={t("quality.title")} columns={columns} rows={errors.answer?.items ?? []} rowKey={(i) => i.id} rowTone={() => "warning"} view={errors} emptyTitle={t("quality.quarantine_empty")} emptyHint="" />
      </Card>
      {showLocalReview && <LocalReview title={t("quality.local_review_title")} />}
      <SyncIssues view={issues} />
      <PortfolioView />
      <QualitySummary userRoles={userRoles} />
      <BacktestView userRoles={userRoles} />
    </section>
  );
};
