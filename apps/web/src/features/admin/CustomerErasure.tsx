import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, errorMessage } from "../../api/client";
import { Button } from "../../ui/Button";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import {
  ChosenCustomer,
  CustomerPicker,
} from "../orders/CustomerPicker";

/** Feature 022 (FR-018): an administrator blocks a customer's data in all their special orders after an erasure request. */
export const CustomerErasure: React.FC<{
  /** The customer of the open order, offered without a search (also when Siweb is not available). */
  fromOrder?: ChosenCustomer | null;
  onDone?: () => void;
}> = ({ fromOrder, onDone }) => {
  const { t } = useTranslation();
  const [customer, setCustomer] = useState<ChosenCustomer | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const erase = async () => {
    if (!customer) return;
    setBusy(true);
    setError(null);
    try {
      const out = await api.eraseCustomer(customer.customer_ref);
      setResult(t("orders.erasure.done", { count: out.blocked_orders }));
      setOpen(false);
      setCustomer(null);
      onDone?.();
    } catch (err) {
      setOpen(false);
      setError(errorMessage(err, t("common.error")));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section aria-labelledby="erasure-title">
      <h3 id="erasure-title">{t("orders.erasure.title")}</h3>
      <p>{t("orders.erasure.help")}</p>
      {error && (
        <p role="alert" className="mmi-error">
          {error}
        </p>
      )}
      {result && (
        <p role="status">
          {result} {t("orders.erasure.siweb")}
        </p>
      )}
      {!customer && fromOrder && (
        <Button variant="secondary" onClick={() => setCustomer(fromOrder)}>
          {t("orders.erasure.from_order", { name: fromOrder.name })}
        </Button>
      )}
      <CustomerPicker
        id="erasure"
        searchOnly
        value={customer}
        onChange={setCustomer}
      />
      <Button
        variant="danger"
        disabled={!customer}
        onClick={() => setOpen(true)}>
        {t("orders.erasure.action")}
      </Button>
      <ConfirmDialog
        open={open}
        tone="danger"
        title={t("orders.erasure.confirm_title")}
        objectLabel={customer?.name ?? ""}
        effect={t("orders.erasure.confirm_effect")}
        confirmLabel={t("orders.erasure.action")}
        busy={busy}
        onCancel={() => setOpen(false)}
        onConfirm={erase}
      />
    </section>
  );
};
