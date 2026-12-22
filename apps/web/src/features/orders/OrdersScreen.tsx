import React, { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  errorMessage,
  SpecialOrder,
  SpecialOrderSummary,
} from "../../api/client";
import { formatDate } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { EmptyState } from "../../ui/EmptyState";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { CustomerErasure } from "../admin/CustomerErasure";
import { AttentionList } from "./AttentionList";
import { OrderDetail } from "./OrderDetail";
import { SpecialOrderForm } from "./SpecialOrderForm";
import { canRegister, LINE_STATES } from "./ordersModel";

const day = (iso: string) =>
  formatDate(new Date(iso.length === 10 ? `${iso}T12:00:00` : iso));

/** The "Pedidos" section (feature 022): register orders, list and filter them, and follow each one to hand-over. */
export const OrdersScreen: React.FC<{ userRoles: string[] }> = ({
  userRoles,
}) => {
  const { t } = useTranslation();
  const [state, setState] = useState("");
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState({ state: "", q: "" });
  const [detail, setDetail] = useState<SpecialOrder | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => api.getSpecialOrders(applied), [applied]);
  const screen = useScreenLoad(load);
  const canLink = ["buyer", "admin"].some((r) => userRoles.includes(r));

  const openOrder = async (id: string) => {
    setError(null);
    try {
      setDetail(await api.getSpecialOrder(id));
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };
  const product = (l: SpecialOrderSummary["lines"][number]) =>
    l.sku
      ? `${l.sku}${l.product_name ? ` · ${l.product_name}` : ""}`
      : `${t("common.no_sku")} · ${l.description ?? ""}`;
  const blocked = renderScreenState(screen, { skeletonLines: 3 });
  const orders = screen.data?.orders ?? [];

  return (
    <section aria-labelledby="orders-title">
      <h2 id="orders-title">{t("orders.title")}</h2>
      <p>{t("orders.subtitle")}</p>
      {canRegister(userRoles) && (
        <SpecialOrderForm onRegistered={() => void screen.retry()} />
      )}
      {canLink && <AttentionList onOpen={(id) => void openOrder(id)} />}
      <form
        className="mmi-filterbar"
        onSubmit={(e) => {
          e.preventDefault();
          setApplied({ state, q: q.trim() });
        }}
      >
        <label htmlFor="orders-state">{t("orders.filter.state")}</label>
        <select
          id="orders-state"
          className="mmi-input"
          value={state}
          onChange={(e) => setState(e.target.value)}
        >
          <option value="">{t("orders.filter.all")}</option>
          {LINE_STATES.map((s) => (
            <option key={s} value={s}>
              {t(`orders.state.${s}`)}
            </option>
          ))}
        </select>
        <label htmlFor="orders-q">{t("orders.filter.search")}</label>
        <input
          id="orders-q"
          className="mmi-input"
          value={q}
          maxLength={60}
          onChange={(e) => setQ(e.target.value)}
        />
        <Button type="submit" variant="secondary">
          {t("orders.filter.apply")}
        </Button>
      </form>
      {error && (
        <p role="alert" className="mmi-error">
          {error}
        </p>
      )}
      {blocked ??
        (orders.length === 0 ? (
          <EmptyState title={t("orders.empty")} hint="" />
        ) : (
          <div className="mmi-table-wrapper">
            <table className="mmi-table" aria-label={t("orders.list")}>
              <thead>
                <tr>
                  <th>{t("orders.col.registered")}</th>
                  <th>{t("orders.col.customer")}</th>
                  <th>{t("orders.col.products")}</th>
                  <th>{t("orders.col.needed")}</th>
                  <th>{t("common.status")}</th>
                  <th>{t("common.actions")}</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((o) => (
                  <tr
                    key={o.id}
                    className={
                      o.overdue || o.waiting_for_collection
                        ? "mmi-row--warning"
                        : undefined
                    }
                  >
                    <td>{day(o.registered_at)}</td>
                    <td>{o.customer_name ?? "—"}</td>
                    <td>
                      {o.lines
                        .map((l) => `${product(l)} × ${l.qty}`)
                        .join("; ")}
                    </td>
                    <td>
                      {o.date_needed ? day(o.date_needed) : "—"}
                      {o.overdue ? ` · ${t("orders.overdue")}` : ""}
                    </td>
                    <td>
                      {[
                        ...new Set(
                          o.lines.map((l) => t(`orders.state.${l.state}`)),
                        ),
                      ].join(", ")}
                      {o.waiting_for_collection
                        ? ` · ${t("orders.waiting", { count: o.days_waiting ?? 0 })}`
                        : ""}
                    </td>
                    <td>
                      <Button
                        small
                        variant="quiet"
                        onClick={() => openOrder(o.id)}
                      >
                        {t("orders.open")}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      {detail && (
        <OrderDetail
          order={detail}
          canLink={canLink}
          onClose={() => setDetail(null)}
          onChanged={(o) => {
            setDetail(o);
            void screen.retry();
          }}
        />
      )}
      {userRoles.includes("admin") && <CustomerErasure />}
    </section>
  );
};
