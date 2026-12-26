import React, { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type LinePage, type PageRequest, type ScenarioDetail, type ScenarioLine } from "../../api/client";
import { formatCurrencyEUR, formatDate, formatNumber, formatPercent } from "../../i18n/formatters";
import { Card } from "../../ui/Card";
import { DataTable } from "../../ui/DataTable";
import { useTableView } from "../../ui/useTableView";

/** What the scenario would order: the totals of each supplier's order, as the service adds them up, and all the lines in pages. */
export const ScenarioOrders: React.FC<{ detail: ScenarioDetail; supplierName: (id: string | null) => string }> = ({ detail, supplierName }) => {
  const { t } = useTranslation();
  const load = useCallback((q: PageRequest) => api.getPage<LinePage<ScenarioLine>>(`/scenarios/${encodeURIComponent(detail.id)}/lines`, q), [detail.id]);
  const [counts, setCounts] = useState<LinePage<ScenarioLine>["supplier_counts"]>([]);
  const view = useTableView<LinePage<ScenarioLine>>({
    id: "escenario",
    load,
    sorts: ["sku", "name", "qty", "unit_cost", "total"],
    filters: [{ param: "proveedor", query: "supplier_id", label: t("common.supplier"), options: counts.map((c) => ({ value: c.supplier_id, label: c.supplier_name ?? supplierName(c.supplier_id) })) }],
  });
  const answered = view.answer?.supplier_counts;
  if (answered && answered !== counts) setCounts(answered);
  const nothing = answered?.length === 0;
  const groups = detail.results.filter((r) => !answered || answered.some((c) => c.supplier_id === r.supplier_id));      // a supplier without lines gets no order

  return (
    <>
      <h4>{t("scenarios.groups")}</h4>
      {nothing && <p>{t("scenarios.groups_none")}</p>}
      <div className="mmi-cols">
        {groups.map((r) => {
          const name = r.supplier_name ?? supplierName(r.supplier_id);
          return (
            <Card key={r.supplier_id} aria-label={t("scenarios.group_title", { name })}>
              <h5>{name}</h5>
              <ul>
                {r.subtotal != null && <li>{t("scenarios.group.subtotal", { value: formatCurrencyEUR(r.subtotal) })}</li>}
                {r.delivery_charge != null && <li>{r.free_delivery ? t("scenarios.group.shipping_free") : t("scenarios.group.shipping", { value: formatCurrencyEUR(r.delivery_charge) })}</li>}
                {r.discount != null && Number(r.discount) > 0 && <li>{t("scenarios.group.discount", { value: formatCurrencyEUR(r.discount) })}</li>}
                <li><strong>{t("scenarios.group.total", { value: formatCurrencyEUR(r.order_total) })}</strong></li>
                <li>{r.expected_delivery ? t("scenarios.group.delivery", { value: formatDate(r.expected_delivery) }) : t("scenarios.group.delivery_unknown")}</li>
                <li>{r.budget_utilisation === null ? t("scenarios.group.utilisation_none") : t("scenarios.group.utilisation", { value: formatPercent(r.budget_utilisation) })}</li>
              </ul>
            </Card>
          );
        })}
      </div>
      {!nothing && (
        <>
          <h4>{t("scenarios.lines")}</h4>
          <DataTable
            id={view.id}
            ariaLabel={t("scenarios.lines")}
            view={view}
            rows={view.answer?.items ?? []}
            rowKey={(l) => `${l.supplier_id}:${l.sku ?? l.name}`}
            emptyHint=""
            columns={[
              { id: "sku", header: t("common.sku"), cell: (l) => <>{l.sku ?? t("common.no_sku")}{l.clinical_critical ? ` · ${t("scenarios.line.critical")}` : ""}</> },
              { id: "name", header: t("common.product"), cell: (l) => l.name ?? "—" },
              { id: "supplier", header: t("common.supplier"), cell: (l) => l.supplier_name ?? supplierName(l.supplier_id ?? null) },
              { id: "qty", header: t("scenarios.line.qty"), cell: (l) => formatNumber(l.qty), align: "end" },
              { id: "unit_cost", header: t("scenarios.line.unit_cost"), cell: (l) => formatCurrencyEUR(l.unit_cost), align: "end" },
              { id: "total", header: t("scenarios.line.total"), cell: (l) => formatCurrencyEUR(l.line_total), align: "end" },
            ]}
          />
        </>
      )}
    </>
  );
};
