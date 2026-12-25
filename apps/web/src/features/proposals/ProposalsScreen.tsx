import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, CoveredOrder, Proposal, errorMessage } from "../../api/client";
import { formatCurrencyEUR, formatDate } from "../../i18n/formatters";
import { BudgetNotice } from "./BudgetNotice";
import { VersionsUsed } from "./VersionsUsed";
import { canRegister } from "../orders/ordersModel";
import { OrderLink } from "./OrderLink";
import { ProposalLineExplanation } from "./ProposalLineExplanation";
import { SupplierOrderForm } from "./SupplierOrderForm";
import { canApprove, canConfirmOrder, canEditLines, canExport, canSubmit, groupLinesBySupplier, pageLineGroups, parseQty } from "./proposalModel";
import { renderScreenState, ScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { EmptyState } from "../../ui/EmptyState";
import { StatusBadge } from "../../ui/StatusBadge";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { Card } from "../../ui/Card";
import { Button } from "../../ui/Button";
import { PageActions } from "../../ui/PageActions";
import { DataTable } from "../../ui/DataTable";

interface Props {
  userRoles: string[];
  /** Show only the lines of this SKU (set when arriving from a product's detail); feature 012. */
  skuFilter?: string | undefined;
  onClearSku?: (() => void) | undefined;
  /** A link back to where the person came from (for example the product detail), built by the route. */
  backAction?: React.ReactNode;
}

const LINES_PER_PAGE = 50;
const loadProposals = () => api.getProposals();

export const ProposalsScreen: React.FC<Props> = ({ userRoles, skuFilter, onClearSku, backAction }) => {
  const { t } = useTranslation();
  const screen = useScreenLoad(loadProposals);
  const list = screen.data ?? [];
  const load = screen.retry;
  const [current, setCurrent] = useState<Proposal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uncovered, setUncovered] = useState<{ sku: string | null | undefined; orders: CoveredOrder[] }>({ sku: null, orders: [] });
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<"submit" | "approve" | null>(null);
  const [linePage, setLinePage] = useState(0);
  const [ordering, setOrdering] = useState<string | null>(null);      // the supplier whose order is being confirmed

  const fail = useCallback((err: unknown) => setError(errorMessage(err, t("common.error"))), [t]);

  const select = useCallback(
    async (id: string) => {
      try {
        setCurrent(await api.getProposal(id));
        setDrafts({});
        setOpen(null);
        setLinePage(0);
        setOrdering(null);
      } catch (err) {
        fail(err);
      }
    },
    [fail],
  );

  const first = screen.data?.[0]?.id;
  const opened = current !== null;
  useEffect(() => {
    if (first && !opened) void select(first);      // the first load opens the newest proposal; a reload after an action keeps the open one
  }, [first, opened, select]);

  /** Runs an action against the version on screen, then reloads so the user sees what the server now holds. */
  const act = async (run: (p: Proposal) => Promise<unknown>) => {
    if (!current) return;
    try {
      setError(null);
      await run(current);
    } catch (err) {
      fail(err);
    }
    try {
      const id = current.id;
      await load();
      setCurrent(await api.getProposal(id));
      setDrafts({});
    } catch (err) {
      fail(err);
    }
  };

  const saveQty = (lineId: string) =>
    act((p) => {
      const qty = parseQty(drafts[lineId] ?? "");
      if (qty === null) return Promise.reject(new ApiError(422, "invalid_quantity"));
      return api.editProposalLine(p.id, lineId, qty, p.version).then((res) => {
        setUncovered({ sku: p.lines.find((l) => l.id === lineId)?.sku, orders: res.uncovered_special_orders ?? [] });
        return res;
      });
    });

  const editable = current ? canEditLines(userRoles, current.status) : false;
  const orderGroup = current && canConfirmOrder(userRoles, current.status) ? current.supplier_groups.find((g) => g.supplier_id === ordering && !g.confirmed_at) : undefined;
  const newer = current && current.status === "superseded" ? list.find((p) => p.week === current.week && p.status !== "superseded") : undefined;
  const shownLines = current ? (skuFilter ? current.lines.filter((l) => l.sku === skuFilter) : current.lines) : [];
  const pagedLines = pageLineGroups(current ? groupLinesBySupplier(shownLines, current.supplier_groups) : [], linePage, LINES_PER_PAGE);

  const blocked = renderScreenState(screen, { skeletonShape: "table", skeletonLines: 4 });
  if (blocked) {
    return (
      <section aria-labelledby="proposals-title">
        <Card as="div">
          <h2 id="proposals-title">{t("proposals.title")}</h2>
          <p className="mmi-muted">{t("proposals.subtitle")}</p>
          {blocked}
        </Card>
      </section>
    );
  }

  return (
    <section aria-labelledby="proposals-title">
      <ConfirmDialog
        open={confirming !== null && current !== null}
        title={confirming === "approve" ? t("proposals.confirm.approve.title") : t("proposals.confirm.submit.title")}
        objectLabel={current ? t("proposals.confirm.object", { week: current.week, count: current.lines.length }) : ""}
        effect={confirming === "approve" ? t("proposals.confirm.approve.effect") : t("proposals.confirm.submit.effect", { status: t("proposals.status.submitted") })}
        confirmLabel={confirming === "approve" ? t("proposals.approve") : t("proposals.submit")}
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          const kind = confirming;
          setConfirming(null);
          if (kind === "submit") void act((p) => api.submitProposal(p.id, p.version));
          if (kind === "approve") void act((p) => api.approveProposal(p.id, p.version));
        }}
      />
      <Card as="div">
        <h2 id="proposals-title">{t("proposals.title")}</h2>
        <p className="mmi-muted">{t("proposals.subtitle")}</p>
        {error && <ScreenState state="error" errorHint={error} onRetry={() => void load()} />}
        {uncovered.orders.length > 0 && (
          <p role="alert" className="mmi-warning">
            {t("proposals.uncovered_orders")}{" "}
            {uncovered.orders.map((u, i) => (
              <React.Fragment key={u.order_id}>
                {i > 0 && "; "}
                <OrderLink order={u} sku={uncovered.sku} canOpen={canRegister(userRoles)} />
              </React.Fragment>
            ))}
          </p>
        )}
        {!error && list.length === 0 && <EmptyState title={t("proposals.empty")} hint="" />}
        {list.length > 0 && (
          <div role="group" aria-label={t("proposals.title")}>
            {list.map((p) => (
              <Button variant="secondary" key={p.id} aria-pressed={current?.id === p.id} onClick={() => void select(p.id)}>
                {t("proposals.item", { week: p.week, status: t(`proposals.status.${p.status}`) })}
              </Button>
            ))}
          </div>
        )}

        {current && (
          <div>
            <h3>{t("proposals.week", { week: current.week })}</h3>
            <VersionsUsed dataset={current.dataset_version_id} forecastRun={current.forecast_run_id} />
            <BudgetNotice flags={current.flags} />
            <StatusBadge domain="approval" code={current.status} />
            <span className="mmi-muted"> {t("proposals.created_by", { user: current.created_by })}</span>
            {current.status === "superseded" && (
              <p role="note">
                {t("proposals.superseded_note")}
                {newer && (
                  <>
                    {" "}
                    <Button variant="quiet" small onClick={() => void select(newer.id)}>
                      {t("proposals.superseded_link")}
                    </Button>
                  </>
                )}
              </p>
            )}
            {current.review_notes && current.review_notes.length > 0 && (
              <div role="note">
                <strong>{t("proposals.review_notes")}</strong>
                <ul>
                  {current.review_notes.map((n) => (
                    <li key={`${n.code}-${n.sku ?? n.product_name}`}>{t(`proposals.review_note.${n.code}`, { product: [n.sku, n.product_name].filter(Boolean).join(" — ") })}</li>
                  ))}
                </ul>
              </div>
            )}
            <PageActions>
              {canSubmit(userRoles, current.status) && (
                <Button onClick={() => setConfirming("submit")}>
                  {t("proposals.submit")}
                </Button>
              )}
              {canApprove(userRoles, current.status) && (
                <Button onClick={() => setConfirming("approve")}>
                  {t("proposals.approve")}
                </Button>
              )}
              {canExport(userRoles, current.status) && (
                <>
                  <a href={`/api/proposals/${current.id}/export?format=csv`} download className="mmi-button mmi-button--secondary">
                    {t("proposals.export_csv")}
                  </a>
                  <a href={`/api/proposals/${current.id}/export?format=xlsx`} download className="mmi-button mmi-button--secondary">
                    {t("proposals.export_excel")}
                  </a>
                </>
              )}
            </PageActions>

            {skuFilter && (
              <div role="status" className="mmi-notice">
                <p>{shownLines.length === 0 ? t("proposals.filter_sku_none", { sku: skuFilter }) : t("proposals.filter_sku", { sku: skuFilter })}</p>
                <PageActions>
                  {backAction}
                  {onClearSku && <Button variant="secondary" small onClick={onClearSku}>{t("proposals.filter_sku_clear")}</Button>}
                </PageActions>
              </div>
            )}

            {current.supplier_groups.length > 0 && (
              <DataTable
                ariaLabel={t("proposals.groups")}
                rows={current.supplier_groups}
                rowKey={(g) => g.supplier_id}
                columns={[
                  { id: "supplier", header: t("common.supplier"), cell: (g) => g.supplier_name ?? g.supplier_id, sortValue: (g) => g.supplier_name ?? g.supplier_id },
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
            {canConfirmOrder(userRoles, current.status) &&
              current.supplier_groups
                .filter((g) => !g.confirmed_at && g.supplier_id !== ordering)
                .map((g) => (
                  <Button key={g.supplier_id} variant="secondary" onClick={() => setOrdering(g.supplier_id)}>
                    {t("proposals.order.confirm_for", { supplier: g.supplier_name ?? "" })}
                  </Button>
                ))}
            {orderGroup && (
              <SupplierOrderForm
                key={orderGroup.supplier_id}
                proposalId={current.id}
                group={orderGroup}
                lines={current.lines.filter((l) => l.supplier_id === orderGroup.supplier_id)}
                onConfirmed={() => {
                  setOrdering(null);
                  void act(() => Promise.resolve());
                }}
                onCancel={() => setOrdering(null)}
              />
            )}

            <div className="mmi-table-wrapper"><table aria-label={t("a11y.proposals_table")} className="mmi-table">
              <thead>
                <tr>
                  <th>{t("common.product")}</th>
                  <th>{t("common.supplier")}</th>
                  <th>{t("common.quantity")}</th>
                  <th>{t("common.cost")}</th>
                  <th>{t("common.total")}</th>
                  <th>{t("common.actions")}</th>
                </tr>
              </thead>
              {pagedLines.groups.map((g) => (
              <tbody key={g.id}>
                <tr className="mmi-group-row">
                  <th scope="colgroup" colSpan={6}>{g.continued ? t("proposals.group.continued", { supplier: g.name }) : g.name}</th>
                </tr>
                {g.lines.map((l) => {
                  const name = l.product_name ?? t("proposals.line.no_name");
                  return (
                    <React.Fragment key={l.id}>
                      <tr>
                        <td>
                          <strong>{l.sku ?? t("proposals.line.no_sku")}</strong> — {name}
                          {l.manual_override && <span role="note"> · {t("proposals.warning.manual")}</span>}
                          {l.explanation.forecast_basis === "imported_estimates" && <span role="note"> <StatusBadge domain="tag" code="estimate" /></span>}
                        </td>
                        <td>{l.supplier_name ?? l.supplier_id}</td>
                        <td>
                          {editable ? (
                            <>
                              <input
                                type="text"
                                inputMode="numeric"
                                aria-label={t("proposals.qty_input", { product: name })}
                                value={drafts[l.id] ?? String(l.qty)}
                                onChange={(ev) => setDrafts({ ...drafts, [l.id]: ev.target.value })}
                              />
                              {drafts[l.id] !== undefined && drafts[l.id] !== String(l.qty) && (
                                <Button variant="secondary" small onClick={() => void saveQty(l.id)}>
                                  {t("proposals.qty_save")}
                                </Button>
                              )}
                            </>
                          ) : (
                            l.qty
                          )}
                        </td>
                        <td>{formatCurrencyEUR(l.unit_cost_with_recargo)}</td>
                        <td>{formatCurrencyEUR(l.line_total)}</td>
                        <td>
                          <Button variant="secondary" small aria-expanded={open === l.id} onClick={() => setOpen(open === l.id ? null : l.id)}>
                            {open === l.id ? t("proposals.explain_hide") : t("proposals.explain")}
                          </Button>
                        </td>
                      </tr>
                      {open === l.id && (
                        <tr>
                          <td colSpan={6}>
                            <ProposalLineExplanation line={l} canOpenOrders={canRegister(userRoles)} />
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
                {g.complete && g.subtotal !== null && (
                  <tr className="mmi-group-foot">
                    <th scope="row" colSpan={4}>{t("proposals.group.subtotal_of", { supplier: g.name })}</th>
                    <td className="mmi-table__cell--end">{formatCurrencyEUR(g.subtotal)}</td>
                    <td />
                  </tr>
                )}
              </tbody>
              ))}
            </table></div>
            {pagedLines.pages > 1 && (
              <nav className="mmi-pagination" aria-label={t("ui.table.pagination")}>
                <span>{t("ui.table.rows", { count: pagedLines.total })}</span>
                <Button variant="quiet" small disabled={linePage === 0} onClick={() => setLinePage(linePage - 1)}>
                  {t("ui.table.prev")}
                </Button>
                <span>{t("ui.table.page", { page: Math.min(linePage, pagedLines.pages - 1) + 1, pages: pagedLines.pages })}</span>
                <Button variant="quiet" small disabled={linePage >= pagedLines.pages - 1} onClick={() => setLinePage(linePage + 1)}>
                  {t("ui.table.next")}
                </Button>
              </nav>
            )}
          </div>
        )}
      </Card>
    </section>
  );
};
