import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api, ApiError, errorMessage, SeedDataset, SeedDryRun, SeedJob, SeedUpload, SeedValidation } from "../../api/client";
import { formatCurrencyEUR, formatDateTime, formatNumber } from "../../i18n/formatters";
import { FormField } from "../../ui/FormField";
import { ALL_FIELDS, canImport, canSelfActivate, detailProblem, fileProblem, hasLiveJob, isQueued, kindMix, MAX_DETAIL, missingFields, REQUIRED_FIELDS, ROLLBACK_REASONS, SELF_ACTIVATION_REASONS, setMapping, tidyDetail } from "./importsModel";
import { QuarantineTable } from "./QuarantineTable";
import { StatusBadge } from "../../ui/StatusBadge";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { EmptyState } from "../../ui/EmptyState";
import { useActionNotice } from "../../ui/NoticeProvider";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { Card } from "../../ui/Card";
import { Button } from "../../ui/Button";
import { UnsavedChangesPrompt } from "../../ui/UnsavedChangesPrompt";
import { PageActions } from "../../ui/PageActions";
import { AddressNotice } from "../../ui/AddressNotice";
import { DataTable } from "../../ui/DataTable";
import { Icon } from "../../ui/Icon";

interface Props {
  userRoles: string[];
}

const MAX_BYTES = 5 * 1024 * 1024;
const loadDatasets = async (): Promise<SeedDataset[]> => (await api.getSeedDatasets()).datasets;

/** A labelled pick-list of reason codes; the Spanish text of each code is `<prefix>.<code>`. */
const ReasonSelect: React.FC<{ id: string; label: string; value: string; onChange: (code: string) => void; codes: readonly string[]; prefix: string }> = ({ id, label, value, onChange, codes, prefix }) => {
  const { t } = useTranslation();
  return (
    <div className="mmi-field">
      <label htmlFor={id} className="mmi-field__label">
        {label}
      </label>
      <select id={id} className="mmi-input" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{t("imports.reason.choose")}</option>
        {codes.map((c) => (
          <option key={c} value={c}>
            {t(`${prefix}.${c}`)}
          </option>
        ))}
      </select>
    </div>
  );
};

/** The dataset whose set-aside rows are open: a link shows them again. */
const DATASET = "conjunto";

