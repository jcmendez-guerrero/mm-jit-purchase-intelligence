import React from "react";
import { useTranslation } from "react-i18next";
import type { PageOf, RiskPageItem } from "../../api/client";
import { formatDate, formatNumber } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { DataTable, type Column } from "../../ui/DataTable";
import { SeverityRuler, type Severity, type SeverityCounts } from "../../ui/SeverityRuler";
import { StatusBadge } from "../../ui/StatusBadge";
import { statusInfo } from "../../ui/statusVocabulary";
import type { TableFilter, TableView } from "../../ui/useTableView";

export type RiskPage = PageOf<RiskPageItem> & { severities: SeverityCounts };
export const ALERT_SORTS = ["sku", "name", "severity", "available", "expiry"];

export function alertFilters(t: (key: string) => string): TableFilter[] {
  return [
    { param: "tipo", query: "type", label: t("dashboard.alerts.type"), options: [{ value: "stockout", label: t("dashboard.risk_stockout") }, { value: "expiry", label: t("dashboard.risk_expiry") }, { value: "data_quality", label: t("dashboard.risk_quality") }] },
    { param: "gravedad", query: "severity", label: t("dashboard.alerts.severity"), options: ["out_of_stock", "imminent", "below_reorder_point", "expired", "near"].map((value) => ({ value, label: t(`ui.severity.${value}`) })) },
  ];
}

const tone = (r: RiskPageItem) => statusInfo("risk", r.risk_type === "stockout" && r.severity ? r.severity : r.risk_type).tone;

interface Props {
  view: TableView<RiskPage>;
  onOpen: (sku: string) => void;
  /** Opens the products at risk. */
  action?: React.ReactNode;
  animate: boolean;
}

/** Replenishment alerts: the severities and the list come from one answer that follows every filter of the Panel, so they always agree (FR-026). */
export const AlertsCard: React.FC<Props> = ({ view, onOpen, action, animate }) => {
  const { t } = useTranslation();
  const columns: Column<RiskPageItem>[] = [
    { id: "sku", header: t("common.variant"), cell: (r) => r.sku || t("common.no_sku") },
    { id: "name", header: t("common.product"), cell: (r) => r.name ?? "—" },
    { id: "severity", header: t("dashboard.alerts.severity"), cell: (r) => <StatusBadge domain="risk" code={r.risk_type} {...(r.severity ? { label: t(`ui.severity.${r.severity}`) } : {})} /> },
    { id: "available", header: t("dashboard.alerts.available"), cell: (r) => (r.available === null ? "—" : formatNumber(r.available)), align: "end" },
    { id: "expiry", header: t("dashboard.alerts.expiry"), cell: (r) => (r.expiry_date ? formatDate(`${r.expiry_date}T12:00:00`) : "—") },
    { id: "why", header: t("proposals.explanation"), cell: (r) => String(t(r.explanation_key, r.params ?? {})) },
    {
      id: "actions",
      header: t("common.actions"),
      cell: (r) => (
        <Button variant="secondary" small disabled={!r.sku} onClick={() => onOpen(r.sku)}>
          {t("dashboard.risk_open")}
        </Button>
      ),
    },
  ];
  const chosen = view.values.gravedad as Severity | undefined;
  return (
    <Card as="div">
      <h3>{t("dashboard.risks")}</h3>
      {view.answer && <SeverityRuler label={t("dashboard.kpi.stockout")} counts={view.answer.severities} active={chosen ?? null} onSelect={(s) => view.setFilter("gravedad", s ?? "")} animate={animate} action={action} />}
      <DataTable id="alertas" ariaLabel={t("a11y.risk_table")} columns={columns} rows={view.answer?.items ?? []} rowKey={(r) => `${r.sku}-${r.explanation_key}-${JSON.stringify(r.params ?? {})}`} rowTone={tone} view={view} emptyTitle={t("dashboard.no_risks")} emptyHint="" />
    </Card>
  );
};
