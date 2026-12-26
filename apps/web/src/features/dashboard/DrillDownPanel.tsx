import React, { useCallback, useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api, DashFilters, DrillRequest, DrillResponse, type PageInfo, type PageRequest } from "../../api/client";
import { formatCurrencyEUR, formatNumber } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { DataTable, type Column } from "../../ui/DataTable";
import { useTableView } from "../../ui/useTableView";
import { figureColumnKey } from "./dashboardModel";
import { DRILL_PARAM } from "./drillAddress";
import { ExportButton } from "./ExportButton";

interface Props {
  request: DrillRequest;
  title: string;
  onOpenProduct: (sku: string) => void;
  onClose: () => void;
  /** Roles that may see costs: they can export the products and order them by an amount. */
  canExport?: boolean | undefined;
  /** The date range of the screen, which travels with the export. */
  range?: Pick<DashFilters, "date_from" | "date_to"> | undefined;
  loadedAt?: string | null | undefined;
  onForbidden?: (() => void) | undefined;
}

type Row = DrillResponse["rows"][number];
type Answer = DrillResponse & { page_info: PageInfo };
/** The kinds whose figure is an amount of money: shown in euros, and removed by the server for a role without cost access. */
const MONEY_KINDS: readonly DrillRequest["kind"][] = ["inventory_value", "abc_xyz", "capital", "expiry_band"];

/** The products behind one dashboard figure (FR-007), complete and in pages. Each row opens the product detail. */
export const DrillDownPanel: React.FC<Props> = ({ request, title, onOpenProduct, onClose, canExport, range, loadedAt, onForbidden }) => {
  const { t } = useTranslation();
  const closeRef = useRef<HTMLButtonElement>(null);
  const key = JSON.stringify(request);
  const money = MONEY_KINDS.includes(request.kind);
  const hasFigure = request.kind !== "stockout_risk" && request.kind !== "expiry_risk";
  const load = useCallback((q: PageRequest) => api.getPage<Answer>("/dashboard/drilldown", { ...(JSON.parse(key) as DrillRequest), ...q }), [key]);
  const view = useTableView<Answer>({ id: DRILL_PARAM, load, prefixed: true, sorts: ["sku", "name", ...(hasFigure && (!money || canExport) ? ["figure"] : [])] });
  useEffect(() => closeRef.current?.focus(), [key]);

  const shown = (figure: string | null) => {
    if (figure === null) return "—";
    if (money) return formatCurrencyEUR(figure);
    return formatNumber(figure, request.kind === "coverage" ? 1 : request.kind === "forecast" ? 2 : 0);
  };

  const columns: Column<Row>[] = [
    { id: "sku", header: t("common.variant"), cell: (r) => r.sku ?? t("common.no_sku") },
    { id: "name", header: t("common.product"), cell: (r) => r.name ?? "—" },
    ...(hasFigure ? [{ id: "figure", header: t(figureColumnKey(request.kind)), cell: (r: Row) => shown(r.figure), align: "end" as const }] : []),
    {
      id: "actions",
      header: t("common.actions"),
      cell: (r) => (
        <Button variant="secondary" small disabled={!r.sku} onClick={() => r.sku && onOpenProduct(r.sku)} aria-label={`${t("dashboard.risk_open")} ${r.sku ?? t("common.no_sku")}`}>
          {t("dashboard.risk_open")}
        </Button>
      ),
    },
    {
      id: "page",
      header: t("dashboard.sku.link_header"),
      cell: (r) => r.sku && <Link className="mmi-button mmi-button--secondary mmi-button--small" to={`/panel/skus/${encodeURIComponent(r.sku)}`}>{t("dashboard.sku.open")}</Link>,
    },
  ];

  return (
    <Card as="aside" aria-label={title} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <h3>{title}</h3>
      <div className="mmi-cluster">
        <Button variant="secondary" small ref={closeRef} onClick={onClose}>
          {t("dashboard.drill.close")}
        </Button>
        {canExport && (
          <ExportButton
            view={{ kind: "drilldown", drill: { ...request, ...(view.sort ? { sort: view.sort.key as "sku" | "name" | "figure", order: view.sort.order } : {}) } }}
            filters={range ?? {}}
            loadedAt={loadedAt}
            onForbidden={onForbidden}
            label={t("dashboard.export.drill")}
          />
        )}
      </div>
      {view.answer?.sum != null && <p><strong>{t("dashboard.drill.total", { value: shown(view.answer.sum) })}</strong></p>}      {/* the sum of every row, not only this page or search: it equals the figure it came from */}
      <DataTable id={DRILL_PARAM} ariaLabel={title} columns={columns} rows={view.answer?.rows ?? []} rowKey={(r) => `${r.sku ?? ""}|${r.name ?? ""}|${r.figure ?? ""}`} view={view} emptyTitle={t("dashboard.drill.empty")} emptyHint="" />
    </Card>
  );
};
