import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, type LinePage, type PageRequest, Proposal, ProposalLine, ProposalSummary } from "../../api/client";
import { formatCurrencyEUR, formatDate, formatNumber } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { DataTable, type Column } from "../../ui/DataTable";
import { FigureCard } from "../../ui/FigureCard";
import { PageActions } from "../../ui/PageActions";
import { StatusBadge } from "../../ui/StatusBadge";
import { Tabs } from "../../ui/Tabs";
import { UnsavedChangesPrompt } from "../../ui/UnsavedChangesPrompt";
import { useTableView } from "../../ui/useTableView";
import { canRegister } from "../orders/ordersModel";
import { BudgetNotice } from "./BudgetNotice";
import { ProposalLineExplanation } from "./ProposalLineExplanation";
import { SupplierOrderForm } from "./SupplierOrderForm";
import { VersionsUsed } from "./VersionsUsed";
import { canApprove, canConfirmOrder, canEditLines, canExport, canSubmit, parseQty } from "./proposalModel";

type Action = (p: Proposal) => Promise<unknown>;

interface Props {
  /** Read without its lines: they come in pages. */
  proposal: Proposal;
  userRoles: string[];
  /** The version in force of the same week, when this one was superseded. */
  newer: ProposalSummary | undefined;
  onSelect: (id: string) => void;
  /** Runs an action against the version on screen and then reads the proposal again. */
  act: (run: Action) => Promise<void>;
  onLineSaved: (line: ProposalLine, saved: Proposal) => void;
  onError: (err: unknown) => void;
  skuFilter?: string | undefined;
  onClearSku?: (() => void) | undefined;
  backAction?: React.ReactNode;
}

const ALL = "todas";

