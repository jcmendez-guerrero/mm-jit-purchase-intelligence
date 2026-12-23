import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, errorMessage, SpecialOrder } from "../../api/client";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { BlockedCustomer, CustomerContact } from "./OrderCustomer";
import { OrderEdit } from "./OrderEdit";
import { customerText, day } from "./ordersModel";

/** One order with its lines and the steps left: receive by hand, hand over, cancel (feature 022, US3). */
export const OrderDetail: React.FC<{
  order: SpecialOrder;
  canLink: boolean;
  isAdmin?: boolean;
  onChanged: (o: SpecialOrder) => void;
  onClose: () => void;
}> = ({ order, canLink, isAdmin = false, onChanged, onClose }) => {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false); // somebody else changed the order: offer to reload it
  const [confirm, setConfirm] = useState<
    null | { kind: "hand"; line: string } | { kind: "cancel"; ordered: boolean }
  >(null);
  const [sku, setSku] = useState<Record<string, string>>({});

  const act = async (fn: () => Promise<SpecialOrder>) => {
    setBusy(true);
    setError(null);
    setStale(false);
    try {
      onChanged(await fn());
      setConfirm(null);
    } catch (err) {
      if (
        err instanceof ApiError &&
        err.code === "special_order_already_ordered"
      )
        setConfirm({ kind: "cancel", ordered: true });
      else {
        setConfirm(null);
        setStale(
          err instanceof ApiError && err.code === "special_order_conflict",
        );
        setError(errorMessage(err, t("common.error")));
      }
    } finally {
      setBusy(false);
    }
  };
  const open = !order.closed_at;

  return (
    <Card title={t("orders.detail.title", { date: day(order.registered_at) })}>
      {error && (
        <p role="alert" className="mmi-error">
          {error}
        </p>
      )}
      {stale && (
        <Button
          variant="secondary"
          onClick={() => act(() => api.getSpecialOrder(order.id))}
        >
          {t("orders.detail.reload")}
        </Button>
      )}
      <p>
        {order.customer_name
          ? t("orders.detail.customer", { name: order.customer_name })
          : customerText(t, order)}
        {order.date_needed
          ? ` · ${t("orders.detail.needed", { date: day(order.date_needed) })}`
          : ""}
      </p>
      {order.customer_state === "needs_review" && (
        <p role="note" className="mmi-warning">
          {t("orders.detail.review")}
        </p>
      )}
      {order.customer_state === "active" && order.customer_ref && (
        <CustomerContact
          customerRef={order.customer_ref}
          onMissing={() => act(() => api.getSpecialOrder(order.id))}
        />
      )}
      {order.customer_state === "blocked" && isAdmin && (
        <BlockedCustomer orderId={order.id} />
      )}
      <div className="mmi-table-wrapper">
        <table className="mmi-table" aria-label={t("orders.detail.lines")}>
          <thead>
            <tr>
              <th>{t("common.sku")}</th>
              <th>{t("common.product")}</th>
              <th>{t("common.quantity")}</th>
              <th>{t("common.status")}</th>
              <th>{t("common.actions")}</th>
            </tr>
          </thead>
          <tbody>
            {order.lines.map((l) => (
              <tr key={l.id}>
                <td>{l.sku ?? t("common.no_sku")}</td>
                <td>{l.product_name ?? l.description ?? ""}</td>
                <td>
                  {l.qty}
                  {l.received_qty
                    ? ` (${t("orders.detail.received_qty", { n: l.received_qty })})`
                    : ""}
                </td>
                <td>
                  {[
                    t(`orders.state.${l.state}`),
                    ...l.flags
                      .filter((f) => f !== "customer_review") // told once above, for the whole order
                      .map((f) => t(`orders.flag.${f}`)),
                  ].join(" · ")}
                </td>
                <td>
                  {l.state === "received" && (
                    <Button
                      small
                      onClick={() => setConfirm({ kind: "hand", line: l.id })}
                    >
                      {t("orders.detail.hand_over")}
                    </Button>
                  )}
                  {l.state === "ordered" && (
                    <Button
                      small
                      variant="secondary"
                      loading={busy}
                      onClick={() =>
                        act(() =>
                          api.specialOrderAction(
                            order.id,
                            { line: l.id, step: "received" },
                            { qty: l.qty - l.received_qty },
                          ),
                        )
                      }
                    >
                      {t("orders.detail.mark_received")}
                    </Button>
                  )}
                  {l.state === "pending_link" && canLink && (
                    <>
                      <label
                        htmlFor={`link-${l.id}`}
                        className="mmi-visually-hidden"
                      >
                        {t("orders.detail.link_sku")}
                      </label>
                      <input
                        id={`link-${l.id}`}
                        className="mmi-input"
                        value={sku[l.id] ?? ""}
                        maxLength={60}
                        onChange={(e) =>
                          setSku({ ...sku, [l.id]: e.target.value })
                        }
                      />
                      <Button
                        small
                        variant="secondary"
                        disabled={!sku[l.id]}
                        onClick={() =>
                          act(() =>
                            api.specialOrderAction(
                              order.id,
                              { line: l.id, step: "link" },
                              { sku: sku[l.id] },
                            ),
                          )
                        }
                      >
                        {t("orders.detail.link")}
                      </Button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {open && <OrderEdit order={order} busy={busy} onSave={act} />}
      {open && (
        <Button
          variant="danger"
          onClick={() => setConfirm({ kind: "cancel", ordered: false })}
        >
          {t("orders.detail.cancel")}
        </Button>
      )}
      <Button variant="quiet" onClick={onClose}>
        {t("orders.detail.close")}
      </Button>
      <ConfirmDialog
        open={confirm?.kind === "hand"}
        title={t("orders.detail.hand_over_title")}
        effect={t("orders.detail.hand_over_effect")}
        confirmLabel={t("orders.detail.hand_over")}
        busy={busy}
        onCancel={() => setConfirm(null)}
        onConfirm={() =>
          confirm?.kind === "hand" &&
          act(() =>
            api.specialOrderAction(order.id, {
              line: confirm.line,
              step: "handed-over",
            }),
          )
        }
      />
      <ConfirmDialog
        open={confirm?.kind === "cancel"}
        tone="danger"
        title={t("orders.detail.cancel_title")}
        effect={
          confirm?.kind === "cancel" && confirm.ordered
            ? t("orders.detail.cancel_ordered_effect")
            : t("orders.detail.cancel_effect")
        }
        confirmLabel={t("orders.detail.cancel")}
        busy={busy}
        onCancel={() => setConfirm(null)}
        onConfirm={() =>
          act(() =>
            api.specialOrderAction(order.id, "cancel", {
              version: order.version,
              confirm: confirm?.kind === "cancel" && confirm.ordered,
            }),
          )
        }
      />
    </Card>
  );
};
