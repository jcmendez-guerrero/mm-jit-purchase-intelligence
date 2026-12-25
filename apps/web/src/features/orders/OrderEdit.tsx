import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, SpecialOrder } from "../../api/client";
import { Button } from "../../ui/Button";
import { FormField } from "../../ui/FormField";
import { ChosenCustomer, CustomerPicker } from "./CustomerPicker";

const EDITABLE = ["pending_link", "pending", "in_proposal"];
const validQty = (v: string) => /^\d{1,6}$/.test(v.trim()) && Number(v) >= 1;

/** Change quantities and the date before ordering, or link a customer later (US2/AC4). Sends only what changed. */
export const OrderEdit: React.FC<{
  order: SpecialOrder;
  busy: boolean;
  onSave: (fn: () => Promise<SpecialOrder>) => void;
}> = ({ order, busy, onSave }) => {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const lines = order.lines.filter((l) => EDITABLE.includes(l.state));
  const [qty, setQty] = useState<Record<string, string>>(() =>
    Object.fromEntries(lines.map((l) => [l.id, String(l.qty)])),
  );
  const [date, setDate] = useState(order.date_needed ?? "");
  const [customer, setCustomer] = useState<ChosenCustomer | null>(null);
  const canLinkCustomer = !["blocked", "deleted"].includes(
    order.customer_state,
  );

  if (!open)
    return (
      <Button variant="secondary" onClick={() => setOpen(true)}>
        {t("orders.detail.edit")}
      </Button>
    );
  const quantities = Object.fromEntries(
    lines
      .filter((l) => validQty(qty[l.id]!) && Number(qty[l.id]) !== l.qty)
      .map((l) => [l.id, Number(qty[l.id])]),
  );
  const changes = {
    ...(Object.keys(quantities).length ? { quantities } : {}),
    ...(date !== (order.date_needed ?? "")
      ? { date_needed: date || null } // emptied: no longer needed by a day
      : {}),
    ...(customer ? { customer_ref: customer.customer_ref } : {}),
  };
  const valid = lines.every((l) => validQty(qty[l.id]!));
  return (
    <div>
      {lines.map((l) => (
        <FormField
          key={l.id}
          id={`edit-qty-${l.id}`}
          label={t("orders.detail.edit_qty", {
            product: l.product_name ?? l.description ?? l.sku ?? "",
          })}
          inputMode="numeric"
          value={qty[l.id]!}
          onChange={(v) => setQty({ ...qty, [l.id]: v })}
          error={validQty(qty[l.id]!) ? undefined : t("orders.error.qty")}
        />
      ))}
      <FormField
        id="edit-date"
        type="date"
        label={t("orders.date_needed")}
        value={date}
        onChange={setDate}
      />
      {canLinkCustomer && (
        <CustomerPicker
          id="edit"
          value={customer}
          onChange={setCustomer}
          current={order.customer_name}
        />
      )}
      <Button
        loading={busy}
        disabled={!valid || Object.keys(changes).length === 0}
        onClick={() =>
          onSave(() =>
            api.editSpecialOrder(order.id, {
              version: order.version,
              ...changes,
            }),
          )
        }
      >
        {t("orders.detail.save")}
      </Button>
    </div>
  );
};
