import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { PageRequest, PortfolioBucket, PortfolioFilters, PortfolioList, PortfolioSummary, api, errorMessage } from "../../api/client";
import { formatNumber, formatPercent } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { DataTable, type Column } from "../../ui/DataTable";
import { FigureCard } from "../../ui/FigureCard";
import { FormField } from "../../ui/FormField";
import { ScreenState } from "../../ui/ScreenState";
import { useTableView } from "../../ui/useTableView";

type Kind = "class" | "eligibility" | "confidence";
const CATEGORIES = ["A", "B", "C", "critical"] as const;
const ADDRESS = { group: "cartera-grupo", category: "cartera-categoria", supplier_id: "cartera-proveedor", origin: "cartera-origen" } as const;

const GROUP = /^(class:([ABC][XYZ]|sin_clasificar)|eligibility:(eligible|manual_review_only|not_eligible|pending)|confidence:(alta|media|baja|none))$/;

interface Group {
  kind: Kind;
  key: string;
}

/** The products behind one count, a page at a time. Another group or other filters is another list. */
const GroupProducts: React.FC<{ group: Group; filters: PortfolioFilters; title: string }> = ({ group, filters, title }) => {
  const { t } = useTranslation();
  const load = useCallback((query: PageRequest) => api.getPage<PortfolioList>("/quality/portfolio/products", { ...query, bucket: group.kind, key: group.key, ...filters }), [group, filters]);
  const view = useTableView<PortfolioList>({ id: "cartera", load, prefixed: true, sorts: ["sku"] });
  return (
    <DataTable
      id={view.id}
      ariaLabel={title}
      columns={[{ id: "sku", header: t("quality.portfolio.col_sku"), cell: (r) => r.sku }]}
      rows={(view.answer?.skus ?? []).map((sku, position) => ({ sku, position }))}
      rowKey={(r) => r.position}
      view={view}
      emptyTitle={t("quality.portfolio.list_empty")}
      emptyHint=""
    />
  );
};

/** The part of the address that says which list is open. */
const signature = (params: URLSearchParams) => Object.values(ADDRESS).map((name) => params.get(name) ?? "").join("|");

/** The parameters of a shared list whose value is not one of the choices. */
export function unresolvedPortfolio(params: URLSearchParams): string[] {
  const allowed: Array<[string, (v: string) => boolean]> = [
    [ADDRESS.group, (v) => GROUP.test(v)],
    [ADDRESS.category, (v) => (CATEGORIES as readonly string[]).includes(v)],
    [ADDRESS.origin, (v) => v === "local_export"],
  ];
  return allowed.filter(([name, ok]) => params.has(name) && !ok(params.get(name) ?? "")).map(([name]) => name);
}
export const PORTFOLIO_PARAMS = ["cartera.", ...Object.values(ADDRESS)];

/**
 * The whole catalogue at a glance (feature 018, FR-019, SC-007): products by demand class, by eligibility for a forecast and by confidence, plus the
 * ones with the weakest data. Every count opens the list of its products. Read-only, so every signed-in role sees it.
 */
