import React from "react";
import { useTranslation } from "react-i18next";
import type { DashTrend } from "../../api/client";
import { formatDate, formatNumber } from "../../i18n/formatters";
import { forecastStats, trendPoints, trendStats } from "./dashboardModel";
import { TimeSeriesChart } from "./charts/TimeSeriesChart";

interface Props {
  trend: DashTrend;
  updating?: boolean;
  /** The product was loaded from a local file: its sales are not the ERP's. */
  local?: boolean;
  onDay?: ((day: string) => void) | undefined;
}

/** Real demand and its forecast, for the Panel and for one product. */
export const DemandChart: React.FC<Props> = ({ trend, updating, local = false, onDay }) => {
  const { t } = useTranslation();
  const stats = trendStats(trend.series);
  const forecast = forecastStats(trend.estimated);
  const basis = trend.estimated_basis;
  return (
    <>
      {stats === null && forecast === null ? (
        <>
          <h3>{t("dashboard.chart.trend")}</h3>
          <p>{t("dashboard.chart.trend_empty")}</p>
        </>
      ) : (
        <TimeSeriesChart
          title={t("dashboard.chart.trend")}
          summary={(stats === null ? t("dashboard.chart.trend_empty") : t("dashboard.chart.trend_summary", { total: formatNumber(stats.total), days: formatNumber(stats.days), max: formatNumber(stats.max), day: formatDate(stats.maxDay) })) +
            (forecast ? ` ${t("dashboard.chart.forecast_summary", { days: forecast.days, mean: formatNumber(forecast.mean, 1), upper: formatNumber(forecast.upper, 1) })}` : "")}
          points={trendPoints(trend)}
          until={trend.to}
          mode="mean"
          format={(v, exact) => formatNumber(v, exact ? 0 : 1)}
          name={t(local ? "dashboard.chart.legend_local" : "dashboard.chart.legend_actual")}
          column={t("dashboard.chart.col.actual")}
          {...(updating ? { updating } : {})}
          onDay={onDay}
        />
      )}
      <p className="mmi-muted">{t(local ? "dashboard.chart.trend_note_local" : "dashboard.chart.trend_note")}</p>
      {forecast && basis && basis.variants > 1 && <p className="mmi-muted">{t("dashboard.chart.forecast_basis", { variants: basis.variants })}</p>}
      {forecast && basis && basis.seed_assisted > 0 && <p role="note">{t("dashboard.chart.forecast_seeded", { n: basis.seed_assisted })}</p>}
      {!forecast && <p className="mmi-muted">{t(basis?.reason === "company_wide_only" ? "dashboard.chart.forecast_company_wide" : basis?.reason === "range_in_past" ? "dashboard.chart.forecast_range_past" : "dashboard.chart.forecast_none")}</p>}
    </>
  );
};
