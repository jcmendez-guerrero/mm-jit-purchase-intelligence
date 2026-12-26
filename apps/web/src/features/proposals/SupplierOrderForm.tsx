import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, errorMessage, ProposalLine, SupplierGroup } from "../../api/client";
import { Button } from "../../ui/Button";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { FormField } from "../../ui/FormField";
import { UnsavedChangesPrompt } from "../../ui/UnsavedChangesPrompt";
import { parseAmount } from "../costs/costsModel";
import { parseQty } from "./proposalModel";

/** "10.0000" as the server sends it, "10" as a person types it. */
const typed = (amount: string) => amount.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "").replace(".", ",");

/** The buyer records the order already placed with one supplier: real quantities and costs (feature 001 T117, feature 022 T092). Nothing is sent to the supplier. */
export const SupplierOrderForm: React.FC<{
  proposalId: string;
  group: SupplierGroup;
  lines: ProposalLine[];
  onConfirmed: () => void;
  onCancel: () => void;
}> = ({ proposalId, group, lines, onConfirmed, onCancel }) => {
  const { t } = useTranslation();
  const [values, setValues] = useState(() => Object.fromEntries(lines.map((l) => [l.id, { qty: String(l.qty), cost: typed(l.unit_cost_with_recargo) }])));
  const [touched, setTouched] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const read = lines.map((l) => ({ line_id: l.id, qty: parseQty(values[l.id]!.qty), cost_with_recargo: parseAmount(values[l.id]!.cost) }));
  const valid = read.every((r) => r.qty !== null && r.cost_with_recargo !== null);
  const set = (id: string, patch: Partial<{ qty: string; cost: string }>) => {
    setTouched(true);
    setValues({ ...values, [id]: { ...values[id]!, ...patch } });
  };
  const supplier = group.supplier_name ?? "";

  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.confirmSupplierOrder(proposalId, group.supplier_id, read as Array<{ line_id: string; qty: number; cost_with_recargo: string }>);
      onConfirmed();
    } catch (err) {
      setError(errorMessage(err, t("common.error"))); // what was typed stays
    } finally {
      setBusy(false);
      setReviewing(false);
    }
  };

  return (
    <section aria-labelledby="supplier-order-title">
      <UnsavedChangesPrompt dirty={touched} param="propuesta" />
      <h4 id="supplier-order-title">{t("proposals.order.title", { supplier })}</h4>
      <p>{t("proposals.order.hint")}</p>
      {error && (
        <p role="alert" className="mmi-error">
          {error}
        </p>
      )}
      {lines.map((l, i) => {
        const product = [l.sku ?? t("proposals.line.no_sku"), l.product_name].filter(Boolean).join(" · ");
        return (
          <fieldset key={l.id} className="mmi-fieldset">
            <legend>{product}</legend>
            <FormField
              id={`order-qty-${l.id}`}
              label={t("proposals.order.qty", { product })}
              inputMode="numeric"
              value={values[l.id]!.qty}
              onChange={(v) => set(l.id, { qty: v })}
              error={read[i]!.qty === null ? t("errors.invalid_quantity") : undefined}
            />
            <FormField
              id={`order-cost-${l.id}`}
              label={t("proposals.order.cost", { product })}
              inputMode="decimal"
              value={values[l.id]!.cost}
              onChange={(v) => set(l.id, { cost: v })}
              error={read[i]!.cost_with_recargo === null ? t("proposals.order.cost_invalid") : undefined}
            />
          </fieldset>
        );
      })}
      <Button disabled={!valid} onClick={() => setReviewing(true)}>
        {t("proposals.order.confirm")}
      </Button>
      <Button variant="quiet" onClick={onCancel}>
        {t("ui.confirm.cancel")}
      </Button>
      <ConfirmDialog
        open={reviewing}
        title={t("proposals.order.dialog_title")}
        objectLabel={supplier}
        effect={t("proposals.order.dialog_effect")}
        confirmLabel={t("proposals.order.confirm")}
        busy={busy}
        onCancel={() => setReviewing(false)}
        onConfirm={() => void send()}
      />
    </section>
  );
};
