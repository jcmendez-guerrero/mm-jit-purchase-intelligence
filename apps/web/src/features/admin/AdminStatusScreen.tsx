import React, { useCallback, useState } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { AdminStatus, api, errorMessage, StatusCard, SyncKindStatus } from "../../api/client";
import { formatCurrencyEUR, formatDate, formatDateTime, formatNumber } from "../../i18n/formatters";
import { ageHours, canRerunJob, freshness, REPORT_OVERDUE_HOURS, STALE_AFTER_HOURS } from "./statusModel";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { useActionNotice } from "../../ui/NoticeProvider";
import { Button } from "../../ui/Button";
import { Card as Panel } from "../../ui/Card";
import { DataTable } from "../../ui/DataTable";

const SYNC_ORDER: SyncKindStatus["kind"][] = ["warehouses", "products", "variants", "movements", "lots", "supplier_costs"];   // FR-019

function syncProgress(r: SyncKindStatus, t: TFunction): string {
  return r.processed !== null && r.expected !== null ? t("admin.status.sync.of", { done: r.processed, total: r.expected }) : "—";
}

function Card<T>({ title, card, children }: { title: string; card: StatusCard<T>; children: (data: T) => React.ReactNode }) {
  const { t } = useTranslation();
  return (
    <Panel className="mmi-mb-4" aria-label={title}>
      <h4>{title}</h4>
      {card.ok ? children(card.data) : <p role="status">{t("admin.status.unavailable")}</p>}
    </Panel>
  );
}

