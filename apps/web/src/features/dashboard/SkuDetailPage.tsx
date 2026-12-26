import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { api, ApiError, DashboardSku, type DashTrend, errorMessage } from "../../api/client";
import { formatCurrencyEUR, formatDate, formatNumber } from "../../i18n/formatters";
import { Card } from "../../ui/Card";
import { DataTable } from "../../ui/DataTable";
import { FigureCard } from "../../ui/FigureCard";
import { PageHeader } from "../../ui/PageHeader";
import { ScreenState } from "../../ui/ScreenState";
import { daysBefore } from "./dashboardModel";
import { DemandChart } from "./DemandChart";
import { Unavailable } from "./Unavailable";

const HISTORY_DAYS = 1094;                                          // the service answers 1,096 days at most, today included; one is left for a request sent at midnight

/** One product on a page with its own address (/panel/skus/:sku): stock, coverage, demand, forecast, supplier and expiry lots. SKU only; cost appears only when the response carries it. */
export const SkuDetailPage: React.FC = () => {
  const { t } = useTranslation();
  const { sku = "" } = useParams();
  const [d, setD] = useState<DashboardSku | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [trend, setTrend] = useState<DashTrend | "error" | null>(null);
  const [missing, setMissing] = useState(false);

  const loadTrend = useCallback(() => {
    let live = true;
    setTrend(null);
    api.getSkuDemand(sku, daysBefore(HISTORY_DAYS)).then((x) => live && setTrend(x), () => live && setTrend("error"));
    return () => {
      live = false;
    };
  }, [sku]);
  const load = useCallback(() => {
    let live = true;
    setD(null);
    setError(null);
    setMissing(false);
    api
      .getDashboardSku(sku)
      .then((x) => live && setD(x))
      .catch((err) => live && (err instanceof ApiError && err.status === 404 ? setMissing(true) : setError(errorMessage(err, t("common.error")))));
    return () => {
      live = false;
    };
  }, [sku, t]);

  useEffect(load, [load]);
  useEffect(loadTrend, [loadTrend]);

  const back = (
    <Link className="mmi-button mmi-button--secondary mmi-button--small" to="/panel">
      {t("dashboard.sku.back")}
    </Link>
  );

  const header = <PageHeader trail={[t("nav.group.seguimiento"), <Link key="panel" to="/panel">{t("nav.dashboard")}</Link>]} title={t("dashboard.sku.title", { sku })} {...(d?.name ? { description: d.name } : {})} />;

  if (missing) {
    return (
      <section>
        {header}
        <p role="status">{t("dashboard.sku.not_found", { sku })}</p>
        {back}
      </section>
    );
  }

  const lots = [...(d?.expiry_lots ?? [])].sort((a, b) => (a.expiry_date ?? "9999").localeCompare(b.expiry_date ?? "9999"));      // what expires first, first

  return (
    <section>
      {header}
      {back}
      {error && <ScreenState state="error" errorHint={error} onRetry={load} />}
      {!d && !error && <ScreenState state="loading" skeletonLines={4} />}
      {d && (
        <>
          {d.origin === "local_export" && <p role="note">{t("shell.palette.local")}</p>}
          <div className="mmi-figures">
            <FigureCard label={t("dashboard.sku.stock_label")} icon="imports" value={d.is_infinite_stock ? t("dashboard.sku.unlimited") : d.stock.on_hand === null ? undefined : t("dashboard.ind.units", { n: formatNumber(d.stock.on_hand) })}>
              {!d.is_infinite_stock && d.stock.on_hand === null && <p className="mmi-figure__note">{t("dashboard.sku.stock_none")}</p>}
            </FigureCard>
            <FigureCard label={t("dashboard.ind.title.coverage_days")} icon="sort" value={d.coverage ? t("dashboard.ind.days", { n: formatNumber(d.coverage.days, 1) }) : undefined}>
              <p className="mmi-figure__note">{d.coverage ? t("dashboard.sku.hint.coverage", { basis: t(`dashboard.sku.basis.${d.coverage.basis}`) }) : t("dashboard.sku.coverage_none")}</p>
            </FigureCard>
            <FigureCard label={t("dashboard.ind.title.demand")} icon="dashboard" value={t("dashboard.ind.units", { n: formatNumber(d.demand.units) })}>
              <p className="mmi-figure__note">{t("dashboard.sku.hint.demand", { days: d.demand.days })}</p>
            </FigureCard>
            <FigureCard label={t("dashboard.ind.title.forecast")} icon="scenarios" value={d.forecast ? t("dashboard.ind.units", { n: formatNumber(d.forecast.daily_mean, 2) }) : undefined}>
              <p className="mmi-figure__note">{d.forecast ? t("dashboard.sku.hint.forecast", { days: d.forecast.days }) : t("dashboard.sku.forecast_none")}</p>
            </FigureCard>
          </div>
          <div className="mmi-cols">
            <Card as="div">
              {trend === null && <ScreenState state="loading" skeletonLines={6} />}
              {trend === "error" && <Unavailable onRetry={loadTrend} />}
              {trend !== null && trend !== "error" && <DemandChart trend={trend} local={d.origin === "local_export"} />}
            </Card>
            <Card as="article" aria-label={t("dashboard.sku.diagnosis")}>
              <h3>{t("dashboard.sku.diagnosis")}</h3>
              {d.states.length === 0 ? (
                <p>{t("dashboard.sku.no_states")}</p>
              ) : (
                <ul>
                  {d.states.map((s) => (
                    <li key={s}>{t(`dashboard.sku.state.${s}`)}</li>
                  ))}
                </ul>
              )}
              {d.is_infinite_stock && <p>{t("dashboard.sku.stock_unlimited")}</p>}
              <p>{d.supplier ? t("dashboard.sku.supplier", { name: d.supplier.name ?? t("common.supplier_unnamed") }) : t("dashboard.sku.supplier_none")}</p>
              {d.cost && d.cost.value !== null && (
                <p>{t("dashboard.sku.cost", { value: formatCurrencyEUR(d.cost.value), unit: d.cost.unit_cost === null ? "" : formatCurrencyEUR(d.cost.unit_cost) })}</p>
              )}
            </Card>
          </div>
          <Card as="div">
            <h3>{t("dashboard.sku.lots")}</h3>
            {d.expiry_lots.length === 0 ? (
              <p>{t("dashboard.sku.lots_none")}</p>
            ) : (
              <DataTable id="lotes"
                ariaLabel={t("dashboard.sku.lots")}
                rows={lots}
                rowKey={(l) => l.batch}
                hideToolbar
                columns={[
                  { id: "batch", header: t("dashboard.sku.col.batch"), cell: (l) => l.batch, sortValue: (l) => l.batch },
                  { id: "quantity", header: t("dashboard.sku.col.quantity"), cell: (l) => formatNumber(l.quantity), sortValue: (l) => l.quantity, align: "end" },
                  { id: "expiry", header: t("dashboard.sku.col.expiry"), cell: (l) => (l.expiry_date ? formatDate(l.expiry_date) : ""), sortValue: (l) => l.expiry_date ?? "" },
                  { id: "band", header: t("dashboard.sku.col.band"), cell: (l) => t(`dashboard.sku.band.${l.band}`) },
                ]}
              />
            )}
          </Card>
        </>
      )}
    </section>
  );
};