export const ImportScreen: React.FC<Props> = ({ userRoles }) => {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const screen = useScreenLoad(loadDatasets);
  const datasets = screen.data ?? [];
  const loadList = screen.retry;
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [upload, setUpload] = useState<SeedUpload | null>(null);
  const [map, setMap] = useState<Record<string, string>>({});
  const [validation, setValidation] = useState<SeedValidation | null>(null);
  const [dry, setDry] = useState<SeedDryRun | null>(null);
  const [ack, setAck] = useState(false);
  const [activateCode, setActivateCode] = useState("");
  const [activateDetail, setActivateDetail] = useState("");
  const [rollbackCode, setRollbackCode] = useState("");
  const [rollbackDetail, setRollbackDetail] = useState("");
  const [jobs, setJobs] = useState<SeedJob[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<"activate" | "rollback" | "reject" | null>(null);
  const [notice, setNotice] = useActionNotice();
  const canEdit = canImport(userRoles);

  const fail = useCallback((err: unknown) => setError(errorMessage(err, t("common.error"))), [t]);
  const loadJobs = useCallback(async () => {
    try {
      setJobs((await api.getSeedJobs()).jobs);
    } catch (err) {
      fail(err);
    }
  }, [fail]);
  const loaded = screen.state === "loaded";
  useEffect(() => {
    if (loaded) void loadJobs();                            // the jobs belong to a screen that loaded (also after a retry)
  }, [loaded, loadJobs]);
  const live = hasLiveJob(jobs);
  useEffect(() => {
    if (!live) return;
    const timer = setInterval(() => {                       // while something runs in the background, refresh its status
      void loadJobs();
      void loadList();
    }, 5000);
    return () => clearInterval(timer);
  }, [live, loadJobs, loadList]);

  const clear = () => {
    setError(null);
    setNotice(null);
  };

  const doUpload = async () => {
    clear();
    if (!file) return;
    const problem = fileProblem(file.name, file.size, MAX_BYTES);
    if (problem) return setError(t(problem === "type" ? "imports.refused_type" : "imports.refused_size"));
    try {
      const r = await api.uploadSeed(file, name);
      setUpload(r);
      setParams({}, { replace: true });
      setMap(r.suggested_mapping);
      setValidation(null);
      setDry(null);
      setAck(false);
      setNotice(t("imports.uploaded", { rows: r.row_count }));
      await loadList();
    } catch (err) {
      fail(err);
    }
  };

  const doValidate = async () => {
    clear();
    if (!upload) return;
    try {
      const v = await api.validateSeed(upload.id, map);
      if (isQueued(v)) {
        setNotice(t("imports.background", { rows: v.rows, limit: v.background_over_rows }));
        setValidation(null);
        await loadJobs();
        return;
      }
      setValidation(v);
      setParams({ [DATASET]: upload.id }, { replace: true });
      setDry(null);
      await loadList();
    } catch (err) {
      fail(err);
    }
  };

  const doDry = async () => {
    clear();
    if (!upload) return;
    try {
      setDry(await api.dryRunSeed(upload.id));
    } catch (err) {
      fail(err);
    }
  };

  const doActivate = async () => {
    clear();
    if (!upload) return;
    try {
      await api.activateSeed(upload.id, ack, activateCode ? { code: activateCode, detail: tidyDetail(activateDetail) } : undefined);
      setNotice(t("imports.activated"));
      setActivateCode("");
      setActivateDetail("");
      setUpload(null);
      setParams({}, { replace: true });
      setValidation(null);
      setDry(null);
      await loadList();
    } catch (err) {
      if (err instanceof ApiError && err.code === "import_self_approval" && canSelfActivate(userRoles)) setError(t("imports.self_approval_admin"));
      else fail(err);
    }
  };

  const doReject = async () => {
    clear();
    if (!upload) return;
    try {
      await api.rejectSeed(upload.id);
      setUpload(null);
      setParams({}, { replace: true });
      setValidation(null);
      await loadList();
    } catch (err) {
      fail(err);
    }
  };

  const doRollback = async () => {
    clear();
    try {
      await api.rollbackSeed({ code: rollbackCode, detail: tidyDetail(rollbackDetail) });
      setRollbackCode("");
      setRollbackDetail("");
      setNotice(t("imports.rolled_back"));
      await loadList();
    } catch (err) {
      fail(err);
    }
  };

  const missing = missingFields(map);

  const dirty = canEdit && upload !== null;
  const asked = params.get(DATASET);
  const linked = datasets.find((d) => d.id === asked);
  const linkedOpen = canEdit && linked !== undefined && !(validation && linked.id === upload?.id);      // the rows of the file being validated are in its own card

  const blocked = renderScreenState(screen, { skeletonLines: 3 });
  if (blocked) {
    return (
      <section aria-labelledby="imports-title">
        <Card as="div">
          <h2 id="imports-title">{t("imports.title")}</h2>
          <p className="mmi-muted">{t("imports.subtitle")}</p>
          {blocked}
        </Card>
      </section>
    );
  }

  return (
    <section aria-labelledby="imports-title">
      <UnsavedChangesPrompt dirty={dirty} />
      <ConfirmDialog
        open={confirming !== null}
        tone={confirming === "reject" ? "danger" : "default"}
        title={confirming === "rollback" ? t("imports.confirm.rollback.title") : confirming === "reject" ? t("imports.confirm.reject.title") : t("imports.confirm.activate.title")}
        {...(confirming === "activate" && validation ? { objectLabel: t("imports.confirm.activate.object", { accepted: validation.accepted }) } : {})}
        {...(confirming === "reject" && file ? { objectLabel: t("imports.confirm.reject.object", { name: file.name }) } : {})}
        effect={confirming === "rollback" ? t("imports.confirm.rollback.effect") : confirming === "reject" ? t("imports.confirm.reject.effect") : t("imports.confirm.activate.effect")}
        confirmLabel={confirming === "rollback" ? t("imports.rollback") : confirming === "reject" ? t("imports.reject") : t("imports.activate")}
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          const kind = confirming;
          setConfirming(null);
          if (kind === "activate") void doActivate();
          if (kind === "rollback") void doRollback();
          if (kind === "reject") void doReject();
        }}
      />
      <Card as="div">
        <h2 id="imports-title">{t("imports.title")}</h2>
        <p className="mmi-muted">{t("imports.subtitle")}</p>
        {!linkedOpen && !validation && <AddressNotice known={[DATASET]} unresolved={asked && !linked ? [DATASET] : []} />}
        {error && <p role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        {!canEdit && <p className="mmi-muted">{t("imports.read_only")}</p>}

        {canEdit && (
          <>
            <h3>{t("imports.step.template")}</h3>
            <div className="mmi-actions">
              <a className="mmi-button mmi-button--secondary" href="/api/imports/template?format=csv" download>
                {t("imports.template_csv")}
              </a>
              <a className="mmi-button mmi-button--secondary" href="/api/imports/template?format=xlsx" download>
                {t("imports.template_xlsx")}
              </a>
            </div>

            <h3>{t("imports.step.upload")}</h3>
            <p className="mmi-muted">{t("imports.limits", { mb: MAX_BYTES / (1024 * 1024) })}</p>
            <div className="mmi-cluster">
              <div className="mmi-stack">
                <label htmlFor="imp-file">{t("imports.file")}</label>
                <input id="imp-file" type="file" accept=".csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              </div>
              <FormField id="imp-name" label={t("imports.name")} value={name} onChange={setName} />
              <PageActions>
                <Button variant={upload ? "secondary" : "primary"} disabled={!file} onClick={() => void doUpload()}>
                  {t("imports.upload")}
                </Button>
              </PageActions>
            </div>
          </>
        )}
      </Card>

      {canEdit && upload && (
        <Card as="div">
          {upload.duplicate_of && <p role="note">{t("imports.duplicate")}</p>}
          <h3>{t("imports.step.map")}</h3>
          <p className="mmi-muted">{t("imports.mapping.count", { total: formatNumber(upload.headers.length), used: formatNumber(Object.keys(map).length) })}</p>
          <DataTable
            id="importacion-columnas"
            ariaLabel={t("imports.step.map")}
            rows={upload.headers}
            rowKey={(h) => h}
            columns={[
              { id: "header", header: t("imports.mapping.header"), cell: (h) => h },
              {
                id: "field",
                header: t("imports.mapping.field"),
                cell: (h) => (
                  <select aria-label={`${t("imports.mapping.field")}: ${h}`} value={map[h] ?? ""} onChange={(e) => setMap(setMapping(map, h, e.target.value))}>
                    <option value="">{t("imports.mapping.none")}</option>
                    {ALL_FIELDS.map((f) => (
                      <option key={f} value={f}>
                        {t(`imports.field.${f}`)}
                      </option>
                    ))}
                  </select>
                ),
              },
              { id: "use", header: t("imports.mapping.use"), cell: (h) => (REQUIRED_FIELDS as readonly string[]).includes(map[h] ?? "") && <StatusBadge domain="tag" code="required" /> },
            ]}
          />
          {missing.length > 0 && (
            <ul className="mmi-missing-list" aria-label={t("imports.mapping.use")}>
              {missing.map((f) => (
                <li key={f}>
                  <Icon name="error" />
                  {t("imports.mapping.missing_one", { field: t(`imports.field.${f}`) })}
                </li>
              ))}
            </ul>
          )}
          {missing.length > 0 && <p role="alert" id="imp-missing">{t("imports.mapping.missing", { fields: missing.map((f) => t(`imports.field.${f}`)).join(", ") })}</p>}

          <h4>{t("imports.preview")}</h4>
          <p className="mmi-muted">{t("imports.preview_count", { shown: formatNumber(upload.preview.length), total: formatNumber(upload.row_count) })}</p>
          <DataTable
            id="importacion-muestra"
            ariaLabel={t("imports.preview")}
            rows={upload.preview.map((values, position) => ({ values, position }))}
            rowKey={(row) => row.position}
            columns={Object.values(map).map((f) => ({ id: f, header: t(`imports.field.${f}`), cell: (row: { values: Record<string, string> }) => row.values[f] ?? "", ...(f === "quantity" ? { align: "end" as const } : {}) }))}
          />

          <h3>{t("imports.step.validate")}</h3>
          <div className="mmi-actions">
            <Button variant={validation ? "secondary" : "primary"} disabled={missing.length > 0} {...(missing.length > 0 ? { "aria-describedby": "imp-missing" } : {})} onClick={() => void doValidate()}>
              {t("imports.validate")}
            </Button>
            <Button variant="secondary" onClick={() => setConfirming("reject")}>
              {t("imports.reject")}
            </Button>
          </div>
        </Card>
      )}

      {linkedOpen && (
        <Card as="div">
          <h3>{t("imports.quarantine")}</h3>
          <p>{`v${linked.version} · ${linked.name}`}</p>
          <QuarantineTable key={linked.id} datasetId={linked.id} round={0} />
          <div className="mmi-actions">
            <Button variant="secondary" onClick={() => setParams({}, { replace: true })}>{t("imports.quarantine_close")}</Button>
          </div>
        </Card>
      )}

      {canEdit && validation && upload && (
        <Card as="div">
          <p role="status">{t("imports.validated", { accepted: validation.accepted, quarantined: validation.quarantined, origin: t(`imports.origin.${validation.origin}`) })}</p>
          <h4>{t("imports.quarantine")}</h4>
          {validation.quarantined === 0 ? (
            <p>{t("imports.quarantine_none")}</p>
          ) : (
            <>
              {!linkedOpen && <QuarantineTable datasetId={upload.id} round={validation} />}
              <div className="mmi-actions">
                <a className="mmi-button mmi-button--secondary" href={`/api/imports/${upload.id}/quarantine?format=csv`} download>
                  {t("imports.download_csv")}
                </a>
                <a className="mmi-button mmi-button--secondary" href={`/api/imports/${upload.id}/quarantine?format=xlsx`} download>
                  {t("imports.download_xlsx")}
                </a>
              </div>
            </>
          )}

          <h3>{t("imports.step.dryrun")}</h3>
          <Button variant="secondary" onClick={() => void doDry()}>
            {t("imports.dryrun")}
          </Button>
          {dry && (
            <div role="region" aria-label={t("imports.step.dryrun")}>
              <p>{t("imports.dryrun_rows", dry.rows)}</p>
              <p>{t("imports.dryrun_gain", { count: dry.variants_gaining_history.length })}</p>
              <p>{t("imports.dryrun_sparse", { count: dry.skipped_sparse.length })}</p>
              {dry.overlap && (dry.overlap.days > 0 ? <p role="note">{t("imports.dryrun_overlap", dry.overlap)}</p> : <p>{t("imports.dryrun_overlap_none")}</p>)}
              {dry.backtest.status === "ok" ? (
                <div>
                  <p>{t("imports.dryrun_backtest_title", { basis: t(`imports.dryrun_basis.${dry.backtest.basis === "actual_demand_only" ? "actual" : "active"}`) })}</p>
                  <ul>
                    <li>{t("imports.dryrun_backtest_before", { variants: dry.backtest.before.variants, cost: formatCurrencyEUR(dry.backtest.before.cost) })}</li>
                    <li>{t("imports.dryrun_backtest_after", { variants: dry.backtest.after.variants, cost: formatCurrencyEUR(dry.backtest.after.cost) })}</li>
                    <li>{t("imports.dryrun_backtest_delta", { value: formatCurrencyEUR(dry.backtest.delta_cost ?? "0") })}</li>
                  </ul>
                  <p className="mmi-muted">{t("imports.dryrun_backtest_note")}</p>
                </div>
              ) : (
                <p className="mmi-muted">{t("imports.dryrun_backtest_insufficient")}</p>
              )}
            </div>
          )}

          <h3>{t("imports.step.activate")}</h3>
          {upload.duplicate_of && (
            <label>
              <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> {t("imports.acknowledge_duplicate")}
            </label>
          )}
          {canSelfActivate(userRoles) && (
            <>
              <ReasonSelect id="imp-activate-reason" label={t("imports.reason.activate_label")} value={activateCode} onChange={setActivateCode} codes={SELF_ACTIVATION_REASONS} prefix="imports.reason.activate" />
              <FormField id="imp-activate-detail" label={t("imports.reason.detail", { max: MAX_DETAIL })} value={activateDetail} onChange={setActivateDetail} maxLength={MAX_DETAIL} />
            </>
          )}
          <Button disabled={validation.accepted === 0} onClick={() => setConfirming("activate")}>
            {t("imports.activate")}
          </Button>
        </Card>
      )}

      <Card as="div">
        <h3>{t("imports.jobs")}</h3>
        <Button variant="secondary" onClick={() => void loadJobs()}>
          {t("imports.jobs_refresh")}
        </Button>
        {jobs.length === 0 ? (
          <p>{t("imports.jobs_empty")}</p>
        ) : (
          <DataTable id="importaciones"
            ariaLabel={t("imports.jobs")}
            rows={jobs}
            rowKey={(j) => j.id}
            columns={[
              { id: "dataset", header: t("imports.job.col.dataset"), cell: (j) => `v${j.version} · ${j.name}`, sortValue: (j) => j.name },
              { id: "stage", header: t("imports.job.col.stage"), cell: (j) => t(`imports.job.stage.${j.stage}`, { defaultValue: j.stage }), sortValue: (j) => j.stage },
              { id: "state", header: t("imports.job.col.state"), cell: (j) => t(`imports.job.state.${j.state}`), sortValue: (j) => j.state },
              { id: "queued", header: t("imports.job.col.queued"), cell: (j) => (j.queued_at ? formatDateTime(j.queued_at) : "—"), sortValue: (j) => j.queued_at ?? null },
              { id: "finished", header: t("imports.job.col.finished"), cell: (j) => (j.finished_at ? formatDateTime(j.finished_at) : "—"), sortValue: (j) => j.finished_at ?? null },
              { id: "error", header: t("imports.job.col.error"), cell: (j) => (j.error_key ? t(`errors.${j.error_key}`, { defaultValue: j.error_key }) : "—") },
            ]}
          />
        )}
      </Card>

      <Card as="div">
        <h3>{t("imports.datasets")}</h3>
        {datasets.length === 0 ? (
          <EmptyState title={t("imports.none")} hint="" />
        ) : (
          <DataTable id="conjuntos"
            ariaLabel={t("imports.datasets")}
            rows={datasets}
            rowKey={(d) => d.id}
            columns={[
              { id: "version", header: t("imports.col.version"), cell: (d) => d.version, sortValue: (d) => d.version, align: "end" },
              { id: "status", header: t("imports.col.status"), cell: (d) => <StatusBadge domain="import" code={d.status} />, sortValue: (d) => d.status },
              { id: "origin", header: t("imports.col.origin"), cell: (d) => t(`imports.origin.${d.origin}`), sortValue: (d) => d.origin },
              { id: "rows", header: t("imports.col.rows"), cell: (d) => formatNumber(d.accepted), sortValue: (d) => d.accepted, align: "end" },
              { id: "by", header: t("imports.col.by"), cell: (d) => d.uploader, sortValue: (d) => d.uploader },
              { id: "validated", header: t("imports.col.validated_by"), cell: (d) => d.validated_by ?? "—", sortValue: (d) => d.validated_by ?? "" },
              { id: "activated", header: t("imports.col.activated_by"), cell: (d) => (d.activated_by ? (d.self_activated ? t("imports.self_activated", { who: d.activated_by }) : d.activated_by) : "—"), sortValue: (d) => d.activated_by ?? "" },
              { id: "kinds", header: t("imports.col.kinds"), cell: (d) => kindMix(d.kinds, (k) => t(`imports.kind.${k}`, { defaultValue: k })) },
              { id: "reason", header: t("imports.col.rollback_reason"), cell: (d) => (d.rollback_reason_code ? [t(`imports.reason.rollback.${d.rollback_reason_code}`, { defaultValue: d.rollback_reason_code }), d.rollback_reason_detail].filter(Boolean).join(" · ") : "—") },
              ...(canEdit ? [{
                id: "quarantine", header: t("imports.quarantine"), cell: (d: (typeof datasets)[number]) => (d.quarantined === 0 ? "—" : (
                  <Button variant="secondary" small aria-label={t("imports.quarantine_open", { n: d.quarantined, version: d.version })} onClick={() => setParams({ [DATASET]: d.id }, { replace: true })}>
                    {formatNumber(d.quarantined)}
                  </Button>
                )),
              }] : []),
            ]}
          />
        )}
        {canEdit && datasets.some((d) => d.status === "active") && (
          <>
            <ReasonSelect id="imp-rollback-reason" label={t("imports.reason.rollback_label")} value={rollbackCode} onChange={setRollbackCode} codes={ROLLBACK_REASONS} prefix="imports.reason.rollback" />
            <FormField id="imp-rollback-detail" label={t("imports.reason.detail", { max: MAX_DETAIL })} value={rollbackDetail} onChange={setRollbackDetail} maxLength={MAX_DETAIL} />
            <Button variant="secondary" disabled={rollbackCode === "" || detailProblem(rollbackDetail)} onClick={() => setConfirming("rollback")}>
              {t("imports.rollback")}
            </Button>
          </>
        )}
      </Card>
    </section>
  );
};
