import React from "react";
import { useTranslation } from "react-i18next";
import type { DashOverview } from "../../api/client";
import { formatCurrencyEUR } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { FigureCard } from "../../ui/FigureCard";
import { Unavailable } from "./Unavailable";

interface Props {
  spend: DashOverview["spend"];
  onRetry: () => void;
  onOpenSupplier: (id: string) => void;
}

/** The week's proposed spend against its budget. The bar only places the amounts the service sent; no sum or percentage is worked out here. */
export const SpendCard: React.FC<Props> = ({ spend, onRetry, onOpenSupplier }) => {
  const { t } = useTranslation();
  const d = spend.ok ? spend.data : undefined;
  const label = t("dashboard.kpi.spend");
  if (!d) return <FigureCard label={label} icon="proposals">{spend.error === "hidden_by_role" ? <p className="mmi-figure__note">{t("dashboard.kpi.hidden_by_role")}</p> : <Unavailable onRetry={onRetry} />}</FigureCard>;
  if (d.proposal_id === null) return <FigureCard label={label} icon="proposals"><p className="mmi-figure__note">{t("dashboard.kpi.spend_none")}</p></FigureCard>;
  return (
    <FigureCard
      label={label}
      icon="proposals"
      value={formatCurrencyEUR(d.total)}
      progress={d.budget !== null && Number(d.budget) > 0 ? { ratio: Number(d.total) / Number(d.budget), text: t("dashboard.kpi.spend_budget", { value: formatCurrencyEUR(d.budget) }) } : undefined}
    >
      <p className="mmi-figure__note">{t("dashboard.kpi.spend_week", { week: d.week, status: t(`proposals.status.${d.status}`, { defaultValue: String(d.status) }) })}</p>
      {d.over_budget && <p role="note">{t("dashboard.kpi.spend_over")}</p>}
      {d.by_supplier.length > 0 && (
        <ul className="mmi-figure__note" aria-label={t("dashboard.supplier.spend_list")}>
          {d.by_supplier.map((b) => (
            <li key={b.supplier_id}>
              {b.supplier_name ?? t("common.supplier_unnamed")}: {formatCurrencyEUR(b.total)}{" "}
              <Button variant="secondary" small onClick={() => onOpenSupplier(b.supplier_id)} aria-label={`${t("dashboard.supplier.view")} ${b.supplier_name ?? t("common.supplier_unnamed")}`}>
                {t("dashboard.supplier.view")}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </FigureCard>
  );
};
