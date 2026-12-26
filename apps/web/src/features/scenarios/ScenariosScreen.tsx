import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api, errorMessage, ScenarioDetail, ScenarioListItem, SupplierSummary } from "../../api/client";
import { formatCurrencyEUR, formatDateTime, formatNumber, formatPercent } from "../../i18n/formatters";
import { VersionsUsed } from "../proposals/VersionsUsed";
import { FormField } from "../../ui/FormField";
import { canCreate, canExportScenario, constraintLabel, emptyForm, emptySupplier, reasonKey, ScenarioForm, SupplierForm, toRequest } from "./scenariosModel";
import { EmptyState } from "../../ui/EmptyState";
import { StatusBadge } from "../../ui/StatusBadge";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { useActionNotice } from "../../ui/NoticeProvider";
import { UnsavedChangesPrompt } from "../../ui/UnsavedChangesPrompt";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { useFieldErrors } from "../../ui/useFieldErrors";
import { PageActions } from "../../ui/PageActions";
import { DataTable } from "../../ui/DataTable";
import { ScenarioOrders } from "./ScenarioOrders";

interface Props {
  userRoles: string[];
}

const SCENARIO = "escenario";
const SUPPLIER_FIELDS = ["min_order_value", "delivery_charge", "free_delivery_threshold", "lead_time_days", "pack_multiple", "min_order_qty"] as const;

const loadScenarios = async (): Promise<ScenarioListItem[]> => (await api.getScenarios()).scenarios;

