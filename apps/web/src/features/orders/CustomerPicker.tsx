import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, CustomerMatch, errorMessage } from "../../api/client";
import { Button } from "../../ui/Button";
import { FormField } from "../../ui/FormField";

export interface ChosenCustomer {
  customer_ref: number;
  name: string;
}

const matchLabel = (m: CustomerMatch) =>
  [m.name, m.phone_masked, m.email_masked].filter(Boolean).join(" · ");

/** Feature 022 (US2): find a Siweb customer or create one. Only the reference and name are kept with the order. */
export const CustomerPicker: React.FC<{
  value: ChosenCustomer | null;
  onChange: (c: ChosenCustomer | null) => void;
}> = ({ value, onChange }) => {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const [matches, setMatches] = useState<CustomerMatch[] | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: "", phone: "", email: "" });
  const [duplicates, setDuplicates] = useState<CustomerMatch[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fail = (err: unknown) => {
    if (err instanceof ApiError && err.code === "customers_unavailable")
      setUnavailable(true);
    setError(errorMessage(err, t("common.error")));
  };
  const search = async () => {
    setError(null);
    try {
      setMatches((await api.searchCustomers(q.trim())).matches);
    } catch (err) {
      fail(err);
    }
  };
  const create = async (confirmed: boolean) => {
    setError(null);
    if (!form.name.trim() || !(form.phone.trim() || form.email.trim())) {
      setError(t("orders.customer.need_contact"));
      return;
    }
    setBusy(true);
    try {
      const made = await api.createCustomer({
        name: form.name.trim(),
        ...(form.phone.trim() ? { phone: form.phone.trim() } : {}),
        ...(form.email.trim() ? { email: form.email.trim() } : {}),
        ...(confirmed ? { confirm_no_duplicate: true } : {}),
      });
      onChange(made);
      setCreating(false);
      setDuplicates(null);
      setForm({ name: "", phone: "", email: "" });
    } catch (err) {
      if (
        err instanceof ApiError &&
        err.code === "customer_probable_duplicate"
      ) {
        setDuplicates(
          (
            await api
              .searchCustomers(form.phone.trim() || form.email.trim())
              .catch(() => ({ matches: [] }))
          ).matches,
        );
      }
      fail(err); // what was typed stays, also after a stale second factor
    } finally {
      setBusy(false);
    }
  };
  const pick = (m: CustomerMatch) => {
    onChange({ customer_ref: m.customer_ref, name: m.name });
    setMatches(null);
    setDuplicates(null);
    setCreating(false);
  };

  if (value) {
    return (
      <p>
        {t("orders.customer.chosen", { name: value.name })}{" "}
        <Button variant="quiet" small onClick={() => onChange(null)}>
          {t("orders.customer.remove")}
        </Button>
      </p>
    );
  }
  return (
    <fieldset className="mmi-fieldset">
      <legend>{t("orders.customer.title")}</legend>
      <p>{t("orders.customer.none")}</p>
      {error && (
        <p role="alert" className="mmi-error">
          {error}
        </p>
      )}
      {!unavailable && (
        <>
          <FormField
            id="customer-q"
            label={t("orders.customer.search")}
            hint={t("orders.customer.search_hint")}
            value={q}
            onChange={setQ}
            maxLength={80}
          />
          <Button
            variant="secondary"
            small
            disabled={q.trim().length < 2}
            onClick={search}
          >
            {t("orders.customer.search_button")}
          </Button>
          {matches && matches.length === 0 && (
            <p role="status">{t("orders.customer.no_match")}</p>
          )}
          {matches && matches.length > 0 && (
            <ul aria-label={t("orders.customer.results")}>
              {matches.map((m) => (
                <li key={m.customer_ref}>
                  <Button variant="quiet" small onClick={() => pick(m)}>
                    {t("orders.customer.pick", { label: matchLabel(m) })}
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {!creating ? (
            <Button variant="quiet" small onClick={() => setCreating(true)}>
              {t("orders.customer.new")}
            </Button>
          ) : (
            <div>
              <FormField
                id="customer-name"
                label={t("orders.customer.name")}
                value={form.name}
                onChange={(v) => setForm({ ...form, name: v })}
                maxLength={120}
              />
              <FormField
                id="customer-phone"
                label={t("orders.customer.phone")}
                value={form.phone}
                inputMode="numeric"
                onChange={(v) => setForm({ ...form, phone: v })}
                maxLength={30}
              />
              <FormField
                id="customer-email"
                label={t("orders.customer.email")}
                value={form.email}
                onChange={(v) => setForm({ ...form, email: v })}
                maxLength={120}
              />
              <p role="note" className="mmi-hint">
                {t("orders.customer.minimal")}
              </p>
              {duplicates && duplicates.length > 0 && (
                <ul aria-label={t("orders.customer.duplicates")}>
                  {duplicates.map((m) => (
                    <li key={m.customer_ref}>
                      <Button variant="quiet" small onClick={() => pick(m)}>
                        {t("orders.customer.pick", { label: matchLabel(m) })}
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
              <Button small loading={busy} onClick={() => create(false)}>
                {t("orders.customer.create")}
              </Button>
              {duplicates && (
                <Button
                  small
                  variant="secondary"
                  loading={busy}
                  onClick={() => create(true)}
                >
                  {t("orders.customer.create_anyway")}
                </Button>
              )}
            </div>
          )}
        </>
      )}
    </fieldset>
  );
};
