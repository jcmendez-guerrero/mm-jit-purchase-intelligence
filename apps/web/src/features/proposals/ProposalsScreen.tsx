import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api, CoveredOrder, Proposal, errorMessage } from "../../api/client";
import { canRegister } from "../orders/ordersModel";
import { OrderLink } from "./OrderLink";
import { ProposalDetail } from "./ProposalDetail";
import { renderScreenState, ScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { EmptyState } from "../../ui/EmptyState";
import { Card } from "../../ui/Card";
import { Button } from "../../ui/Button";

interface Props {
  userRoles: string[];
  /** Show only the lines of this SKU (set when arriving from a product's detail); feature 012. */
  skuFilter?: string | undefined;
  onClearSku?: (() => void) | undefined;
  /** A link back to where the person came from (for example the product detail), built by the route. */
  backAction?: React.ReactNode;
}

const loadProposals = () => api.getProposals();
/** What the address keeps when another proposal is opened: how the lines of the previous one were viewed goes away. */
const KEPT_PARAMS = ["sku", "volver"];
const PROPOSAL = "propuesta";

export const ProposalsScreen: React.FC<Props> = ({ userRoles, skuFilter, onClearSku, backAction }) => {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const screen = useScreenLoad(loadProposals);
  const list = screen.data ?? [];
  const load = screen.retry;
  const [current, setCurrent] = useState<Proposal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uncovered, setUncovered] = useState<{ sku: string | null | undefined; orders: CoveredOrder[] }>({ sku: null, orders: [] });

  const fail = useCallback((err: unknown) => setError(errorMessage(err, t("common.error"))), [t]);

  const asked = useRef<string | null>(null);                       // the last proposal asked for: a late answer to another one is ignored
  const select = useCallback(
    async (id: string) => {
      asked.current = id;
      setError(null);
      try {
        const got = await api.getProposal(id);
        if (asked.current === id) setCurrent(got);
      } catch (err) {
        if (asked.current !== id) return;
        asked.current = null;                                      // a retry asks for it again
        setCurrent(null);
        fail(err);
      }
    },
    [fail],
  );
  const choose = (id: string) => {
    if (id === wanted) return;
    setUnknown(false);
    setParams((prev) => new URLSearchParams([...[...prev].filter(([k]) => KEPT_PARAMS.includes(k)), [PROPOSAL, id]]), { replace: true });
  };

  // The address says which proposal is open; without one (or with one that does not exist) it is the newest. A reload after an action keeps the open one.
  const wanted = params.get(PROPOSAL);
  const [unknown, setUnknown] = useState(false);
  useEffect(() => {
    const newest = screen.data?.[0]?.id;
    if (!newest) return;
    if (wanted !== null && screen.data?.some((p) => p.id === wanted)) {
      if (asked.current !== wanted) void select(wanted);
      return;
    }
    setUnknown(wanted !== null);
    if (current) {                                                 // closed first, with its question about half-typed quantities, already answered
      asked.current = null;
      setCurrent(null);
      return;
    }
    setParams((prev) => new URLSearchParams([...[...prev].filter(([k]) => wanted === null ? k !== PROPOSAL : KEPT_PARAMS.includes(k)), [PROPOSAL, newest]]), { replace: true });      // filters of another proposal do not apply to this one
  }, [screen.data, wanted, current, select, setParams]);

  /** Reads the list and the open proposal again; what is half typed stays. */
  const reload = async () => {
    await load();
    if (!current) return;
    const id = current.id;
    try {
      const fresh = await api.getProposal(id);
      setCurrent((c) => (c?.id === id ? fresh : c));
    } catch (err) {
      if (asked.current === id) fail(err);                         // another proposal was opened meanwhile
    }
  };

  /** Runs an action against the version on screen, then reloads so the user sees what the server now holds. */
  const act = async (run: (p: Proposal) => Promise<unknown>) => {
    if (!current) return;
    try {
      setError(null);
      await run(current);
    } catch (err) {
      fail(err);
    }
    await reload();
  };

  // Only the first load stands in for the screen: a later failure is told above the open proposal, which may hold half-typed quantities.
  const blocked = (screen.data === null || screen.state === "refused") && renderScreenState(screen, { skeletonShape: "table", skeletonLines: 4 });
  if (blocked) {
    return (
      <Card aria-labelledby="proposals-title">
        <h2 id="proposals-title">{t("proposals.title")}</h2>
        {blocked}
      </Card>
    );
  }

  return (
    <section aria-labelledby="proposals-title">
      <h2 id="proposals-title" className="mmi-visually-hidden">{t("proposals.title")}</h2>
      <Card as="div">
        <p className="mmi-muted">{t("proposals.subtitle")}</p>
        {(error ?? screen.error) != null && <ScreenState state="error" errorHint={error ?? errorMessage(screen.error, t("common.error"))} onRetry={() => { setError(null); void reload(); }} />}
        {unknown && <p role="note">{t("ui.table.ignored", { names: PROPOSAL })}</p>}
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
          <div role="group" aria-label={t("proposals.title")} className="mmi-cluster">
            {list.map((p) => (
              <Button variant="secondary" key={p.id} aria-pressed={current?.id === p.id} onClick={() => choose(p.id)}>
                {t("proposals.item", { week: p.week, status: t(`proposals.status.${p.status}`) })}
              </Button>
            ))}
          </div>
        )}
      </Card>
      {current && (
        <ProposalDetail
          key={current.id}
          proposal={current}
          userRoles={userRoles}
          newer={current.status === "superseded" ? list.find((p) => p.week === current.week && p.status !== "superseded") : undefined}
          onSelect={(id) => choose(id)}
          act={act}
          onLineSaved={(line, saved) => setUncovered({ sku: line.sku, orders: saved.uncovered_special_orders ?? [] })}
          onError={fail}
          skuFilter={skuFilter}
          onClearSku={onClearSku}
          backAction={backAction}
        />
      )}
    </section>
  );
};