export const ScenariosScreen: React.FC<Props> = ({ userRoles }) => {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const [form, setForm] = useState<ScenarioForm>(emptyForm());
  const [suppliers, setSuppliers] = useState<SupplierSummary[]>([]);
  const screen = useScreenLoad(loadScenarios);
  const list = screen.data ?? [];
  const loadList = screen.retry;
  const [detail, setDetail] = useState<ScenarioDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmingPromote, setConfirmingPromote] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useActionNotice();
  const [key, setKey] = useState(() => crypto.randomUUID());
  const editable = canCreate(userRoles);
  const fe = useFieldErrors();

  const fail = useCallback((err: unknown) => setError(errorMessage(err, t("common.error"))), [t]);
  useEffect(() => {
    api.getSuppliers().then(setSuppliers).catch(fail);
  }, [fail]);

  /** The SKU people know; when there is none, the marker plus the product name so rows can still be told apart. */
  const skuLabel = (x: { sku: string | null; name?: string | null }) => x.sku ?? (x.name ? `${t("common.no_sku")} · ${x.name}` : t("common.no_sku"));
  const supplierName = (id: string | null) => (id === null ? t("scenarios.none") : suppliers.find((s) => s.id === id)?.name ?? t("common.supplier_unnamed"));
  const setSupplier = (id: string, patch: Partial<SupplierForm>) =>
    setForm((f) => ({ ...f, suppliers: { ...f.suppliers, [id]: { ...(f.suppliers[id] ?? emptySupplier()), ...patch } } }));

  const shown = useRef<string | null>(null);                       // the scenario of the address: a late answer about another one is ignored
  const compute = async () => {
    setError(null);
    setNotice(null);
    const req = toRequest(form);
    if ("invalid" in req) {
      const field = t(`scenarios.field.${req.invalid}`, { defaultValue: t(`scenarios.supplier.${req.invalid}`, { defaultValue: req.invalid }) });
      const summary = req.supplier ? t("scenarios.invalid_for", { field, supplier: supplierName(req.supplier) }) : t("scenarios.invalid", { field });
      const id = req.supplier ? `sc-${req.supplier}-${req.invalid}` : req.invalid === "name" ? "sc-name" : req.invalid === "budget" ? "sc-budget" : "sc-sl";
      fe.flag({ [id]: req.invalid === "name" ? t("ui.form.required") : summary });
      setError(summary);
      return;
    }
    setBusy(true);
    try {
      const made = await api.createScenario(req.body, key);
      shown.current = made.id;
      setParams({ [SCENARIO]: made.id }, { replace: true });                    // how the lines of the previous one were viewed goes away
      setDetail(made);
      setKey(crypto.randomUUID());                         // a new key per submitted scenario; retries of the same click reuse it
      await loadList();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  };

  const fetchDetail = async (id: string) => {
    setError(null);
    setNotice(null);
    try {
      const got = await api.getScenario(id);
      if (shown.current === id) setDetail(got);
    } catch (err) {
      if (shown.current !== id) return;
      setDetail(null);
      fail(err);
    }
  };

  const linked = params.get(SCENARIO);
  const open = (id: string) => (id === linked ? void fetchDetail(id) : setParams({ [SCENARIO]: id }, { replace: true }));
  const ready = screen.state === "loaded";
  useEffect(() => {
    if (!ready || shown.current === linked) return;           // the address says which scenario is open
    shown.current = linked;
    if (linked) void fetchDetail(linked);
    else setDetail(null);
  }, [ready, linked]);

  const promote = async () => {
    if (!detail) return;
    setError(null);
    try {
      const res = await api.promoteScenario(detail.id);
      const fresh = await api.getScenario(detail.id);
      setDetail((d) => (d?.id === fresh.id ? fresh : d));
      await loadList();
      setNotice(t("scenarios.promoted", { week: res.week }) + (res.superseded.length > 0 ? ` ${t("scenarios.promoted_superseded")}` : ""));
    } catch (err) {
      fail(err);
    }
  };

  const s = detail?.summary ?? null;
  const dirty = editable && JSON.stringify(form) !== JSON.stringify(emptyForm());

  const blocked = renderScreenState(screen, { skeletonLines: 3 });
  if (blocked) {
    return (
      <Card aria-labelledby="scenarios-title">
        <h2 id="scenarios-title">{t("scenarios.title")}</h2>
        {blocked}
      </Card>
    );
  }

  return (
    <section aria-labelledby="scenarios-title">
      <ConfirmDialog
        open={confirmingPromote && detail !== null}
        title={t("scenarios.confirm.promote.title")}
        objectLabel={detail?.name ?? ""}
        effect={t("scenarios.confirm.promote.effect")}
        confirmLabel={t("scenarios.promote")}
        onCancel={() => setConfirmingPromote(false)}
        onConfirm={() => {
          setConfirmingPromote(false);
          void promote();
        }}
      />
      <UnsavedChangesPrompt dirty={dirty} />
      <h2 id="scenarios-title" className="mmi-visually-hidden">{t("scenarios.title")}</h2>
      <p className="mmi-muted">{t("scenarios.subtitle")}</p>
      {error && <p role="alert" className="mmi-error">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!editable && <p>{t("scenarios.read_only")}</p>}

      <div className="mmi-split">
        <div className="mmi-split__aside">
      {editable && (
        <Card as="form" id="scenario-form" className="mmi-mb-4" onSubmit={(e) => { e.preventDefault(); void compute(); }} aria-label={t("scenarios.new")}>
          <h3>{t("scenarios.new")}</h3>
          <div className="mmi-cluster mmi-cluster--top">
            <FormField id="sc-name" label={t("scenarios.name")} value={form.name} error={fe.errors["sc-name"]} onChange={(v) => { setForm({ ...form, name: v }); fe.clear("sc-name"); }} />
            <FormField id="sc-budget" label={t("scenarios.budget")} inputMode="decimal" value={form.budget} error={fe.errors["sc-budget"]} onChange={(v) => { setForm({ ...form, budget: v }); fe.clear("sc-budget"); }} />
            <FormField id="sc-sl" label={t("scenarios.service_level")} inputMode="decimal" value={form.service_level_pp} error={fe.errors["sc-sl"]} onChange={(v) => { setForm({ ...form, service_level_pp: v }); fe.clear("sc-sl"); }} />
          </div>
          <h4>{t("scenarios.suppliers")}</h4>
          <p>{t("scenarios.blank_means_no_change")}</p>
          {suppliers.map((sp) => {
            const cur = form.suppliers[sp.id] ?? emptySupplier();
            return (
              <fieldset className="mmi-mb-3" key={sp.id}>
                <legend>{sp.name}</legend>
                <label>
                  <input type="checkbox" checked={cur.disabled} onChange={(e) => setSupplier(sp.id, { disabled: e.target.checked })} /> {t("scenarios.supplier.disabled")}
                </label>
                <div className="mmi-cluster mmi-cluster--top">
                  {SUPPLIER_FIELDS.map((f) => (
                    <FormField key={f} id={`sc-${sp.id}-${f}`} label={t(`scenarios.supplier.${f}`)} inputMode={f.endsWith("days") || f.endsWith("qty") || f === "pack_multiple" ? "numeric" : "decimal"}
                      value={cur[f]} disabled={cur.disabled} error={fe.errors[`sc-${sp.id}-${f}`]} onChange={(v) => { setSupplier(sp.id, { [f]: v }); fe.clear(`sc-${sp.id}-${f}`); }} />
                  ))}
                </div>
              </fieldset>
            );
          })}
          <PageActions>
            <Button type="submit" form="scenario-form" disabled={busy}>{busy ? t("scenarios.computing") : t("scenarios.compute")}</Button>
          </PageActions>
        </Card>
      )}

      <Card as="div">
      <h3>{t("scenarios.list")}</h3>
      {list.length === 0 ? <EmptyState title={t("scenarios.list_empty")} hint="" /> : (
        <DataTable id="escenarios"
          ariaLabel={t("scenarios.list")}
          rows={list}
          rowKey={(r) => r.id}
          columns={[
            { id: "name", header: t("scenarios.name"), cell: (r) => r.name, sortValue: (r) => r.name },
            { id: "status", header: t("common.status"), cell: (r) => <StatusBadge domain="scenario" code={r.status} />, sortValue: (r) => r.status },
            { id: "delta", header: t("scenarios.col.delta"), cell: (r) => (r.delta_total === null ? "—" : formatCurrencyEUR(r.delta_total)), sortValue: (r) => (r.delta_total === null ? null : Number(r.delta_total)), align: "end" },
            { id: "date", header: t("common.date"), cell: (r) => formatDateTime(r.created_at), sortValue: (r) => r.created_at },
            { id: "open", header: "", cell: (r) => <Button variant="secondary" onClick={() => void open(r.id)} aria-label={`${t("scenarios.open")} ${r.name}`}>{t("scenarios.open")}</Button> },
          ]}
        />
      )}
      </Card>

        </div>
        <div className="mmi-split__main">
      {detail && s && (
        <Card as="article" aria-label={detail.name}>
          <h3>{detail.name} — {t(`scenarios.status.${detail.status}`)}</h3>
          <VersionsUsed dataset={detail.input_versions?.dataset} forecastRun={detail.input_versions?.forecast_run} />
          <h4>{t("scenarios.compare")}</h4>
          <DataTable id="comparacion"
            ariaLabel={t("scenarios.compare")}
            hideToolbar
            rowKey={(r) => r.metric}
            rows={[
              { metric: t("scenarios.metric.total"), baseline: formatCurrencyEUR(s.baseline.total), scenario: formatCurrencyEUR(s.scenario.total) },
              { metric: t("scenarios.metric.over"), baseline: formatCurrencyEUR(s.baseline.over_budget), scenario: formatCurrencyEUR(s.scenario.over_budget) },
              { metric: t("scenarios.metric.lines"), baseline: formatNumber(s.baseline.lines), scenario: formatNumber(s.scenario.lines) },
              ...(s.scenario.utilisation === null ? [] : [{ metric: t("scenarios.col.utilisation"), baseline: "—", scenario: formatPercent(s.scenario.utilisation) }]),
            ]}
            columns={[
              { id: "metric", header: t("scenarios.col.metric"), cell: (r) => r.metric },
              { id: "baseline", header: t("scenarios.col.baseline"), cell: (r) => r.baseline, align: "end" },
              { id: "scenario", header: t("scenarios.col.scenario"), cell: (r) => r.scenario, align: "end" },
            ]}
          />
          <p><strong>{t("scenarios.delta", { value: formatCurrencyEUR(s.delta_total) })}</strong></p>
          {s.infeasible && (
            <div role="alert">
              <p>{t("scenarios.infeasible", { over: formatCurrencyEUR(s.infeasible.over_by) })}</p>
              {s.infeasible.clinical_critical_skus.length > 0 && <p>{t("scenarios.critical", { ids: s.infeasible.clinical_critical_skus.map((k) => k ?? t("common.no_sku")).join(", ") })}</p>}
            </div>
          )}

          <h4>{t("scenarios.changes")}</h4>
          {s.changes.length === 0 ? <p>{t("scenarios.changes_none")}</p> : (
            <ul>
              {s.changes.map((c) => (
                <li key={`${c.sku}-${c.supplier_before}-${c.supplier_after}`}>
                  {t("scenarios.change_row", {
                    sku: skuLabel(c), from: supplierName(c.supplier_before), to: supplierName(c.supplier_after), qb: c.qty_before, qa: c.qty_after,
                    reasons: c.reasons.map((r) => t(reasonKey(r), { defaultValue: r })).join(", "),
                  })}
                </li>
              ))}
            </ul>
          )}

          <h4>{t("scenarios.binding")}</h4>
          <ul>
            {s.binding.map((b, i) => {
              const { kind, supplier } = constraintLabel(b.key);
              const name = supplier ? supplierName(supplier) : "";
              return <li key={i}>{t(`scenarios.binding.${kind}`, { supplier: name, status: t(`scenarios.binding.status.${b.params.status ?? "shortfall"}`, { defaultValue: "" }), defaultValue: b.key })}</li>;
            })}
          </ul>

          <h4>{t("scenarios.sensitivity")}</h4>
          {detail.sensitivity.length === 0 ? <p>{t("scenarios.sensitivity_none")}</p> : (
            <ul>
              {detail.sensitivity.map((x) => {
                const { kind, supplier } = constraintLabel(x.constraint_key);
                const what = t(`scenarios.binding.${kind}`, { supplier: supplier ? supplierName(supplier) : "", status: "", defaultValue: x.constraint_key });
                return <li key={x.constraint_key}>{t("scenarios.sensitivity_row", { what, delta: formatCurrencyEUR(x.delta), impact: formatCurrencyEUR(x.cost_impact) })}</li>;
              })}
            </ul>
          )}

          <ScenarioOrders key={detail.id} detail={detail} supplierName={supplierName} />

          <div className="mmi-cluster mmi-cluster--top mmi-mt-3">
            {editable && detail.status === "ready" && <Button variant="secondary" onClick={() => setConfirmingPromote(true)}>{t("scenarios.promote")}</Button>}
            {canExportScenario(userRoles) && (
              <>
                <a href={`/api/scenarios/${detail.id}/export?format=csv`} download className="mmi-button mmi-button--secondary">{t("scenarios.export_csv")}</a>
                <a href={`/api/scenarios/${detail.id}/export?format=xlsx`} download className="mmi-button mmi-button--secondary">{t("scenarios.export_xlsx")}</a>
              </>
            )}
          </div>
        </Card>
      )}
        </div>
      </div>
    </section>
  );
};
