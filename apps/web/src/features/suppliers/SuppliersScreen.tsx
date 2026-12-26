import React, { useContext, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api, DeactivationPreview, errorMessage, type PageOf, type PageRequest, SupplierSummary } from "../../api/client";
import { formatCurrencyEUR } from "../../i18n/formatters";
import { OverrideEditor } from "./OverrideEditor";
import { SupplierTermsEditor } from "./SupplierTermsEditor";
import { BulkAssign } from "./BulkAssign";
import { LinksPanel } from "./LinksPanel";
import { SupplierForm } from "./SupplierForm";
import { SupplierImport } from "./SupplierImport";
import { SupplierReview, useSupplierReview } from "./SupplierReview";
import { CLASSIFICATIONS, canManage } from "./supplierModel";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { renderScreenState, ScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { StatusBadge } from "../../ui/StatusBadge";
import { Card } from "../../ui/Card";
import { Button } from "../../ui/Button";
import { AddressNotice } from "../../ui/AddressNotice";
import { DataTable, type Column } from "../../ui/DataTable";
import { PageActions, PageActionsContext } from "../../ui/PageActions";
import { useTableView } from "../../ui/useTableView";

interface Props {
  userRoles: string[];
}

const loadPage = (q: PageRequest) => api.getPage<PageOf<SupplierSummary>>("/suppliers/page", q);
const SUPPLIER = "proveedor";
const KNOWN = [SUPPLIER, "proveedores.", "productos.", "revision."];
/** Every supplier: the imported ones still to classify, the targets of a merge and the open supplier after a change. */
const loadAll = () => api.getSuppliers();

export const SuppliersScreen: React.FC<Props> = ({ userRoles }) => {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const [opened, setOpened] = useState<SupplierSummary[]>([]);
  const slot = useContext(PageActionsContext);
  const keep = (s: SupplierSummary) => setOpened((prev) => [s, ...prev.filter((o) => o.id !== s.id)]);
  const mark = (id: string, status: "active" | "deactivated") => setOpened((prev) => prev.map((o) => (o.id === id ? { ...o, status } : o)));
  const open = (s: SupplierSummary) => {
    keep(s);
    setParams((prev) => new URLSearchParams([...[...prev].filter(([k]) => k !== SUPPLIER && !k.startsWith("productos.")), [SUPPLIER, s.id]]), { replace: true });      // the view of its products belongs to the previous one
  };
  const canEdit = userRoles.includes("buyer");
  const manage = canManage(userRoles);
  const [mode, setMode] = useState<"create" | "edit" | null>(null);
  const [deactivating, setDeactivating] = useState<{ id: string; preview: DeactivationPreview } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [actionError, setActionError] = useState<{ id: string; text: string } | null>(null);

  const [assigned, setAssigned] = useState(0);                      // bulk assignments done: the open list of products is asked for again

  const view = useTableView<PageOf<SupplierSummary>>({
    id: "proveedores",
    load: loadPage,
    prefixed: true,
    sorts: ["name", "status", "classification"],
    filters: [
      { param: "estado", query: "status", label: t("suppliers.filter.status"), options: ["active", "deactivated"].map((c) => ({ value: c, label: t(`suppliers.status.${c}`) })) },
      { param: "clasificacion", query: "classification", label: t("suppliers.filter.classification"), options: CLASSIFICATIONS.map((c) => ({ value: c, label: t(`suppliers.class.${c}`) })) },
    ],
  });
  const review = useSupplierReview();
  const all = useScreenLoad(loadAll);
  const suppliers = all.data ?? [];
  const load = () => {
    view.refresh();
    review.refresh();
    void all.retry();
  };

  const startDeactivate = async (id: string) => {
    setActionError(null);
    try {
      const preview = await api.deactivateSupplier(id, false);
      setDeactivating({ id, preview });
    } catch (err) {
      setActionError({ id, text: errorMessage(err, t("common.error")) });
    }
  };
  const confirmDeactivate = async (id: string) => {
    setDeactivating(null);
    try {
      await api.deactivateSupplier(id, true);
      mark(id, "deactivated");
      setNote(t("suppliers.deactivate.done"));
      load();
    } catch (err) {
      setActionError({ id, text: errorMessage(err, t("common.error")) });
    }
  };
  const reactivate = async (id: string) => {
    setActionError(null);
    try {
      await api.reactivateSupplier(id);
      mark(id, "active");
      setNote(t("suppliers.reactivate.done"));
      load();
    } catch (err) {
      setActionError({ id, text: errorMessage(err, t("common.error")) });
    }
  };

  const openId = params.get(SUPPLIER);                              // the address says which supplier is open
  const [shownFor, setShownFor] = useState(openId);
  const [created, setCreated] = useState<string | null>(null);
  if (shownFor !== openId) {                                       // another supplier: nothing begun for the previous one stays on top of it
    setShownFor(openId);
    if (openId === null || openId !== created) setMode(null);      // the one just created opens a moment later: a form begun meanwhile stays
    setCreated(null);
    setDeactivating(null);
    setActionError(null);
  }
  const listed = suppliers.find((s) => s.id === openId) ?? view.answer?.items.find((s) => s.id === openId);
  const [lastListed, setLastListed] = useState<SupplierSummary>();
  if (listed && listed !== lastListed) {                           // the newest copy is kept: a filter of the table does not close the open supplier
    setLastListed(listed);
    keep(listed);
  }
  const current = listed ?? opened.find((s) => s.id === openId) ?? null;

  const columns: Column<SupplierSummary>[] = [
    {
      id: "name",
      header: t("suppliers.col.name"),
      cell: (s) => (
        <Button variant="quiet" aria-pressed={current?.id === s.id} onClick={() => open(s)}>
          {s.name}
        </Button>
      ),
    },
    { id: "status", header: t("suppliers.filter.status"), cell: (s) => (s.status === "deactivated" ? <StatusBadge domain="tag" code="inactive" /> : t("suppliers.status.active")) },
    {
      id: "classification",
      header: t("suppliers.filter.classification"),
      cell: (s) => (s.classification === "non_purchasing" || s.classification === "unclassified" ? <StatusBadge domain="tag" code={s.classification} /> : t("suppliers.class.purchasing")),
    },
    { id: "lead", header: t("suppliers.col.lead"), cell: (s) => s.terms?.lead_time_days ?? "–", align: "end" },
    { id: "min", header: t("suppliers.col.min"), cell: (s) => (s.terms?.min_order_value ? formatCurrencyEUR(Number(s.terms.min_order_value)) : "–"), align: "end" },
    { id: "version", header: t("suppliers.col.version"), cell: (s) => s.version || "–", align: "end" },
    {
      id: "terms",
      header: t("suppliers.col.terms"),
      cell: (s) => (
        <span className="mmi-badges">
          {!s.terms && <span>{t("suppliers.no_terms")}</span>}
          {s.terms?.preferred && <StatusBadge domain="tag" code="preferred" />} {s.terms?.disabled && <StatusBadge domain="tag" code="disabled" />}
        </span>
      ),
    },
  ];

  // Only the first load stands in for the screen; later ones show their state inside the table.
  const blocked = renderScreenState(
    { state: view.answer || view.state === "ready" ? "loaded" : view.state, error: view.error, retry: async () => load() },
    { skeletonShape: "table", skeletonLines: 4 },
  );
  if (blocked) {
    return (
      <Card aria-labelledby="suppliers-title">
        <h2 id="suppliers-title">{t("suppliers.title")}</h2>
        {blocked}
      </Card>
    );
  }

  return (
    <section aria-labelledby="suppliers-title">
      <h2 id="suppliers-title" className="mmi-visually-hidden">{t("suppliers.title")}</h2>
      {manage && (
        <PageActions>
          {/* the one primary action of the screen; with a supplier or a form open, that is saving it */}
          <Button variant={mode === null && !current ? "primary" : "secondary"} disabled={mode !== null} onClick={() => { setMode("create"); setNote(null); }}>{t("suppliers.manage.new")}</Button>
        </PageActions>
      )}
      <div className="mmi-split mmi-split--wide-aside">
        <div className="mmi-split__aside">
      <Card as="div">
        <p className="mmi-muted mmi-text-sm mmi-mt-0">{t("suppliers.subtitle")}</p>
        <AddressNotice known={KNOWN} unresolved={all.state === "loaded" && openId && !current ? [SUPPLIER] : []} />
        {note && <p role="status" className="mmi-notice">{note}</p>}
        <DataTable id={view.id} ariaLabel={t("a11y.suppliers_table")} columns={columns} rows={view.answer?.items ?? []} rowKey={(s) => s.id} view={view} emptyTitle={t("suppliers.empty")} emptyHint="" />
      </Card>
        </div>
        <div className="mmi-split__main">
      {mode === "create" && <SupplierForm onCancel={() => setMode(null)} onLateError={setNote} onSaved={(saved, shown) => { if (shown) { setMode(null); setCreated(saved.id); open(saved); } setNote(t("suppliers.form.saved")); load(); }} />}
      {mode === "edit" && current && <SupplierForm key={current.id} supplier={current} onCancel={() => setMode(null)} onLateError={setNote} onSaved={(saved, shown) => { if (shown) setMode(null); keep(saved); setNote(t("suppliers.form.saved")); load(); }} />}
      {current ? (
        <div hidden={mode !== null}>
        {/* hidden, not removed: what was half typed is still there when the form closes; its actions leave the page header meanwhile */}
        <PageActionsContext.Provider value={mode === null ? slot : { element: null }}>
          {manage && (
            <div className="mmi-actions mmi-mb-2">
              <Button variant="secondary" onClick={() => setMode("edit")} disabled={current.status === "deactivated"}>{t("suppliers.manage.edit")}</Button>
              {current.status === "deactivated" ? (
                <Button variant="secondary" onClick={() => void reactivate(current.id)}>{t("suppliers.manage.reactivate")}</Button>
              ) : (
                <Button variant="secondary" onClick={() => void startDeactivate(current.id)}>{t("suppliers.manage.deactivate")}</Button>
              )}
            </div>
          )}
          {actionError?.id === current.id && <p role="alert" className="mmi-error">{actionError.text}</p>}
          <ConfirmDialog
            open={mode === null && deactivating?.id === current.id}
            tone="danger"
            title={t("suppliers.deactivate.title")}
            objectLabel={current.name}
            effect={deactivating && deactivating.preview.open_proposal_lines > 0 ? t("suppliers.deactivate.effect_lines", { count: deactivating.preview.open_proposal_lines }) : t("suppliers.deactivate.effect_none")}
            confirmLabel={t("suppliers.deactivate.confirm")}
            onCancel={() => setDeactivating(null)}
            onConfirm={() => void confirmDeactivate(current.id)}
          />
          <SupplierTermsEditor key={`terms-${current.id}`} supplierId={current.id} supplierName={current.name} canEdit={canEdit && current.status !== "deactivated"} onSaved={load} />
          <OverrideEditor key={`exception-${current.id}`} supplierId={current.id} canEdit={canEdit && current.status !== "deactivated"} />
          <LinksPanel key={`links-${current.id}`} supplier={current} canManage={manage} assigned={assigned} />
          {manage && <BulkAssign key={`bulk-${current.id}`} supplier={current} onDone={() => { setAssigned((n) => n + 1); load(); }} />}
        </PageActionsContext.Provider>
        </div>
      ) : (
        mode === null && (view.info?.total_all ?? 0) > 0 && <p className="mmi-mt-4">{t("suppliers.select")}</p>
      )}
      {all.state === "error" && <ScreenState state="error" errorHint={t("suppliers.all_failed")} onRetry={() => void all.retry()} />}
      {manage && <SupplierImport suppliers={suppliers} onChanged={load} />}
      <SupplierReview view={review} suppliers={suppliers} onChanged={load} />
        </div>
      </div>
    </section>
  );
};
