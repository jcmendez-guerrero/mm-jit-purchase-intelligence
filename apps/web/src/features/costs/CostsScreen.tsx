import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { api, ApiError, CostRecord, CostWriteLot, CostWriteRecord, type PageOf, type PageRequest, SupplierSummary, errorMessage } from "../../api/client";
import { formatCurrencyEUR, formatDate, formatNumber, formatPercent } from "../../i18n/formatters";
import { FormField } from "../../ui/FormField";
import { canOverride, canRelease, canRequestUpdate, flagKey, parseAmount, parseOpening } from "./costsModel";
import { renderScreenState } from "../../ui/ScreenState";
import { StatusBadge } from "../../ui/StatusBadge";
import { useActionNotice } from "../../ui/NoticeProvider";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { Card } from "../../ui/Card";
import { Button } from "../../ui/Button";
import { useFieldErrors } from "../../ui/useFieldErrors";
import { UnsavedChangesPrompt } from "../../ui/UnsavedChangesPrompt";
import { AddressNotice } from "../../ui/AddressNotice";
import { DataTable, type Column } from "../../ui/DataTable";
import { PageActions } from "../../ui/PageActions";
import { useTableView } from "../../ui/useTableView";

interface Props {
  userRoles: string[];
  userId?: string | undefined;
}

const loadCosts = (q: PageRequest) => api.getPage<PageOf<CostRecord>>("/costs/page", q);
const loadWrites = (q: PageRequest) => api.getPage<PageOf<CostWriteRecord>>("/cost-writes/page", q);
const COST_STATES = ["ok", "stale", "blocked_jump", "missing_cost"];
const WRITE_STATES = ["pending_review", "pending_link", "approved_by_buyer", "sent", "retrying", "failed"];

/** Reference, preferred mark and removal from the ERP link (feature 022); plain text so the table stays sortable. */
const erpLink = (c: CostRecord, t: TFunction): string =>
  [
    c.supplier_reference ? t("costs.erp_link.reference", { reference: c.supplier_reference }) : null,
    c.is_preferred ? t("costs.erp_link.preferred") : null,
    c.link_removed_at ? t("costs.erp_link.removed", { date: formatDate(c.link_removed_at) }) : null,
  ]
    .filter(Boolean)
    .join(" · ") || "—";

