import React from "react";
import { useTranslation } from "react-i18next";
import type { Indicator } from "../../api/client";
import { formatCurrencyEUR, formatDate, formatDateTime, formatNumber } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { FigureCard } from "../../ui/FigureCard";
import { HelpHint } from "../../ui/HelpHint";
import type { IconName } from "../../ui/icons/paths";

interface Props {
  indicator: Indicator;
  /** The date range the figure covers, when the screen has one. */
  period?: { from: string; to: string } | undefined;
  /** Opens the products behind the figure; offered when there is a figure, or when only the amount is hidden. */
  onDrill?: (() => void) | undefined;
  /** Asks for the figures again; offered when the figure could not be calculated. */
  onRetry?: (() => void) | undefined;
}

const DECIMALS: Record<Indicator["unit"], number> = { EUR: 2, days: 1, units: 0, count: 0, percent: 1 };
const ICONS: Record<Indicator["key"], IconName> = { stock_value: "costs", coverage_days: "sort", demand: "dashboard", forecast: "imports", stockout_risk: "warning", expiry_exposure: "error", capital_tied_up: "costs", purchasing_budget: "proposals", wape: "quality", bias: "scenarios" };
const day = (d: string) => formatDate(`${d}T12:00:00`);          // noon, so the local date never shifts

/** One indicator: the figure in es-ES, what it rests on, where and when it came from, and what it leaves out. Every state is told in words. */
export const IndicatorCard: React.FC<Props> = ({ indicator: i, period, onDrill, onRetry }) => {
  const { t } = useTranslation();
  const show = (value: string): string => (i.unit === "EUR" ? formatCurrencyEUR(value) : t(`dashboard.ind.${i.unit}`, { n: formatNumber(value, DECIMALS[i.unit]) }));
  const hasFigure = i.value !== null && (i.state === "ok" || i.state === "stale");
  const hidden = i.state === "hidden_by_role";
  const retry = i.state === "error" && onRetry !== undefined;
  const drill = (hasFigure || hidden) && onDrill !== undefined;
  const unsupported = (i.filters_unsupported ?? []).map((f) => t(f === "date" ? "dashboard.filter.days" : `dashboard.filter.${f}`)).join(", ");

  return (
    <FigureCard
      label={t(`dashboard.ind.title.${i.key}`)}
      icon={ICONS[i.key]}
      help={i.key === "coverage_days" && <HelpHint concept="coverage" />}
      value={hasFigure ? show(i.value as string) : hidden ? t("dashboard.kpi.hidden_by_role") : i.state === "no_data" ? t("dashboard.ind.state.no_data") : undefined}
      actions={(retry || drill) && (
        <>
          {retry && (
            <Button variant="secondary" small onClick={onRetry}>
              {t("ui.error.retry")}
            </Button>
          )}
          {drill && (                                                        // a role without cost access still lists the products, only the amounts are removed
            <Button variant="secondary" small onClick={onDrill}>
              {t("dashboard.drill.view")}
            </Button>
          )}
        </>
      )}
    >
      {i.state === "error" && <p role="alert">{t("dashboard.ind.state.error")}</p>}
      {i.state === "stale" && <p className="mmi-figure__note">{t("dashboard.ind.state.stale")}</p>}
      {!hidden && (
        <>
          <p className="mmi-figure__note">{t(i.basis)}</p>
          {period && <p className="mmi-figure__note">{t("dashboard.ind.period", { from: day(period.from), to: day(period.to) })}</p>}
          <p className="mmi-figure__note">
            {i.freshness.refreshed_at ? t("dashboard.ind.refreshed", { when: formatDateTime(i.freshness.refreshed_at) }) : t("dashboard.ind.refreshed_none")} · {t(`dashboard.ind.origin.${i.freshness.origin}`)}
          </p>
        </>
      )}
      {!hidden && i.state !== "error" && i.parts && i.parts.length > 0 && (       // also without a total: the parts are what explains why there is none
        <ul aria-label={t("dashboard.ind.parts")}>
          {i.parts.map((p, n) => (
            <li key={`${p.key}-${n}`}>
              {t(p.label_key)}: {p.value === null ? t("dashboard.ind.state.no_data") : show(p.value)}
              {p.period ? ` (${day(p.period.from)} – ${day(p.period.to)})` : ""}
            </li>
          ))}
        </ul>
      )}
      {!hidden && i.incomplete_count !== undefined && i.incomplete_count > 0 && <p className="mmi-figure__note">{t("dashboard.ind.incomplete", { n: i.incomplete_count })}</p>}
      {unsupported && <p className="mmi-figure__note">{t("dashboard.ind.unsupported", { filters: unsupported })}</p>}
      <details>
        <summary>{t("dashboard.ind.definition")}</summary>
        <p>{t(i.definition_key)}</p>
      </details>
    </FigureCard>
  );
};