export const AdminStatusScreen: React.FC = () => {
  const { t } = useTranslation();
  const [limitHours, setLimitHours] = useState(STALE_AFTER_HOURS);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useActionNotice();

  const loadStatus = useCallback(async (): Promise<AdminStatus> => {
    const status = await api.getAdminStatus();
    api.getOpsSettings().then((o) => setLimitHours(o.source_stale_hours)).catch(() => undefined);   // keeps the default if thresholds cannot be read
    return status;
  }, []);
  const screen = useScreenLoad(loadStatus);
  const status = screen.data;
  const load = screen.retry;

  const act = async (call: () => Promise<unknown>) => {
    setError(null);
    setNotice(null);
    try {
      await call();
      await load();
      setNotice(t("admin.status.rerun_done"));                 // after the reload, which would otherwise clear it
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };

  const blocked = renderScreenState(screen, { skeletonShape: "dashboard" });
  if (blocked || !status) return screen.state === "loading" ? <div className="mmi-admin-status-loading">{blocked}</div> : blocked;
  const now = new Date();
  const c = status.cost;
  return (
    <section className="mmi-mb-5" aria-labelledby="admin-status-title">
      <h3 id="admin-status-title">{t("admin.status.title")} <Button variant="secondary" onClick={() => void load()}>{t("admin.status.refresh")}</Button></h3>
      {error && <p role="alert" className="mmi-error">{error}</p>}
      {notice && <p role="status">{notice}</p>}

      <Card title={t("admin.status.freshness")} card={status.freshness}>
        {(f) => (
          <DataTable id="admin-frescura"
            ariaLabel={t("admin.status.freshness")}
            rows={[
              { key: "snapshots", last: f.stock_snapshots.latest_day, rows: f.stock_snapshots.rows, q: null as number | null },
              { key: "movements", last: f.movements.latest_at, rows: f.movements.rows, q: f.movements.quarantined },
              { key: "aggregates", last: f.aggregates.refreshed_at, rows: null as number | null, q: null as number | null },
            ]}
            rowKey={(r) => r.key}
            columns={[
              { id: "source", header: t("admin.status.source"), cell: (r) => t(`admin.status.source.${r.key}`) },
              { id: "last", header: t("admin.status.last"), cell: (r) => (r.last ? (r.last.length === 10 ? formatDate(r.last) : formatDateTime(r.last)) : "—") },
              { id: "rows", header: t("admin.status.rows"), cell: (r) => (r.rows === null ? "—" : formatNumber(r.rows)), align: "end" },
              { id: "quarantined", header: t("admin.status.quarantined"), cell: (r) => (r.q === null ? "—" : formatNumber(r.q)), align: "end" },
              { id: "state", header: t("common.status"), cell: (r) => t(`admin.status.${freshness(r.last, now, limitHours)}`) },
            ]}
          />
        )}
      </Card>

      <Card title={t("admin.status.sync.title")} card={status.freshness}>
        {(f) => {
          const rows = [...(f.sync ?? [])].sort((a, b) => SYNC_ORDER.indexOf(a.kind) - SYNC_ORDER.indexOf(b.kind));
          const lastReport = rows.map((r) => r.last_run_at ?? "").sort().pop() ?? "";
          const overdue = (ageHours(lastReport, now) ?? 0) > REPORT_OVERDUE_HOURS;
          return rows.length === 0 ? <p>{t("admin.status.sync.empty")}</p> : (
            <>
            {overdue && <p className="mmi-banner" role="status">{t("admin.status.sync.overdue", { fecha: formatDateTime(lastReport) })}</p>}
            <DataTable id="admin-sincronizacion"
              ariaLabel={t("admin.status.sync.title")}
              rows={rows}
              rowKey={(r) => r.kind}
              columns={[
                { id: "kind", header: t("admin.status.sync.kind"), cell: (r) => t(`quality.sync_issues.kinds.${r.kind}`) },
                { id: "state", header: t("common.status"), cell: (r) => t(`admin.status.sync.state.${r.state}`) },
                { id: "reason", header: t("admin.status.sync.reason"), cell: (r) => (r.reason ? t(`admin.status.sync.reasons.${r.reason}`) : "—") },
                { id: "progress", header: t("admin.status.sync.progress"), cell: (r) => syncProgress(r, t), align: "end" },
                { id: "review", header: t("admin.status.sync.in_review"), cell: (r) => formatNumber(r.in_review), align: "end" },
                { id: "attempt", header: t("admin.status.sync.last_attempt"), cell: (r) => (r.last_run_at ? formatDateTime(r.last_run_at) : "—") },
                { id: "success", header: t("admin.status.sync.last_success"), cell: (r) => (r.last_success_at ? formatDateTime(r.last_success_at) : t("admin.status.sync.never")) },
                { id: "first", header: t("admin.status.sync.first_load"), cell: (r) => t(r.first_load_done ? "admin.status.sync.first_done" : "admin.status.sync.first_pending") },
              ]}
            />
            </>
          );
        }}
      </Card>

      <Card title={t("admin.status.jobs")} card={status.import_jobs}>
        {(d) => d.jobs.length === 0 ? <p>{t("admin.status.jobs_empty")}</p> : (
          <DataTable id="admin-estimaciones"
            ariaLabel={t("admin.status.jobs")}
            rows={d.jobs}
            rowKey={(j) => j.id}
            columns={[
              { id: "dataset", header: t("admin.status.job.dataset"), cell: (j) => `${j.name} (v${j.version})`, sortValue: (j) => j.name },
              { id: "state", header: t("admin.status.job.state"), cell: (j) => t(`admin.status.job.state.${j.state}`), sortValue: (j) => j.state },
              { id: "error", header: t("admin.status.job.error"), cell: (j) => (j.error_key ? t(`errors.${j.error_key}`, { defaultValue: j.error_key }) : "—") },
              { id: "rerun", header: "", cell: (j) => canRerunJob(j.state) && <Button variant="secondary" onClick={() => void act(() => api.rerunImportJob(j.id))} aria-label={`${t("admin.status.rerun")} ${j.name}`}>{t("admin.status.rerun")}</Button> },
            ]}
          />
        )}
      </Card>

      <Card title={t("admin.status.runs")} card={status.model_runs}>
        {(d) => (
          <>
            {d.runs.length === 0 ? <p>{t("admin.status.runs_empty")}</p> : (
              <DataTable id="admin-ejecuciones"
                ariaLabel={t("admin.status.runs")}
                rows={d.runs}
                rowKey={(r) => r.id}
                columns={[
                  { id: "date", header: t("common.date"), cell: (r) => formatDateTime(r.started_at), sortValue: (r) => r.started_at },
                  { id: "status", header: t("common.status"), cell: (r) => t(`admin.status.run.status.${r.status}`, { defaultValue: r.status }), sortValue: (r) => r.status },
                  { id: "through", header: t("admin.status.run.through"), cell: (r) => formatDate(r.through_day), sortValue: (r) => r.through_day },
                  { id: "eligible", header: t("admin.status.run.eligible"), cell: (r) => `${formatNumber(r.eligible)} / ${formatNumber(r.total)}`, sortValue: (r) => r.eligible, align: "end" },
                  { id: "dataset", header: t("admin.status.run.dataset"), cell: (r) => (r.dataset_version_id ? r.dataset_version_id.slice(0, 8) : "—") },
                ]}
              />
            )}
            <Button variant="secondary" onClick={() => void act(() => api.rerunForecast())}>{t("admin.status.rerun_forecast")}</Button>
          </>
        )}
      </Card>

      <Card title={t("admin.status.policy")} card={status.policy_history}>
        {(rows) => rows.length === 0 ? <p>{t("admin.status.policy_empty")}</p> : (
          <DataTable id="admin-escrituras"
            ariaLabel={t("admin.status.policy")}
            rows={rows}
            rowKey={(r) => r.id}
            columns={[
              { id: "sku", header: t("admin.status.policy.sku"), cell: (r) => r.sku ?? t("admin.status.policy.sku_none"), sortValue: (r) => r.sku ?? "\uffff" },   // no SKU sorts last
              { id: "status", header: t("admin.status.policy.status"), cell: (r) => t(`admin.status.policy.status.${r.status}`, { defaultValue: r.status }), sortValue: (r) => r.status },
            ]}
          />
        )}
      </Card>

      <Card title={t("admin.status.mirror")} card={status.role_mirror}>
        {(m) => <p>{t("admin.status.mirror_text", { pending: m.pending, failed: m.failed, minutes: Math.ceil(m.oldest_pending_seconds / 60) })}</p>}
      </Card>

      <Panel className="mmi-mb-4" aria-label={t("admin.status.cost")}>
        <h4>{t("admin.status.cost")}</h4>
        <p>{t("admin.status.cost_limits", { budget: formatCurrencyEUR(c.budget_eur) })}</p>
        <p>{t("admin.status.guardrails", { min: c.guardrails.min_replicas, max: c.guardrails.max_replicas, par: c.guardrails.job_parallelism })}</p>
      </Panel>
    </section>
  );
};
