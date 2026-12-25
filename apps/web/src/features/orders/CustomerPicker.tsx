import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, CustomerMatch } from "../../api/client";
import { ActionError } from "../../ui/ActionError";
import { Button } from "../../ui/Button";
import { ConfirmDialog } from "../../ui/ConfirmDialog";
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
  /** Prefix of the field ids, for a second picker on the same page. */
  id?: string;
  /** Only find a customer: no creation, and no "optional" wording. */
  searchOnly?: boolean;
  /** The customer the order already has: the one chosen here replaces it. */
  current?: string | null;
}> = ({
  value,
  onChange,
  id = "customer",
  searchOnly = false,
  current = null,
}) => {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const [matches, setMatches] = useState<CustomerMatch[] | null>(null);
  const [enabled, setEnabled] = useState<boolean | null>(null); // null: not known yet, nothing offered
  const [reviewing, setReviewing] = useState(false);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: "", phone: "", email: "" });
  const [duplicates, setDuplicates] = useState<CustomerMatch[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    api.getCustomersStatus().then(
      (s) => alive && setEnabled(s.enabled),
      () => alive && setEnabled(true), // unknown: let the person try, a failure is told then
    );
    return () => {
      alive = false;
    };
  }, []);

  // A failure keeps the controls and what was typed, so the person can try again.
  const type = (patch: Partial<typeof form>) => {
    setForm({ ...form, ...patch });
    setDuplicates(null); // other data: the answer about duplicates no longer applies
  };
  const review = () => {
    setError(null);
    if (!form.name.trim() || !(form.phone.trim() || form.email.trim()))
      setError(t("orders.customer.need_contact"));
    else setReviewing(true);
  };
  const search = async () => {
    setError(null);
    try {
      setMatches((await api.searchCustomers(q.trim())).matches);
    } catch (err) {
      setError(err);
    }
  };
  const create = async (confirmed: boolean) => {
    setError(null);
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
      )
        setDuplicates(err.matches ?? []);
      setError(err); // what was typed stays, also after a stale second factor
    } finally {
      setBusy(false);
      setReviewing(false);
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
      <legend>
        {t(searchOnly ? "orders.col.customer" : "orders.customer.title")}
      </legend>
      {!searchOnly && (
        <p>
          {current
            ? t("orders.customer.replace", { name: current })
            : t("orders.customer.none")}
        </p>
      )}
      {enabled === false && <p>{t("errors.customers_unavailable")}</p>}
      <ActionError error={error} />
      {enabled && (
        <>
          <FormField
            id={`${id}-q`}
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
            <p role="status">
              {t(
                searchOnly
                  ? "orders.customer.no_match_search"
                  : "orders.customer.no_match",
              )}
            </p>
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
          {searchOnly ? null : !creating ? (
            <Button variant="quiet" small onClick={() => setCreating(true)}>
              {t("orders.customer.new")}
            </Button>
          ) : (
            <div>
              <FormField
                id={`${id}-name`}
                label={t("orders.customer.name")}
                value={form.name}
                onChange={(v) => type({ name: v })}
                maxLength={120}
              />
              <FormField
                id={`${id}-phone`}
                label={t("orders.customer.phone")}
                value={form.phone}
                inputMode="numeric"
                onChange={(v) => type({ phone: v })}
                maxLength={30}
              />
              <FormField
                id={`${id}-email`}
                label={t("orders.customer.email")}
                value={form.email}
                onChange={(v) => type({ email: v })}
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
              {!duplicates && (
                <Button small loading={busy} onClick={review}>
                  {t("orders.customer.create")}
                </Button>
              )}
              <ConfirmDialog
                open={reviewing}
                title={t("orders.customer.confirm_title")}
                objectLabel={[form.name, form.phone, form.email]
                  .map((v) => v.trim())
                  .filter(Boolean)
                  .join(" · ")}
                effect={t("orders.customer.confirm_effect")}
                confirmLabel={t("orders.customer.create")}
                busy={busy}
                onCancel={() => setReviewing(false)}
                onConfirm={() => create(false)}
              />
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