export const CostsScreen: React.FC<Props> = ({ userRoles, userId }) => {
  const { t } = useTranslation();
  const [suppliers, setSuppliers] = useState<SupplierSummary[]>([]);
  const costs = useTableView<PageOf<CostRecord>>({
    id: "costes",
    load: loadCosts,
    prefixed: true,
    sorts: ["sku", "name", "supplier", "cost", "status", "verified"],
    filters: [
      { param: "proveedor", query: "supplier_id", label: t("common.supplier"), options: suppliers.map((s) => ({ value: s.id, label: s.name })) },
      { param: "estado", query: "status", label: t("common.status"), options: COST_STATES.map((c) => ({ value: c, label: t(`costs.state.${c}`) })) },
    ],
  });
  const writes = useTableView<PageOf<CostWriteRecord>>({
    id: "cambios",
    load: loadWrites,
    prefixed: true,
    sorts: ["sku", "supplier", "value", "status", "created"],
    filters: [{ param: "estado", query: "status", label: t("common.status"), options: WRITE_STATES.map((c) => ({ value: c, label: t(`costs.status.${c}`) })) }],
  });
  const load = () => {
    costs.refresh();
    writes.refresh();
  };
  const [reviewing, setReviewing] = useState<CostWriteRecord | null>(null);
  const w = reviewing && (writes.answer?.items.find((x) => x.id === reviewing.id) ?? reviewing);      // the newest answer, also when a filter hides its row
  const detail = useRef<HTMLHeadingElement>(null);
  useEffect(() => detail.current?.focus(), [reviewing]);
  const fe = useFieldErrors();
  const [releasing, setReleasing] = useState<CostWriteRecord | null>(null);
  const [overriding, setOverriding] = useState<CostWriteRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useActionNotice();
  const [fixing, setFixing] = useState<Record<string, string>>({});
  const [overrideValue, setOverrideValue] = useState<Record<string, string>>({});
  const [overrideReason, setOverrideReason] = useState<Record<string, string>>({});
  const [opening, setOpening] = useState({ supplier: "", sku: "", amount: "", recargo: true });

  const fail = useCallback((err: unknown) => setError(errorMessage(err, t("common.error"))), [t]);

  useEffect(() => {
    void api.getSuppliers().then(setSuppliers).catch(() => setSuppliers([]));
  }, []);

  const openingInput = () => {
    if (!opening.supplier) {
      setError(t("costs.opening.no_supplier"));
      return null;
    }
    const p = parseOpening(opening.sku, opening.amount);
    if ("invalid" in p) {
      const message = t("costs.opening.invalid", { field: t(`costs.opening.field.${p.invalid}`) });
      setError(message);
      fe.flag({ [`op-${p.invalid}`]: message });
      return null;
    }
    return p;
  };

  const saveOpening = async () => {
    setError(null);
    setNotice(null);
    const p = openingInput();
    if (!p) return;
    await run(() => api.addOpeningCost({ sku: p.sku, supplier_id: opening.supplier, amount: p.amount, includes_recargo: opening.recargo }), t("costs.opening.saved"));
  };

  const requestUpdate = async () => {
    setError(null);
    setNotice(null);
    const p = openingInput();
    if (!p) return;
    try {
      const r = await api.requestCostUpdate(p.sku, opening.supplier);
      setNotice(t(r.request_id ? "costs.opening.requested" : "costs.opening.not_applicable"));
    } catch (err) {
      fail(err);
    }
    load();
  };

  const run = async (action: () => Promise<unknown>, done?: string) => {
    setError(null);
    setNotice(null);
    try {
      await action();
      if (done) setNotice(done);
    } catch (err) {
      fail(err);
    }
    load();
  };

  const release = (w: CostWriteRecord) =>
    run(async () => {
      await api.approveCostWrite(w.id);
      setReviewing(null);
    }, t("costs.released"));

  const correct = (w: CostWriteRecord, sku: string, lot: string) => {
    const key = `${w.id}:${sku}:${lot}`;
    const amount = parseAmount(fixing[key] ?? "");
    if (amount === null) {
      fail(new ApiError(422, "negative_cost"));
      return Promise.resolve();
    }
    return run(
      () => api.correctLotCost({ sku, supplier_id: w.supplier_id, lot, amount, includes_recargo: true, source: "receipt_correction" }),
      t("costs.lot_corrected"),
    );
  };

  /** Checks the value first, so the confirmation never opens for input the screen would refuse. */
  const askOverride = (w: CostWriteRecord) => {
    if (parseAmount(overrideValue[w.id] ?? "") === null) {
      fail(new ApiError(422, "negative_value"));
      return;
    }
    setOverriding(w);
  };

  const override = (w: CostWriteRecord) => {
    const value = parseAmount(overrideValue[w.id] ?? "");
    if (value === null) {
      fail(new ApiError(422, "negative_value"));
      return Promise.resolve();
    }
    return run(() => api.overrideCostWrite(w.id, value, overrideReason[w.id] ?? ""), t("costs.override_saved"));
  };

  const pct = (v: string | null) => (v === null ? t("costs.margin_unavailable") : formatPercent(v, 1));

  const dirty = opening.sku.trim() !== "" || opening.amount.trim() !== "" || Object.values(overrideValue).some((v) => v.trim() !== "") || Object.values(overrideReason).some((v) => v.trim() !== "") || Object.values(fixing).some((v) => v.trim() !== "");

  const productOf = (r: { sku: string | null; product_name: string | null }) => [r.sku ?? t("common.no_sku"), r.product_name].filter(Boolean).join(" — ");

  const costColumns: Column<CostRecord>[] = [
    { id: "sku", header: t("common.variant"), cell: (c) => <strong>{c.sku ?? t("common.no_sku")}</strong> },
    { id: "name", header: t("common.product"), cell: (c) => c.product_name ?? "—" },
    { id: "supplier", header: t("common.supplier"), cell: (c) => c.supplier_name ?? "—" },
    { id: "cost", header: t("common.cost"), cell: (c) => (c.cost_with_recargo === null ? "—" : formatCurrencyEUR(c.cost_with_recargo)), align: "end" },
    { id: "status", header: t("common.status"), cell: (c) => t(`costs.state.${c.status}`, { defaultValue: c.status }) },
    { id: "verified", header: t("costs.verified_at"), cell: (c) => (c.verified_at ? formatDate(c.verified_at) : "—") },
    { id: "source", header: t("costs.source"), cell: (c) => t(`suppliers.links.source.${c.source}`, { defaultValue: c.source }) },
    { id: "erp_link", header: t("costs.erp_link.title"), cell: (c) => erpLink(c, t) },
  ];
  const writeColumns: Column<CostWriteRecord>[] = [
    { id: "sku", header: t("common.variant"), cell: (x) => <strong>{x.sku ?? t("common.no_sku")}</strong> },
    { id: "name", header: t("common.product"), cell: (x) => x.product_name ?? "—" },
    { id: "supplier", header: t("common.supplier"), cell: (x) => x.supplier_name ?? "—" },
    { id: "value", header: t("costs.value_sent"), cell: (x) => formatCurrencyEUR(x.proposed_value), align: "end" },
    { id: "status", header: t("common.status"), cell: (x) => <StatusBadge domain="cost_write" code={x.status} /> },
    { id: "created", header: t("costs.requested_at"), cell: (x) => formatDate(x.created_at) },
    {
      id: "actions",
      header: t("common.actions"),
      cell: (x) => (
        <Button variant="secondary" small aria-pressed={reviewing?.id === x.id} aria-label={t("costs.review_label", { product: x.sku ?? t("common.no_sku"), supplier: x.supplier_name ?? "—" })} onClick={() => setReviewing(x)}>
          {t("costs.review")}
        </Button>
      ),
    },
  ];
  const lotColumns: Column<CostWriteLot>[] = [
    { id: "lot", header: t("costs.lot"), cell: (l) => l.lot, sortValue: (l) => l.lot },
    { id: "quantity", header: t("common.quantity"), cell: (l) => formatNumber(l.quantity), sortValue: (l) => l.quantity, align: "end" },
    { id: "cost", header: t("costs.lot_cost"), cell: (l) => formatCurrencyEUR(l.unit_cost), sortValue: (l) => Number(l.unit_cost), align: "end" },
    ...(w && userRoles.includes("buyer")
      ? [
          {
            id: "actions",
            header: t("common.actions"),
            cell: (l: CostWriteLot) => {
              const key = `${w.id}:${l.sku ?? ""}:${l.lot}`;
              return (
                <div className="mmi-actions">
                  <input type="text" inputMode="decimal" aria-label={t("costs.correct_input", { lot: l.lot })} value={fixing[key] ?? ""} onChange={(ev) => setFixing({ ...fixing, [key]: ev.target.value })} />
                  <Button variant="secondary" small onClick={() => l.sku && void correct(w, l.sku, l.lot)}>
                    {t("costs.correct_lot")}
                  </Button>
                </div>
              );
            },
          },
        ]
      : []),
  ];

  // Only the first load stands in for the screen; later ones show their state inside the table.
  const blocked = renderScreenState(
    { state: costs.answer || costs.state === "ready" ? "loaded" : costs.state, error: costs.error, retry: async () => load() },
    { skeletonShape: "table", skeletonLines: 3 },
  );
  if (blocked) {
    return (
      <Card aria-labelledby="costs-title">
        <h2 id="costs-title">{t("costs.title")}</h2>
        {blocked}
      </Card>
    );
  }

  return (
    <section aria-labelledby="costs-title">
      <UnsavedChangesPrompt dirty={dirty} />
      <AddressNotice known={["costes.", "cambios."]} />
      <ConfirmDialog
        open={overriding !== null}
        title={t("costs.confirm.override.title")}
        objectLabel={
          overriding
            ? t("costs.confirm.override.object", {
                product: t("costs.request_label", { product: productOf(overriding) }),
                supplier: overriding.supplier_name ?? "—",
                value: formatCurrencyEUR(parseAmount(overrideValue[overriding.id] ?? "") ?? "0"),
              })
            : ""
        }
        effect={t("costs.confirm.override.effect")}
        confirmLabel={t("costs.override_save")}
        onCancel={() => setOverriding(null)}
        onConfirm={() => {
          const w = overriding;
          setOverriding(null);
          if (w) void override(w);
        }}
      />
      <ConfirmDialog
        open={releasing !== null}
        title={t("costs.confirm.release.title")}
        objectLabel={
          releasing
            ? t("costs.confirm.release.object", {
                product: t("costs.request_label", { product: productOf(releasing) }),
                supplier: releasing.supplier_name ?? "—",
                value: formatCurrencyEUR(releasing.proposed_value),
              })
            : ""
        }
        effect={t("costs.confirm.release.effect")}
        confirmLabel={t("costs.send_write")}
        onCancel={() => setReleasing(null)}
        onConfirm={() => {
          const w = releasing;
          setReleasing(null);
          if (w) void release(w);
        }}
      />
      <h2 id="costs-title" className="mmi-visually-hidden">{t("costs.title")}</h2>
      <p className="mmi-muted">{t("costs.subtitle")}</p>
      {error && <p role="alert" className="mmi-error">{error}</p>}
      {notice && <p role="status" className="mmi-notice">{notice}</p>}

      <Card as="div">
        <h3>{t("costs.registered")}</h3>
        <DataTable id={costs.id} ariaLabel={t("costs.registered")} columns={costColumns} rows={costs.answer?.items ?? []} rowKey={(c) => c.id ?? `${c.sku ?? ""}:${c.supplier_id}`} rowTone={(c) => (c.status === "ok" ? undefined : "warning")} view={costs} emptyTitle={t("costs.none")} emptyHint="" />
      </Card>

      {canRequestUpdate(userRoles) && (
        <Card aria-labelledby="opening-title">
          <h3 id="opening-title">{t("costs.opening.title")}</h3>
          <p className="mmi-muted">{t("costs.opening.help")}</p>
          <div className="mmi-cluster">
            <div className="mmi-stack">
              <label htmlFor="op-supplier">{t("costs.opening.supplier")}</label>
              <select id="op-supplier" value={opening.supplier} onChange={(e) => setOpening({ ...opening, supplier: e.target.value })}>
                <option value="">—</option>
                {suppliers.map((sp) => (
                  <option key={sp.id} value={sp.id}>
                    {sp.name}
                  </option>
                ))}
              </select>
            </div>
            <FormField id="op-sku" label={t("costs.opening.sku")} value={opening.sku} error={fe.errors["op-sku"]} onChange={(v) => { setOpening({ ...opening, sku: v }); fe.clear("op-sku"); }} />
            <FormField id="op-amount" label={t("costs.opening.amount")} value={opening.amount} error={fe.errors["op-amount"]} onChange={(v) => { setOpening({ ...opening, amount: v }); fe.clear("op-amount"); }} inputMode="decimal" />
            <label>
              <input type="checkbox" checked={opening.recargo} onChange={(e) => setOpening({ ...opening, recargo: e.target.checked })} /> {t("costs.opening.recargo")}
            </label>
          </div>
          <PageActions>
            <Button variant="secondary" onClick={() => void saveOpening()}>
              {t("costs.opening.save")}
            </Button>
          </PageActions>
          <Button variant="secondary" onClick={() => void requestUpdate()}>
            {t("costs.opening.request")}
          </Button>
        </Card>
      )}

      <Card as="div">
        <h3>{t("costs.pending_writes")}</h3>
        <p className="mmi-muted">{t("costs.median_explained")}</p>
        <DataTable id={writes.id} ariaLabel={t("costs.pending_writes")} columns={writeColumns} rows={writes.answer?.items ?? []} rowKey={(x) => x.id} view={writes} emptyTitle={t("costs.no_pending")} emptyHint="" />
      </Card>
      {w && (
        <Card as="article" aria-labelledby="cost-write-title">
          <h3 id="cost-write-title" ref={detail} tabIndex={-1}>{t("costs.request_label", { product: productOf(w) })}</h3>
          <p className="mmi-muted">{w.supplier_name ?? "—"}</p>
          <p>
            {t("costs.value_sent")}: <strong>{formatCurrencyEUR(w.proposed_value)}</strong>
            {w.median_cost !== null && w.override && <span> · {t("costs.median_was", { value: formatCurrencyEUR(w.median_cost) })}</span>}
            {w.previous_siweb_value !== null && <span> · {t("costs.erp_current", { value: formatCurrencyEUR(w.previous_siweb_value) })}</span>}
          </p>
          <StatusBadge domain="cost_write" code={w.status} />
          {w.last_error && <p role="note">{w.last_error}</p>}

          <h4>{t("costs.lots_behind")}</h4>
          <DataTable id="lotes" ariaLabel={t("costs.lots_behind")} columns={lotColumns} rows={w.lots} rowKey={(l) => `${l.sku ?? ""}:${l.lot}`} hideToolbar />

          <h4>{t("costs.margin_panel")}</h4>
          <ul>
            <li>{t("costs.pvp_used", { value: w.pvp_used === null ? t("costs.margin_unavailable") : formatCurrencyEUR(w.pvp_used) })}</li>
            {w.pvp_age_days != null && <li>{t("costs.pvp_age", { days: w.pvp_age_days })}</li>}
            <li>{t("costs.margin_before", { value: pct(w.margin_before) })}</li>
            <li>{t("costs.margin_after", { value: pct(w.margin_after) })}</li>
            {w.rule_flags.map((f) => (
              <li key={f} role="note">
                {t(flagKey(f), { defaultValue: f })}
              </li>
            ))}
            {w.tips && (
              <li>
                {t("costs.tips", { cap: formatPercent(w.tips.cap, 0), atCap: formatCurrencyEUR(w.tips.cost_at_cap), atMin: formatCurrencyEUR(w.tips.cost_at_minimum) })}
              </li>
            )}
          </ul>
          <p className="mmi-muted">{t("costs.pvp_assumption")}</p>

          {w.override && (
            <p role="note">
              {t("costs.override_info", { by: w.override.by, reason: w.override.reason })} {t("costs.override_other_buyer")}
            </p>
          )}

          {canOverride(userRoles, w) && (
            <fieldset>
              <legend>{t("costs.override_title")}</legend>
              <label>
                {t("costs.override_value")}
                <input type="text" inputMode="decimal" value={overrideValue[w.id] ?? ""} onChange={(ev) => setOverrideValue({ ...overrideValue, [w.id]: ev.target.value })} />
              </label>
              <label>
                {t("costs.override_reason")}
                <input type="text" value={overrideReason[w.id] ?? ""} onChange={(ev) => setOverrideReason({ ...overrideReason, [w.id]: ev.target.value })} />
              </label>
              <Button variant="secondary" onClick={() => askOverride(w)}>
                {t("costs.override_save")}
              </Button>
            </fieldset>
          )}

          {canRelease(userRoles, userId, w) && (
            <Button onClick={() => setReleasing(w)}>
              {t("costs.send_write")}
            </Button>
          )}
        </Card>
      )}
    </section>
  );
};
