import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api, DashOverview, DrillRequest, type IndicatorKey, type PageRequest } from "../../api/client";
import { formatDate, formatNumber, formatPercent } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { DataTable } from "../../ui/DataTable";
import { EmptyState } from "../../ui/EmptyState";
import { FilterBar, type FilterChip } from "../../ui/FilterBar";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { useTableView } from "../../ui/useTableView";
import { ALERT_SORTS, alertFilters, AlertsCard, type RiskPage } from "./AlertsCard";
import { AbcXyzMatrix } from "./charts/AbcXyzMatrix";
import { ChartsSection } from "./charts/ChartsSection";
import { ageInDays, DEFAULT_DAYS, noFilterMatches, periodFor } from "./dashboardModel";
import { DemandChart } from "./DemandChart";
import { DRILL_PARAM, drillTitleParams, parseDrill, writeDrill, type Drill } from "./drillAddress";
import { DrillDownPanel } from "./DrillDownPanel";
import { canExportDashboard, ExportButton } from "./ExportButton";
import { IndicatorCard } from "./IndicatorCard";
import { ProductDetail } from "./ProductDetail";
import { SpendCard } from "./SpendCard";
import { SupplierPanel } from "./SupplierPanel";
import { TrustBanner } from "./TrustBanner";
import { Unavailable } from "./Unavailable";
import { PARAM, useDashboardFilters } from "./useDashboardFilters";
import { useNewerDataNotice } from "./useNewerDataNotice";

interface Props {
  selectedWarehouse?: number | undefined;
  onSelectWarehouse?: ((id: number | undefined) => void) | undefined;
  /** The open product detail, kept in the address (?producto=) so a link or the back button returns to it (feature 012). */
  selectedProduct?: string | null | undefined;
  onSelectProduct?: ((sku: string | null) => void) | undefined;
  /** The signed-in user's roles: only those that may see costs are offered the export. */
  userRoles?: string[] | undefined;
}

const DRILL_OF: Partial<Record<IndicatorKey, Drill["kind"]>> = { stock_value: "inventory_value", coverage_days: "coverage", stockout_risk: "stockout_risk", expiry_exposure: "expiry_risk", demand: "demand", forecast: "forecast", capital_tied_up: "capital" };
const METRICS = ["wape", "bias", "stockout_rate"] as const;
type AccuracyRow = [string, Record<string, string>];

// The ruler grows once, the first time the dashboard is shown in this page view; refetches and filters never replay it.
let rulerPlayed = false;