export const ProposalDetail: React.FC<Props> = ({ proposal, userRoles, newer, onSelect, act, onLineSaved, onError, skuFilter, onClearSku, backAction }) => {
  const { t } = useTranslation();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<"submit" | "approve" | null>(null);
  const [ordering, setOrdering] = useState<{ supplierId: string; lines: ProposalLine[] } | null>(null);
  const why = useRef<HTMLHeadingElement>(null);
  useEffect(() => why.current?.focus(), [open]);

  const load = useCallback(
    (q: PageRequest) => api.getPage<LinePage<ProposalLine>>(`/proposals/${encodeURIComponent(proposal.id)}/lines`, { ...q, ...(skuFilter ? { sku: skuFilter } : {}) }),
    [proposal.id, skuFilter],
  );
  const [counts, setCounts] = useState<LinePage<ProposalLine>["supplier_counts"]>([]);
  const view = useTableView<LinePage<ProposalLine>>({
    id: "lineas",
    load,
    sorts: ["sku", "name", "qty", "unit_cost", "total", "risk"],
    search: !skuFilter,
    filters: skuFilter
      ? []
      : [
          { param: "proveedor", query: "supplier_id", label: t("common.supplier"), options: counts.map((c) => ({ value: c.supplier_id, label: c.supplier_name ?? "—" })) },
          { param: "riesgo", query: "risk", label: t("proposals.risk"), options: ["low", "medium", "high"].map((c) => ({ value: c, label: t(`proposals.risk.${c}`) })) },
          { param: "modificada", query: "modified", label: t("proposals.modified"), options: ["true", "false"].map((c) => ({ value: c, label: t(`proposals.modified.${c}`) })) },
        ],
  });
  const answered = view.answer?.supplier_counts;
  if (answered && answered !== counts) setCounts(answered);

  const run = async (action: Action) => {
    await act(action);
    view.refresh();
  };
  const saveQty = (line: ProposalLine) =>
    run(async (p) => {
      const qty = parseQty(drafts[line.id] ?? "");
      if (qty === null) throw new ApiError(422, "invalid_quantity");
      onLineSaved(line, await api.editProposalLine(p.id, line.id, qty, p.version));
      setDrafts((d) => Object.fromEntries(Object.entries(d).filter(([id]) => id !== line.id)));      // the other half-typed quantities stay
    });
  const startOrder = async (supplierId: string) => {
    try {
      const whole = await api.getProposal(proposal.id, "all");          // the buyer records every line of the supplier, not one page of them
      setOrdering({ supplierId, lines: whole.lines.filter((l) => l.supplier_id === supplierId) });
    } catch (err) {
      onError(err);
    }
  };

  const editable = canEditLines(userRoles, proposal.status);
  const supplier = view.values.proveedor;
  const group = proposal.supplier_groups.find((g) => g.supplier_id === supplier);
  const toConfirm = canConfirmOrder(userRoles, proposal.status) ? proposal.supplier_groups.filter((g) => !g.confirmed_at && (!supplier || g.supplier_id === supplier)) : [];
  const orderGroup = proposal.supplier_groups.find((g) => g.supplier_id === ordering?.supplierId);
  const explained = view.answer?.items.find((l) => l.id === open);
  const skuOf = (l: ProposalLine) => l.sku ?? t("proposals.line.no_sku");
  const nameOf = (l: ProposalLine) => l.product_name ?? t("proposals.line.no_name");

  const columns: Column<ProposalLine>[] = [
    { id: "sku", header: t("common.variant"), cell: (l) => <strong>{skuOf(l)}</strong> },
    {
      id: "name",
      header: t("common.product"),
      cell: (l) => (
        <>
          {nameOf(l)}
          {l.manual_override && <span role="note"> · {t("proposals.warning.manual")}</span>}
          {l.explanation.forecast_basis === "imported_estimates" && <span role="note"> <StatusBadge domain="tag" code="estimate" /></span>}
        </>
      ),
    },
    ...(supplier ? [] : [{ id: "supplier", header: t("common.supplier"), cell: (l: ProposalLine) => l.supplier_name ?? "—" }]),
    {
      id: "qty",
      header: t("common.quantity"),
      align: "end",
      cell: (l) =>
        editable ? (
          <>
            <input type="text" inputMode="numeric" aria-label={t("proposals.qty_input", { product: nameOf(l) })} value={drafts[l.id] ?? String(l.qty)} onChange={(ev) => setDrafts({ ...drafts, [l.id]: ev.target.value })} />
            {drafts[l.id] !== undefined && drafts[l.id] !== String(l.qty) && (
              <Button variant="secondary" small onClick={() => void saveQty(l)}>
                {t("proposals.qty_save")}
              </Button>
            )}
          </>
        ) : (
          formatNumber(l.qty)
        ),
    },
    { id: "unit_cost", header: t("common.cost"), cell: (l) => formatCurrencyEUR(l.unit_cost_with_recargo), align: "end" },
    { id: "total", header: t("common.total"), cell: (l) => formatCurrencyEUR(l.line_total), align: "end" },
    { id: "risk", header: t("proposals.risk"), cell: (l) => t(`proposals.risk.${l.risk}`, { defaultValue: l.risk }) },
    {
      id: "actions",
      header: t("common.actions"),
      cell: (l) => {
        const action = open === l.id ? t("proposals.explain_hide") : t("proposals.explain");
        return (
          <Button variant="secondary" small aria-expanded={open === l.id} aria-label={t("proposals.explain_label", { action, product: skuOf(l) })} onClick={() => setOpen(open === l.id ? null : l.id)}>
            {action}
          </Button>
        );
      },
    },
  ];

  const lines = (
    <>
      <DataTable
        id={view.id}
        ariaLabel={t("a11y.proposals_table")}
        columns={columns}
        rows={view.answer?.items ?? []}
        rowKey={(l) => l.id}
        rowTone={(l) => (l.risk === "high" ? "warning" : undefined)}
        view={{ ...view, filters: view.filters.filter((f) => f.param !== "proveedor") }}      // the tabs choose the supplier
        emptyHint=""
      />
      {explained && (
        <section aria-labelledby="line-why-title">
          <h4 id="line-why-title" ref={why} tabIndex={-1}>{`${skuOf(explained)} — ${nameOf(explained)}`}</h4>
          <ProposalLineExplanation line={explained} canOpenOrders={canRegister(userRoles)} supplierNames={Object.fromEntries(counts.map((c) => [c.supplier_id, c.supplier_name]))} />
        </section>
      )}
    </>
  );

  return (
    <div className="mmi-with-total">
      <UnsavedChangesPrompt dirty={editable && Object.keys(drafts).length > 0} param="propuesta" />
      <ConfirmDialog
        open={confirming !== null}
        title={confirming === "approve" ? t("proposals.confirm.approve.title") : t("proposals.confirm.submit.title")}
        objectLabel={t("proposals.confirm.object", { week: proposal.week, count: view.info?.total_all ?? 0 })}
        effect={confirming === "approve" ? t("proposals.confirm.approve.effect") : t("proposals.confirm.submit.effect", { status: t("proposals.status.submitted") })}
        confirmLabel={confirming === "approve" ? t("proposals.approve") : t("proposals.submit")}
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          const kind = confirming;
          setConfirming(null);
          if (kind === "submit") void run((p) => api.submitProposal(p.id, p.version));
          if (kind === "approve") void run((p) => api.approveProposal(p.id, p.version));
        }}
      />
      <PageActions>
        {canSubmit(userRoles, proposal.status) && <Button onClick={() => setConfirming("submit")}>{t("proposals.submit")}</Button>}
        {canApprove(userRoles, proposal.status) && <Button onClick={() => setConfirming("approve")}>{t("proposals.approve")}</Button>}
        {canExport(userRoles, proposal.status) && (
          <>
            <a href={`/api/proposals/${proposal.id}/export?format=csv`} download className="mmi-button mmi-button--secondary">
              {t("proposals.export_csv")}
            </a>
            <a href={`/api/proposals/${proposal.id}/export?format=xlsx`} download className="mmi-button mmi-button--secondary">
              {t("proposals.export_excel")}
            </a>
          </>
        )}
      </PageActions>

      <Card as="div">
        <h3>{t("proposals.week", { week: proposal.week })}</h3>
        <VersionsUsed dataset={proposal.dataset_version_id} forecastRun={proposal.forecast_run_id} />
        <BudgetNotice flags={proposal.flags} />
        <p>
          <StatusBadge domain="approval" code={proposal.status} />
          <span className="mmi-muted"> {t("proposals.created_by", { user: proposal.created_by })}</span>
        </p>
        {proposal.status === "superseded" && (
          <p role="note">
            {t("proposals.superseded_note")}
            {newer && (
              <>
                {" "}
                <Button variant="quiet" small onClick={() => onSelect(newer.id)}>
                  {t("proposals.superseded_link")}
                </Button>
              </>
            )}
          </p>
        )}
        {proposal.review_notes && proposal.review_notes.length > 0 && (
          <div role="note">
            <strong>{t("proposals.review_notes")}</strong>
            <ul>
              {proposal.review_notes.map((n) => (
                <li key={`${n.code}-${n.sku ?? n.product_name}`}>{t(`proposals.review_note.${n.code}`, { product: [n.sku, n.product_name].filter(Boolean).join(" — ") })}</li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      <Card as="div">
        {skuFilter ? (
          <>
            <div role="status" className="mmi-notice">
              <p>{view.info?.total === 0 ? t("proposals.filter_sku_none", { sku: skuFilter }) : t("proposals.filter_sku", { sku: skuFilter })}</p>
              <PageActions>
                {backAction}
                {onClearSku && <Button variant="secondary" small onClick={onClearSku}>{t("proposals.filter_sku_clear")}</Button>}
              </PageActions>
            </div>
            {lines}
          </>
        ) : (
          <Tabs
            label={t("proposals.tabs")}
            tabs={[
              { id: ALL, label: t("proposals.tabs_all"), ...(view.info ? { count: view.info.total_all } : {}) },
              ...counts.map((c) => ({ id: c.supplier_id, label: c.supplier_name ?? "—", count: c.count })),
            ]}
            selected={supplier ?? ALL}
            onSelect={(id) => view.setFilter("proveedor", id === ALL ? "" : id)}
          >
            {group && (
              <div className="mmi-figures">
                <FigureCard label={t("proposals.group.total")} icon="proposals" value={formatCurrencyEUR(group.total_cost)}>
                  {group.minimum_status === "met" && <p className="mmi-figure__note">{t("proposals.group.minimum_met")}</p>}
                  {group.minimum_status === "shortfall" && <p role="note" className="mmi-figure__note">{t("proposals.group.minimum_shortfall")}</p>}
                  {group.confirmed_at && <p className="mmi-figure__note">{t("proposals.order.confirmed", { date: formatDate(new Date(group.confirmed_at)) })}</p>}
                </FigureCard>
                <FigureCard label={t("proposals.group.subtotal")} icon="costs" value={formatCurrencyEUR(group.subtotal)} />
                <FigureCard label={t("proposals.group.discount")} icon="costs" value={formatCurrencyEUR(group.discount)} />
                <FigureCard label={t("proposals.group.delivery")} icon="suppliers" value={formatCurrencyEUR(group.delivery_charge)}>
                  {group.free_delivery && <p className="mmi-figure__note">{t("proposals.group.free_delivery")}</p>}
                </FigureCard>
                <FigureCard label={t("proposals.group.expected")} icon="orders" value={group.expected_delivery_date ? formatDate(group.expected_delivery_date) : "—"} />
              </div>
            )}
            {!supplier && proposal.supplier_groups.length > 0 && (
              <DataTable id="proveedores-propuesta"
                ariaLabel={t("proposals.groups")}
                rows={proposal.supplier_groups}
                rowKey={(g) => g.supplier_id}
                hideToolbar
                columns={[
                  { id: "supplier", header: t("common.supplier"), cell: (g) => g.supplier_name ?? "—", sortValue: (g) => g.supplier_name ?? "" },
                  { id: "subtotal", header: t("proposals.group.subtotal"), cell: (g) => formatCurrencyEUR(g.subtotal), sortValue: (g) => Number(g.subtotal), align: "end" },
                  { id: "discount", header: t("proposals.group.discount"), cell: (g) => formatCurrencyEUR(g.discount), sortValue: (g) => Number(g.discount), align: "end" },
                  { id: "delivery", header: t("proposals.group.delivery"), cell: (g) => formatCurrencyEUR(g.delivery_charge), sortValue: (g) => Number(g.delivery_charge), align: "end" },
                  { id: "total", header: t("proposals.group.total"), cell: (g) => formatCurrencyEUR(g.total_cost), sortValue: (g) => Number(g.total_cost), align: "end" },
                  { id: "expected", header: t("proposals.group.expected"), cell: (g) => (g.expected_delivery_date ? formatDate(g.expected_delivery_date) : "—"), sortValue: (g) => g.expected_delivery_date ?? null },
                  {
                    id: "status",
                    header: t("common.status"),
                    cell: (g) => (
                      <>
                        {g.free_delivery && <span>{t("proposals.group.free_delivery")} </span>}
                        {g.minimum_status === "shortfall" && <span role="note">{t("proposals.group.minimum_shortfall")}</span>}
                        {g.confirmed_at && <span>{t("proposals.order.confirmed", { date: formatDate(new Date(g.confirmed_at)) })}</span>}
                      </>
                    ),
                  },
                ]}
              />
            )}
            <div className="mmi-actions mmi-mb-4">
              {(ordering ? [] : toConfirm).map((g) => (
                <Button key={g.supplier_id} variant="secondary" onClick={() => void startOrder(g.supplier_id)}>
                  {t("proposals.order.confirm_for", { supplier: g.supplier_name ?? "" })}
                </Button>
              ))}
            </div>
            {orderGroup && ordering && (
              <SupplierOrderForm
                key={orderGroup.supplier_id}
                proposalId={proposal.id}
                group={orderGroup}
                lines={ordering.lines}
                onConfirmed={() => {
                  setOrdering(null);
                  void run(() => Promise.resolve());
                }}
                onCancel={() => setOrdering(null)}
              />
            )}
            {lines}
          </Tabs>
        )}
      </Card>
      {proposal.total_cost !== undefined && (
        <p className="mmi-total-bar">
          <span>{t("proposals.total")}</span>
          <strong>{formatCurrencyEUR(proposal.total_cost)}</strong>
        </p>
      )}
    </div>
  );
};
