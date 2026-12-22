import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, errorMessage } from "../../api/client";
import { Button } from "../../ui/Button";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
import { FormField } from "../../ui/FormField";

/** Feature 022 (FR-018): an administrator blocks a customer's data in all their special orders after an erasure request. */
export const CustomerErasure: React.FC = () => {
  const { t } = useTranslation();
  const [ref, setRef] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const valid = /^\d{1,12}$/.test(ref.trim());

  const erase = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await api.eraseCustomer(Number(ref.trim()));
      setResult(t("orders.erasure.done", { count: out.blocked_orders }));
      setOpen(false);
      setRef("");
    } catch (err) {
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
      <FormField
        id="erasure-ref"
        label={t("orders.erasure.ref")}
        value={ref}
        inputMode="numeric"
        onChange={setRef}
        maxLength={12}
      />
      <Button variant="danger" disabled={!valid} onClick={() => setOpen(true)}>
        {t("orders.erasure.action")}
      </Button>
      <ConfirmDialog
        open={open}
        tone="danger"
        title={t("orders.erasure.confirm_title")}
        effect={t("orders.erasure.confirm_effect")}
        confirmLabel={t("orders.erasure.action")}
        busy={busy}
        onCancel={() => setOpen(false)}
        onConfirm={erase}
      />
    </section>
  );
};