export const DashboardScreen: React.FC<Props> = ({ selectedWarehouse, onSelectWarehouse, selectedProduct, onSelectProduct, userRoles }) => {
  const { t } = useTranslation();
  const [warehouse, setWarehouse] = useState<number | undefined>(selectedWarehouse);
  useEffect(() => setWarehouse(selectedWarehouse), [selectedWarehouse]); // the address (?almacen=) is the source of truth
  const { filters, ignored, set: setFilters, clear: clearAddressFilters } = useDashboardFilters();            // the address carries every filter but the warehouse (App owns that one)
  const category = filters.category ?? "";
  const family = filters.family ?? "";
  const supplier = filters.supplier ?? "";
  const setCategory = (v: string) => setFilters({ category: (v || undefined) as typeof filters.category });
  const setFamily = (v: string) => setFilters({ family: v || undefined });
  const setSupplier = (v: string) => setFilters({ supplier: v || undefined });
  const [params, setParams] = useSearchParams();
  const [supplierOpen, setSupplierOpen] = useState<string | null>(null);
  const [detailLocal, setDetailLocal] = useState<string | null>(null);
  const detail = selectedProduct !== undefined ? selectedProduct : detailLocal;
  const setDetail = onSelectProduct ?? setDetailLocal;
  const [animateRuler] = useState(() => !rulerPlayed);
  useEffect(() => {
    rulerPlayed = true;
  }, []);
  const exportRole = canExportDashboard(userRoles);
  const [forbidden, setForbidden] = useState(false);                  // the server refused an export: the role lost cost access while the screen was open
  const [chartsVersion, setChartsVersion] = useState(0);
  const scopeFilters = { warehouse_id: warehouse, category: category || undefined, family: family || undefined, supplier_id: supplier || undefined, date_from: filters.from, date_to: filters.to };
  const scope = { warehouse_id: warehouse, category: category || undefined, family: family || undefined, supplier_id: supplier || undefined };
  const rawDrill = params.get(DRILL_PARAM);
  const drill = parseDrill(rawDrill);
  const drillRequest: DrillRequest | null = drill && { ...drill, ...scope, ...(drill.kind === "demand" ? { date_from: filters.from, date_to: filters.to } : {}) };
  const setDrill = (next: Drill | null) => {
    if (next) {
      setDetailLocal(null);
      setSupplierOpen(null);
    }
    setParams((prev) => writeDrill(prev, next));
  };
  const openSupplier = (id: string) => {
    setDetailLocal(null);
    setParams((prev) => {
      const next = writeDrill(prev, null);
      next.delete("producto");
      return next;
    });
    setSupplierOpen(id);
  };

  const scopeKey = JSON.stringify(scope);
  const loadAlerts = useCallback((q: PageRequest) => api.getPage<RiskPage>("/dashboard/risk/page", { ...(JSON.parse(scopeKey) as typeof scope), ...q }), [scopeKey]);
  const filterChoices = useMemo(() => alertFilters(t), [t]);
  const alerts = useTableView<RiskPage>({ id: "alertas", load: loadAlerts, sorts: ALERT_SORTS, filters: filterChoices });

  const loadOverview = useCallback(
    (): Promise<DashOverview> => api.getDashboardOverview({ warehouse_id: warehouse, category: category || undefined, family: family || undefined, supplier_id: supplier || undefined, ...(filters.from || filters.to ? { date_from: filters.from, date_to: filters.to } : { days: DEFAULT_DAYS }) }),
    [warehouse, category, family, filters.from, filters.to, supplier],
  );
  const screen = useScreenLoad(loadOverview);
  const data = screen.state === "loaded" ? screen.data : null;           // a failed load shows its error, never the figures of an older scope
  const load = screen.retry;

  // A well-formed value that is not among the current options (a supplier or category that no longer exists) is not guessed at: it is dropped from the address and reported.
  const [droppedUnknown, setDroppedUnknown] = useState<string[]>([]);
  useEffect(() => {
    if (!data) return;
    const names: string[] = [];
    const o = data.options.ok ? data.options.data : undefined;                   // a list that failed to load proves nothing about a value
    const known = data.suppliers.ok ? data.suppliers.data : undefined;
    const patch: Partial<typeof filters> = {};
    if (o && o.categories.length > 0 && category && !o.categories.some((c) => c.id === category)) {
      patch.category = undefined;
      names.push(PARAM.category);
    }
    if (o && o.family_available && (o.families ?? []).length > 0 && family && !(o.families ?? []).some((f) => f.id === family)) {
      patch.family = undefined;
      names.push(PARAM.family);
    }
    if (known && known.length > 0 && supplier && !known.some((s) => s.id === supplier)) {
      patch.supplier = undefined;
      names.push(PARAM.supplier);
    }
    if (o && o.warehouses.length > 0 && warehouse !== undefined && !o.warehouses.some((w) => w.id === warehouse)) {
      names.push(PARAM.warehouse);
      setWarehouse(undefined);
      onSelectWarehouse?.(undefined);
    }
    if (names.length === 0) return;
    if (Object.keys(patch).length > 0) setFilters(patch);
    setDroppedUnknown((prev) => [...new Set([...prev, ...names])]);
  // runs when a response arrives, with the values that request used
  }, [data]);
  const trust = useNewerDataNotice(data);                 // asks, once a minute, whether newer data exists; the figures change only when the user accepts
  const moneyHidden = (data?.indicators ?? []).some((i) => i.state === "hidden_by_role");                       // the server says this role no longer sees costs
  const canExport = exportRole && !forbidden && !moneyHidden;
  const roleLost = () => {                                                                                      // no stale copy of a cost figure stays on screen
    setForbidden(true);
    setDrill(null);
    setChartsVersion((v) => v + 1);
    void load();
  };

  const pickWarehouse = (v: string) => {
    const id = v === "all" ? undefined : parseInt(v, 10);
    setWarehouse(id);
    onSelectWarehouse?.(id);
  };

  const s = data?.summary.ok ? data.summary.data : undefined;
  const trendData = data?.trend.ok ? data.trend.data : undefined;
  const opts = data?.options.ok ? data.options.data : undefined;
  const cells = data?.abc_xyz.ok ? (data.abc_xyz.data?.cells ?? []) : [];
  const indicators = data?.indicators ?? [];
  const period = periodFor(filters.from, filters.to);
  const hasStale = indicators.some((i) => i.freshness.state === "stale");

  const ignoredNames = [...ignored, ...droppedUnknown, ...(rawDrill !== null && !drill ? [DRILL_PARAM] : [])];

  const chips: FilterChip[] = [];
  const nameOf = (label: string, value: string) => `${t(label)}: ${value}`;
  if (warehouse !== undefined) chips.push({ key: "warehouse", name: t("dashboard.filter.warehouse"), label: nameOf("dashboard.filter.warehouse", opts?.warehouses.find((w) => w.id === warehouse)?.name ?? t("dashboard.filter.unnamed")), onRemove: () => pickWarehouse("all") });
  if (category) chips.push({ key: "category", name: t("dashboard.filter.category"), label: nameOf("dashboard.filter.category", t(`dashboard.category.${category}`)), onRemove: () => setCategory("") });
  if (family) chips.push({ key: "family", name: t("dashboard.filter.family"), label: nameOf("dashboard.filter.family", family), onRemove: () => setFamily("") });
  if (supplier) chips.push({ key: "supplier", name: t("dashboard.filter.supplier"), label: nameOf("dashboard.filter.supplier", (data?.suppliers.ok ? data.suppliers.data?.find((x) => x.id === supplier)?.name : undefined) ?? t("common.supplier_unnamed")), onRemove: () => setSupplier("") });
  if (filters.from) chips.push({ key: "from", name: t("dashboard.filter.from"), label: nameOf("dashboard.filter.from", formatDate(`${filters.from}T12:00:00`)), onRemove: () => setFilters({ from: undefined }) });
  if (filters.to) chips.push({ key: "to", name: t("dashboard.filter.to"), label: nameOf("dashboard.filter.to", formatDate(`${filters.to}T12:00:00`)), onRemove: () => setFilters({ to: undefined }) });
  const clearFilters = () => {
    setDroppedUnknown([]);
    setWarehouse(undefined);
    clearAddressFilters();                                  // the warehouse too: a second write of the address in the same moment would undo this one
  };

  if (screen.state === "refused") return renderScreenState(screen);     // no access: no filters, no figures

  return (
    <section aria-labelledby="dashboard-title">
      <div className="mmi-dashboard-intro">
        <h2 id="dashboard-title">{t("dashboard.title")}</h2>
        <p className="mmi-muted">{t("dashboard.subtitle")}</p>
        <p className="mmi-muted">
          {t("dashboard.ind.period", { from: formatDate(`${period.from}T12:00:00`), to: formatDate(`${period.to}T12:00:00`) })}
          {s && ` · ${t("dashboard.freshness", { day: formatDate(s.day) })}`}
          {s && hasStale ? ` · ${t("dashboard.stale", { days: ageInDays(s.day) })}` : ""}
        </p>
      </div>

      <FilterBar chips={chips} onClear={clearFilters}>
        <div className="mmi-filterbar__field">
          <label htmlFor="f-warehouse">{t("dashboard.filter.warehouse")}</label>
          <select id="f-warehouse" value={warehouse === undefined ? "all" : String(warehouse)} onChange={(e) => pickWarehouse(e.target.value)}>
            <option value="all">{t("common.all_warehouses")}</option>
            {(opts?.warehouses ?? []).map((w) => (
              <option key={w.id} value={String(w.id)}>
                {w.name}
              </option>
            ))}
          </select>
        </div>
        <div className="mmi-filterbar__field">
          <label htmlFor="f-category">{t("dashboard.filter.category")}</label>
          <select id="f-category" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">{t("dashboard.filter.all_categories")}</option>
            {(opts?.categories ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {t(`dashboard.category.${c.id}`)}
              </option>
            ))}
          </select>
        </div>
        {opts?.family_available && (
          <div className="mmi-filterbar__field">
            <label htmlFor="f-family">{t("dashboard.filter.family")}</label>
            <select id="f-family" value={family} onChange={(e) => setFamily(e.target.value)}>
              <option value="">{t("dashboard.filter.all_families")}</option>
              {(opts.families ?? []).map((fam) => (
                <option key={fam.id} value={fam.id}>
                  {fam.id}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="mmi-filterbar__field">
          <label htmlFor="f-supplier">{t("dashboard.filter.supplier")}</label>
          <select id="f-supplier" value={supplier} onChange={(e) => setSupplier(e.target.value)}>
            <option value="">{t("dashboard.filter.all_suppliers")}</option>
            {(data?.suppliers.ok ? (data.suppliers.data ?? []) : []).map((sp) => (
              <option key={sp.id} value={sp.id}>
                {sp.name}
              </option>
            ))}
          </select>
        </div>
        {supplier && (
          <Button variant="secondary" small onClick={() => openSupplier(supplier)}>
            {t("dashboard.supplier.view")}
          </Button>
        )}
        <div className="mmi-filterbar__field">
          <label htmlFor="f-from">{t("dashboard.filter.from")}</label>
          <input id="f-from" type="date" value={period.from} max={period.to} onChange={(e) => setFilters({ from: e.target.value || undefined })} />
        </div>
        <div className="mmi-filterbar__field">
          <label htmlFor="f-to">{t("dashboard.filter.to")}</label>
          <input id="f-to" type="date" value={period.to} min={period.from} onChange={(e) => setFilters({ to: e.target.value || undefined })} />
        </div>
      </FilterBar>
      <TrustBanner freshness={trust.freshness} newer={trust.newer} onRefresh={() => void load()} />
      {forbidden && <p className="mmi-banner" role="alert">{t("dashboard.export.role_lost")}</p>}
      {ignoredNames.length > 0 && <p role="note">{t("dashboard.filter.ignored", { names: ignoredNames.join(", ") })}</p>}
      {warehouse !== undefined && <p role="note">{t("dashboard.warehouse_informational")}</p>}
      {opts && !opts.family_available && <p className="mmi-muted">{t("dashboard.family_pending")}</p>}
      {renderScreenState(screen, { skeletonShape: "dashboard", skeletonLines: 5 })}

      {data && (
        <>
          {noFilterMatches(indicators, chips.length) && (
            <EmptyState title={t("dashboard.filter.no_match_title")} hint={t("dashboard.filter.no_match_hint")} actionLabel={t("dashboard.filter.no_match_action")} onAction={clearFilters} />
          )}
          {canExport && <div className="mmi-mb-4"><ExportButton view={{ kind: "cards" }} filters={scopeFilters} loadedAt={trust.loadedAt} onForbidden={roleLost} label={t("dashboard.export.cards")} /></div>}
          <div className="mmi-figures">
            {indicators.map((i) => {
              const kind = DRILL_OF[i.key];
              return <IndicatorCard key={i.key} indicator={i} period={period} onRetry={() => void load()} onDrill={kind && s ? () => setDrill({ kind }) : undefined} />;
            })}
          </div>
          {s && s.valued_with_estimate > 0 && <p className="mmi-muted">{t("dashboard.kpi.value_estimated", { n: s.valued_with_estimate })}</p>}

          <div className="mmi-cols" aria-busy={screen.updating}>
            <Card as="div">{trendData ? <DemandChart key={JSON.stringify(scopeFilters)} trend={trendData} updating={screen.updating} onDay={(day) => setDrill({ kind: "trend_day", day })} /> : <Unavailable onRetry={() => void load()} />}</Card>
            <Card as="div">
              <h3>{t("dashboard.chart.abc")}</h3>
              {!data.abc_xyz.ok ? (
                <Unavailable onRetry={() => void load()} />
              ) : cells.length === 0 ? (
                <p>{t("dashboard.chart.abc_empty")}</p>
              ) : (
                <>
                  <p className="mmi-muted">{t("dashboard.chart.abc_summary", { n: formatNumber(cells.reduce((n, c) => n + c.variant_count, 0)), cells: cells.length })}</p>
                  <AbcXyzMatrix cells={cells} onOpen={(abc, xyz) => setDrill({ kind: "abc_xyz", abc, xyz })} />
                </>
              )}
            </Card>
          </div>

          <div className="mmi-cols" aria-busy={screen.updating}>
            <AlertsCard
              view={alerts}
              onOpen={setDetail}
              animate={animateRuler}
              action={
                <Button variant="secondary" small onClick={() => setDrill({ kind: "stockout_risk" })}>
                  {t("dashboard.drill.view")}
                </Button>
              }
            />
            <SpendCard spend={data.spend} onRetry={() => void load()} onOpenSupplier={openSupplier} />
          </div>

          <ChartsSection filters={scopeFilters} canExport={canExport} loadedAt={trust.loadedAt} onForbidden={roleLost} version={chartsVersion} onDrillBand={(band) => setDrill({ kind: "expiry_band", band })} />

          <Card as="div">
            <h3>{t("dashboard.accuracy")}</h3>
            {!data.accuracy.ok || !data.accuracy.data ? (
              <Unavailable onRetry={() => void load()} />
            ) : Object.keys(data.accuracy.data.metrics).length === 0 ? (
              <p>{t("dashboard.accuracy_none")}</p>
            ) : (
              <DataTable id="precision"
                ariaLabel={t("dashboard.accuracy")}
                rows={Object.entries(data.accuracy.data.metrics)}
                rowKey={([group]) => group}
                hideToolbar
                columns={[
                  { id: "group", header: t("dashboard.chart.col.group"), cell: ([group]) => (group === "all" ? t("dashboard.accuracy.all") : t("dashboard.accuracy.group", { g: group })), sortValue: ([group]) => group },
                  ...METRICS.map((m) => ({
                    id: m,
                    header: t(`dashboard.accuracy.${m}`),
                    cell: (row: AccuracyRow) => (row[1][m] === undefined ? t("dashboard.accuracy.na") : formatPercent(row[1][m], 1)),
                    sortValue: (row: AccuracyRow) => (row[1][m] === undefined ? null : Number(row[1][m])),
                    align: "end" as const,
                  })),
                ]}
              />
            )}
            <p className="mmi-muted">{t("dashboard.accuracy_note")}</p>
          </Card>
        </>
      )}
      {drillRequest && drill && (
        <DrillDownPanel key={`${rawDrill}|${canExport}`} request={drillRequest} title={t(`dashboard.drill.title.${drill.kind}`, drillTitleParams(drill))} onClose={() => setDrill(null)} onOpenProduct={(sku) => setDetail(sku)} canExport={canExport} loadedAt={trust.loadedAt} onForbidden={roleLost} range={{ date_from: filters.from, date_to: filters.to }} />
      )}
      {supplierOpen !== null && (
        <SupplierPanel
          supplierId={supplierOpen}
          name={(data?.suppliers.ok ? data.suppliers.data?.find((x) => x.id === supplierOpen)?.name : undefined) ?? t("common.supplier_unnamed")}
          spend={(data?.spend.ok ? data.spend.data?.by_supplier.find((b) => b.supplier_id === supplierOpen)?.total : undefined) ?? null}
          onClose={() => setSupplierOpen(null)}
        />
      )}
      {detail !== null && <ProductDetail sku={detail} onClose={() => setDetail(null)} />}
    </section>
  );
};