export const PortfolioView: React.FC = () => {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const [category, setCategory] = useState("");
  const [supplier, setSupplier] = useState("");
  const [origin, setOrigin] = useState<"" | "local_export">("");              // empty means ERP; the two origins are never summed
  const [applied, setApplied] = useState<PortfolioFilters>({});
  const [data, setData] = useState<PortfolioSummary | null>(null);
  const [open, setOpen] = useState<Group | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const followed = useRef(signature(new URLSearchParams()));      // the part of the address already on screen
  const asked = useRef(0);                                        // a late answer to an earlier question is ignored

  /** The open list and its filters go in the address, so that a link shows the same list. */
  const show = (group: Group | null, filters: PortfolioFilters = applied) => {
    setOpen(group);
    const named = new URLSearchParams();
    if (group) for (const [k, v] of Object.entries({ ...filters, group: `${group.kind}:${group.key}` })) if (v) named.set(ADDRESS[k as keyof typeof ADDRESS], v);
    followed.current = signature(named);
    setParams((prev) => new URLSearchParams([...[...prev].filter(([k]) => !k.startsWith("cartera")), ...named]), { replace: true });
  };

  const load = async (chosen: { category: string; supplier: string; origin: "" | "local_export" }, group: Group | null = null) => {
    const filters: PortfolioFilters = { ...(chosen.category ? { category: chosen.category } : {}), ...(chosen.supplier.trim() ? { supplier_id: chosen.supplier.trim() } : {}), ...(chosen.origin ? { origin: chosen.origin } : {}) };
    const mine = ++asked.current;
    try {
      setLoading(true);
      setError(null);
      if (!group) show(null);
      const got = await api.getPortfolio(filters);
      if (mine !== asked.current) return;
      setData(got);
      setApplied(filters);
      setOpen(group);
    } catch (err) {
      if (mine !== asked.current) return;
      setData(null);
      setError(errorMessage(err, t("common.error")));
    } finally {
      if (mine === asked.current) setLoading(false);
    }
  };

  useEffect(() => {
    if (followed.current === signature(params)) return;           // what this screen wrote itself
    followed.current = signature(params);
    const chosen = {
      category: CATEGORIES.find((c) => c === params.get(ADDRESS.category)) ?? "",
      supplier: params.get(ADDRESS.supplier_id) ?? "",
      origin: params.get(ADDRESS.origin) === "local_export" ? ("local_export" as const) : ("" as const),
    };
    setCategory(chosen.category);
    setSupplier(chosen.supplier);
    setOrigin(chosen.origin);
    const group = params.get(ADDRESS.group) ?? "";
    if (GROUP.test(group)) {
      const [kind, key] = group.split(":") as [Kind, string];
      void load(chosen, { kind, key });
      return;
    }
    asked.current += 1;                                           // the address names no list: back to the start
    setLoading(false);
    setOpen(null);
    setData(null);
  }, [params]);

  const label = (kind: Kind, key: string) =>
    kind === "class" ? (key === "sin_clasificar" ? t("quality.portfolio.class.sin_clasificar") : key) : kind === "eligibility" ? t(`quality.eligibility.${key}`) : t(`quality.confidence.${key}`);

  const figure = (kind: Kind, titleKey: string, buckets: PortfolioBucket[]) => (
    <FigureCard label={t(titleKey)} icon="quality">
      <ul className="mmi-chips">
        {buckets.map((b) => (
          <li key={b.key}>
            <Button variant="quiet" small disabled={b.count === 0} aria-label={t("quality.portfolio.open_list", { n: b.count, label: label(kind, b.key) })} onClick={() => show({ kind, key: b.key })}>
              {label(kind, b.key)}: {formatNumber(b.count)}
            </Button>
          </li>
        ))}
      </ul>
    </FigureCard>
  );

  const worstColumns: Column<PortfolioSummary["worst_quality"][number]>[] = [
    { id: "sku", header: t("quality.portfolio.col_sku"), cell: (r) => r.sku, sortValue: (r) => r.sku },
    { id: "coverage", header: t("quality.portfolio.col_coverage"), cell: (r) => formatPercent(r.coverage_ratio, 1), sortValue: (r) => Number(r.coverage_ratio), align: "end" },
    { id: "rejected", header: t("quality.portfolio.col_rejected"), cell: (r) => (r.rejected_share === null ? "—" : formatPercent(r.rejected_share, 1)), align: "end" },
    { id: "anomalies", header: t("quality.portfolio.col_anomalies"), cell: (r) => (r.anomaly_share === null ? "—" : formatPercent(r.anomaly_share, 1)), align: "end" },
  ];

  return (
    <Card aria-labelledby="quality-portfolio-title">
      <h3 id="quality-portfolio-title">{t("quality.portfolio.title")}</h3>
      <p className="mmi-muted">{t("quality.portfolio.hint")}</p>
      <form
        className="mmi-cluster"
        onSubmit={(e) => {
          e.preventDefault();
          void load({ category, supplier, origin });
        }}
      >
        <div className="mmi-field">
          <label className="mmi-field__label" htmlFor="portfolio-category">{t("quality.portfolio.category")}</label>
          <select id="portfolio-category" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">{t("quality.portfolio.category_all")}</option>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {t(`quality.portfolio.category_${c.toLowerCase()}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="mmi-field">
          <label className="mmi-field__label" htmlFor="portfolio-origin">{t("quality.portfolio.origin")}</label>
          <select id="portfolio-origin" value={origin} onChange={(e) => setOrigin(e.target.value as "" | "local_export")}>
            <option value="">{t("quality.portfolio.origin_erp")}</option>
            <option value="local_export">{t("quality.portfolio.origin_local")}</option>
          </select>
        </div>
        <FormField id="portfolio-supplier" label={t("quality.portfolio.supplier")} value={supplier} onChange={setSupplier} maxLength={36} />
        <Button type="submit" variant="secondary" loading={loading}>
          {t("quality.portfolio.load")}
        </Button>
      </form>

      {loading && <ScreenState state="loading" skeletonShape="table" skeletonLines={3} />}
      {error && <ScreenState state="error" errorHint={error} />}

      {data && !loading && (
        <>
          <p role="status" className="mmi-visually-hidden">{t("quality.portfolio.active", { n: formatNumber(data.active_products) })}</p>
          <div className="mmi-figures">
            <FigureCard label={t("quality.portfolio.active_label")} icon="dashboard" value={formatNumber(data.active_products)} />
            {figure("class", "quality.portfolio.by_class", data.by_class)}
            {figure("eligibility", "quality.portfolio.by_eligibility", data.by_eligibility)}
            {figure("confidence", "quality.portfolio.by_confidence", data.by_confidence)}
          </div>

          {open && (
            <div role="region" aria-label={t("quality.portfolio.list_title", { label: label(open.kind, open.key) })}>
              <h4>{t("quality.portfolio.list_title", { label: label(open.kind, open.key) })}</h4>
              <GroupProducts group={open} filters={applied} title={t("quality.portfolio.list_title", { label: label(open.kind, open.key) })} />
            </div>
          )}

          {data.worst_quality.length > 0 && (
            <>
              <h4>{t("quality.portfolio.worst")}</h4>
              <DataTable id="cartera-peores" ariaLabel={t("quality.portfolio.worst")} columns={worstColumns} rows={data.worst_quality} rowKey={(r) => r.sku} hideToolbar />
            </>
          )}
        </>
      )}
    </Card>
  );
};
