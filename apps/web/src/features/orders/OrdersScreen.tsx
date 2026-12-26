import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, errorMessage, type PageInfo, type PageRequest, type SpecialOrder, type SpecialOrderSummary } from "../../api/client";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { DataTable } from "../../ui/DataTable";
import { renderScreenState } from "../../ui/ScreenState";
import { useTableView } from "../../ui/useTableView";
import { CustomerErasure } from "../admin/CustomerErasure";
import { AttentionList } from "./AttentionList";
import { OrderDetail } from "./OrderDetail";
import { SpecialOrderForm } from "./SpecialOrderForm";
import {
  canRegister,
  customerText,
  day,
  LINE_STATES,
} from "./ordersModel";

const loadOrders = (q: PageRequest) => api.getPage<{ orders: SpecialOrderSummary[]; page_info: PageInfo }>("/special-orders", q);
const IN_MEMORY = ["buscar"];      // the search text can be a customer's name: never in the address or the history (AGENTS.md 7b)

/** The "Pedidos" section (feature 022): register orders, list and filter them, and follow each one to hand-over. */
export const OrdersScreen: React.FC<{
  userRoles: string[];
  /** An order to open on arrival (a link from a proposal line). */
  openId?: string | undefined;
}> = ({ userRoles, openId }) => {
  const { t } = useTranslation();
  const [detail, setDetail] = useState<SpecialOrder | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [changes, setChanges] = useState(0);
  const view = useTableView({
    id: "pedidos",
    load: loadOrders,
    sorts: ["registered", "needed", "state"],
    filters: [{ param: "estado", query: "state", label: t("common.status"), options: LINE_STATES.map((s) => ({ value: s, label: t(`orders.state.${s}`) })) }],
    inMemory: IN_MEMORY,
    minSearch: 1,
  });
  const refresh = () => {
    view.refresh();
    setChanges((n) => n + 1);
  };
  const canLink = ["buyer", "admin"].some((r) => userRoles.includes(r));

  const openOrder = useCallback(
    async (id: string) => {
      setError(null);
      try {
        setDetail(await api.getSpecialOrder(id));
      } catch (err) {
        setError(errorMessage(err, t("common.error")));
      }
    },
    [t],
  );
  useEffect(() => {
    if (openId) void openOrder(openId);
  }, [openId, openOrder]);
  const product = (l: SpecialOrderSummary["lines"][number]) =>
    l.sku
      ? `${l.sku}${l.product_name ? ` · ${l.product_name}` : ""}`
      : `${t("common.no_sku")} · ${l.description ?? ""}`;
  const blocked = renderScreenState(
    { state: view.answer || view.state === "ready" ? "loaded" : view.state, error: view.error, retry: async () => view.refresh() },
    { skeletonShape: "table", skeletonLines: 4 },
  );
  return (
    <section aria-labelledby="orders-title">
      <h2 id="orders-title" className="mmi-visually-hidden">{t("orders.title")}</h2>
      <p className="mmi-muted">{t("orders.subtitle")}</p>
      {error && (
        <p role="alert" className="mmi-error">
          {error}
        </p>
      )}
      {canRegister(userRoles) && <SpecialOrderForm onRegistered={refresh} />}
      {canLink && <AttentionList onOpen={(id) => void openOrder(id)} changes={changes} />}
      <Card as="div">
        <h3>{t("orders.list")}</h3>
        {blocked ?? <DataTable
          id={view.id}
          ariaLabel={t("orders.list")}
          view={view}
          rows={view.answer?.orders ?? []}
          rowKey={(o) => o.id}
          rowTone={(o) => (o.overdue || o.waiting_for_collection ? "warning" : undefined)}
          emptyTitle={t("orders.empty")}
          emptyHint=""
          columns={[
            { id: "registered", header: t("orders.col.registered"), cell: (o) => day(o.registered_at) },
            { id: "customer", header: t("orders.col.customer"), cell: (o) => customerText(t, o) },
            { id: "products", header: t("orders.col.products"), cell: (o) => o.lines.map((l) => `${product(l)} × ${l.qty}`).join("; ") },
            { id: "needed", header: t("orders.col.needed"), cell: (o) => `${o.date_needed ? day(o.date_needed) : "—"}${o.overdue ? ` · ${t("orders.overdue")}` : ""}` },
            {
              id: "state",
              header: t("common.status"),
              cell: (o) =>
                `${[...new Set(o.lines.map((l) => t(`orders.state.${l.state}`)))].join(", ")}${o.waiting_for_collection ? ` · ${t("orders.waiting", { count: o.days_waiting ?? 0 })}` : ""}`,
            },
            { id: "actions", header: t("common.actions"), cell: (o) => <Button small variant="secondary" onClick={() => void openOrder(o.id)}>{t("orders.open")}</Button> },
          ]}
        />}
      </Card>
      {detail && (
        <OrderDetail
          key={`${detail.id}:${detail.version}`}
          order={detail}
          canLink={canLink}
          isAdmin={userRoles.includes("admin")}
          onClose={() => setDetail(null)}
          onChanged={(o) => {
            setDetail(o);
            refresh();
          }}
        />
      )}
      {userRoles.includes("admin") && (
        <Card as="div">
          <CustomerErasure
            fromOrder={
              detail?.customer_ref && detail.customer_name
                ? {
                    customer_ref: detail.customer_ref,
                    name: detail.customer_name,
                  }
                : null
            }
            onDone={() => {
              setDetail(null);
              refresh();
            }}
          />
        </Card>
      )}
    </section>
  );
};
