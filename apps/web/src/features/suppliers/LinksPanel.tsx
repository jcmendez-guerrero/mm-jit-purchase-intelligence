import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, errorMessage, type PageOf, type PageRequest, SupplierLinkRow, SupplierSummary } from "../../api/client";
import { formatCurrency, formatCurrencyEUR, formatDate, formatDateTime, formatNumber } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { DataTable, type Column } from "../../ui/DataTable";
import { FormField } from "../../ui/FormField";
import { StatusBadge } from "../../ui/StatusBadge";
import { useTableView } from "../../ui/useTableView";
import { linkPayload } from "./supplierModel";

interface Props {
  supplier: SupplierSummary;
  canManage: boolean;
  /** How many bulk assignments were done to this supplier here: each one changes its products. */
  assigned: number;
}

const SOURCES = ["siweb_product_supplier", "csv_price_list", "manual", "inventory_export"];

/** Products a supplier offers, by SKU. ERP ids never appear here: people see and type the SKU. */
export const LinksPanel: React.FC<Props> = ({ supplier, canManage, assigned }) => {
  const { t } = useTranslation();
  const load = useCallback((q: PageRequest) => api.getPage<PageOf<SupplierLinkRow>>(`/suppliers/${encodeURIComponent(supplier.id)}/links/page`, q), [supplier.id]);
  const view = useTableView<PageOf<SupplierLinkRow>>({
    id: "productos",
    load,
    prefixed: true,
    sorts: ["sku", "name", "cost", "verified"],
    filters: [{ param: "origen", query: "source", label: t("suppliers.links.source"), options: SOURCES.map((c) => ({ value: c, label: t(`suppliers.links.source.${c}`) })) }],
  });
  const { refresh } = view;
  useEffect(() => {
    if (assigned > 0) refresh();
  }, [assigned, refresh]);
  const [sku, setSku] = useState("");
  const [cost, setCost] = useState("");
  const [recargo, setRecargo] = useState(true);
  const [pack, setPack] = useState("");
  const [minQty, setMinQty] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [removing, setRemoving] = useState<SupplierLinkRow | null>(null);
  const writable = canManage && supplier.status !== "deactivated";

  const save = async () => {
    setError(null);
    setNote(null);
    if (!sku.trim()) return setError(t("suppliers.links.sku_required"));
    const body = linkPayload({ cost, includesRecargo: recargo, pack, minQty });
    if (body === null) return setError(cost.trim() !== "" && !/^\d+([.,]\d{1,4})?$/.test(cost.trim()) ? t("suppliers.links.cost_invalid") : t("suppliers.links.number_invalid"));
    if (cost.trim() === "") body.cost_source = "inventory_export";
    try {
      const res = await api.putSupplierLink(supplier.id, sku.trim(), body);
      setNote(res.warnings.includes("abnormal_jump") ? `${t("suppliers.links.saved")} ${t("suppliers.links.jump")}` : t("suppliers.links.saved"));
      setSku("");
      setCost("");
      setPack("");
      setMinQty("");
      refresh();
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };

  const remove = async (row: SupplierLinkRow) => {
    try {
      await api.deleteSupplierLink(supplier.id, row.sku ?? "");
      setNote(t("suppliers.links.removed"));
      refresh();
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };

  /** FR-035: a cost quoted in another currency is shown in that currency, with the euro equivalent, the rate and its day, or why there is none. */
  const fxDay = (r: SupplierLinkRow) => (r.fx_date ? formatDate(new Date(`${r.fx_date}T12:00:00`)) : "");
  const fxNote = (r: SupplierLinkRow): string => {
    if (r.fx_state === "ok" && r.eur_equivalent != null) {
      return t("suppliers.links.fx_equivalent", { eur: formatCurrencyEUR(Number(r.eur_equivalent)), rate: (r.fx_rate ?? "").replace(".", ","), date: fxDay(r) });
    }
    return r.fx_state === "stale" ? t("suppliers.links.fx_stale", { date: fxDay(r) }) : t("suppliers.links.fx_missing");
  };
  const costCell = (r: SupplierLinkRow): React.ReactNode =>
    r.cost === null ? t("costs.missing") : r.currency === "EUR" ? formatCurrencyEUR(Number(r.cost)) : (
      <>
        <span>{formatCurrency(Number(r.cost), r.currency)}</span>
        <br />
        <span className="mmi-muted">{fxNote(r)}</span>
      </>
    );

  /** FR-016: a manual or imported cost never hides the ERP cost; the value, the difference and its percentage are shown, or "equal". */
  const erpComparison = (r: SupplierLinkRow): string => {
    if (r.erp_cost == null || r.cost_difference == null) return "—";
    const diff = Number(r.cost_difference);
    if (diff === 0) return t("suppliers.links.vs_erp_same", { erp: formatCurrencyEUR(Number(r.erp_cost)) });
    const sign = diff > 0 ? "+" : "";
    return t("suppliers.links.vs_erp_value", {
      erp: formatCurrencyEUR(Number(r.erp_cost)), diff: `${sign}${formatCurrencyEUR(diff)}`,
      pct: r.cost_difference_pct == null ? "—" : `${sign}${formatNumber(Number(r.cost_difference_pct), 1)} %`,
    });
  };

  const columns: Column<SupplierLinkRow>[] = [
    { id: "sku", header: t("suppliers.links.sku"), cell: (r) => <strong>{r.sku ?? "—"}</strong> },
    { id: "name", header: t("suppliers.links.product"), cell: (r) => r.name ?? "—" },
    { id: "cost", header: t("suppliers.links.cost"), cell: (r) => costCell(r), align: "end" },
    { id: "source", header: t("suppliers.links.source"), cell: (r) => (r.cost_source === "inventory_export" ? <StatusBadge domain="tag" code="source_inventory_export" /> : t(`suppliers.links.source.${r.cost_source}`, { defaultValue: r.cost_source })) },
    { id: "pack", header: t("suppliers.links.pack"), cell: (r) => r.pack_size ?? "–", align: "end" },
    { id: "min", header: t("suppliers.links.min"), cell: (r) => r.min_qty ?? "–", align: "end" },
    { id: "verified", header: t("suppliers.links.verified"), cell: (r) => (r.verified_at ? formatDateTime(r.verified_at) : "—") },
    { id: "author", header: t("suppliers.links.author"), cell: (r) => r.created_by ?? "—" },
    { id: "vs_erp", header: t("suppliers.links.vs_erp"), cell: (r) => erpComparison(r) },
    { id: "erp", header: t("suppliers.links.erp"), cell: (r) => (r.erp_link === "no_link" ? <StatusBadge domain="tag" code="pending_link" /> : t(`suppliers.links.erp.${r.erp_link}`)) },
    ...(writable ? [{ id: "actions", header: t("common.actions"), cell: (r: SupplierLinkRow) => r.cost === null ? "—" : <Button small variant="secondary" onClick={() => setRemoving(r)}>{t("suppliers.links.remove")}</Button> }] : []),
  ];

  return (
    <Card as="section" aria-labelledby="links-title">
      <h3 id="links-title">{t("suppliers.links.title")}</h3>
      <ConfirmDialog open={removing !== null} tone="danger" title={t("suppliers.links.remove_title")} objectLabel={removing?.sku ?? ""} effect={t("suppliers.links.remove_effect")}
        confirmLabel={t("suppliers.links.remove")} onCancel={() => setRemoving(null)} onConfirm={() => { const r = removing; setRemoving(null); if (r) void remove(r); }} />
      <DataTable id={view.id} ariaLabel={t("suppliers.links.title")} columns={columns} rows={view.answer?.items ?? []} rowKey={(r) => r.sku ?? r.name ?? ""} view={view} emptyTitle={t("suppliers.links.empty")} emptyHint="" />
      {writable && (
        <form onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <h4>{t("suppliers.links.add_title")}</h4>
          <FormField id="link-sku" label={t("suppliers.links.sku")} value={sku} onChange={setSku} />
          <FormField id="link-cost" label={t("suppliers.links.cost")} value={cost} onChange={setCost} inputMode="decimal" hint={t("suppliers.links.cost_hint")} />
          <label className="mmi-check"><input type="checkbox" checked={recargo} onChange={(e) => setRecargo(e.target.checked)} />{t("suppliers.links.recargo")}</label>
          <FormField id="link-pack" label={t("suppliers.links.pack")} value={pack} onChange={setPack} inputMode="numeric" />
          <FormField id="link-min" label={t("suppliers.links.min")} value={minQty} onChange={setMinQty} inputMode="numeric" />
          <div className="mmi-actions"><Button type="submit" variant="secondary">{t("suppliers.links.add")}</Button></div>
        </form>
      )}
      {error && <p role="alert" className="mmi-error">{error}</p>}
      {note && <p role="status" className="mmi-notice">{note}</p>}
    </Card>
  );
};
