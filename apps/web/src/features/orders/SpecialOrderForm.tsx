import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, errorMessage, SpecialOrder } from "../../api/client";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { FormField } from "../../ui/FormField";
import { ChosenCustomer, CustomerPicker } from "./CustomerPicker";
import {
  DESCRIPTION_MAX,
  DraftLine,
  emptyLine,
  lineError,
  registeredKey,
  stockText,
  toRequest,
} from "./ordersModel";

/** Feature 022 (US1): register a customer special order for one or more products. Its units join the current draft or the next proposal. */
export const SpecialOrderForm: React.FC<{
  onRegistered?: () => void;
}> = ({ onRegistered }) => {
  const { t } = useTranslation();
  const [lines, setLines] = useState<DraftLine[]>([emptyLine()]);
  const [dateNeeded, setDateNeeded] = useState("");
  const [query, setQuery] = useState<string[]>([""]);
  const [found, setFound] = useState<
    Record<number, Array<{ sku: string; name: string | null }>>
  >({});
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<SpecialOrder | null>(null);
  const [customer, setCustomer] = useState<ChosenCustomer | null>(null);
  const [key, setKey] = useState(() => crypto.randomUUID()); // one key per order, so a retry after a lost answer does not register it twice

  const setLine = (i: number, patch: Partial<DraftLine>) =>
    setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  const search = async (i: number) => {
    const q = (query[i] ?? "").trim();
    if (q.length < 2) return;
    try {
      setFound((f) => ({ ...f, [i]: [] }));
      const r = await api.searchOrderProducts(q);
      setFound((f) => ({ ...f, [i]: r.products }));
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };
  const pick = async (i: number, p: { sku: string; name: string | null }) => {
    setLines((ls) =>
      ls.map((l, j) =>
        j === i ? { sku: p.sku, name: p.name, description: "", qty: l.qty } : l,
      ),
    );
    const stock = await api.getOrderProductStock(p.sku).then(
      (r) => r.stock,
      () => null,
    ); // no figure never blocks the order
    setLines((ls) => ls.map((l) => (l.sku === p.sku ? { ...l, stock } : l)));
  };
  const submit = async () => {
    setError(null);
    const req = toRequest(lines, dateNeeded);
    if ("invalid" in req) {
      setErrors(
        Object.fromEntries(
          lines.map((l, i) => [i, lineError(l)]).filter(([, e]) => e),
        ) as Record<number, string>,
      );
      return;
    }
    setErrors({});
    setBusy(true);
    try {
      let order = await api.createSpecialOrder(req, key);
      if (customer) {
        try {
          order = await api.editSpecialOrder(order.id, {
            version: order.version,
            customer_ref: customer.customer_ref,
          });
        } catch (err) {
          setError(
            `${t("orders.customer.link_failed")} ${errorMessage(err, "")}`.trim(),
          ); // the order is saved; the customer can be linked later
        }
      }
      setDone(order);
      setCustomer(null);
      setLines([emptyLine()]);
      setQuery([""]);
      setFound({});
      setDateNeeded("");
      setKey(crypto.randomUUID());
      onRegistered?.();
    } catch (err) {
      if (err instanceof ApiError && err.code === "idempotency_key_reuse") {
        // An earlier attempt did arrive, with other content: show it in the list; pressing again registers this as another order.
        setError(t("orders.already_registered"));
        setKey(crypto.randomUUID());
        onRegistered?.();
        return;
      }
      setError(errorMessage(err, t("common.error"))); // what was typed stays, so the employee can retry
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title={t("orders.new")}>
      {error && (
        <p role="alert" className="mmi-error">
          {error}
        </p>
      )}
      {lines.map((l, i) => (
        <fieldset key={i} className="mmi-fieldset">
          <legend>{t("orders.line", { n: i + 1 })}</legend>
          {l.sku ? (
            <p>
              {t("orders.chosen", { sku: l.sku, name: l.name ?? "" })}
              {l.stock !== undefined ? ` · ${stockText(t, l.stock)}` : ""}{" "}
              <Button
                variant="quiet"
                small
                onClick={() => setLine(i, { sku: null, name: null })}
              >
                {t("orders.change_product")}
              </Button>
            </p>
          ) : (
            <>
              <FormField
                id={`order-q-${i}`}
                label={t("orders.search")}
                hint={t("orders.search_hint")}
                value={query[i] ?? ""}
                onChange={(v) =>
                  setQuery((q) => q.map((x, j) => (j === i ? v : x)))
                }
                maxLength={60}
              />
              <Button variant="secondary" small onClick={() => search(i)}>
                {t("orders.search_button")}
              </Button>
              {found[i] && found[i]!.length === 0 && (
                <p role="status">{t("orders.no_products")}</p>
              )}
              {found[i] && found[i]!.length > 0 && (
                <ul aria-label={t("orders.results")}>
                  {found[i]!.map((p) => (
                    <li key={p.sku}>
                      <Button
                        variant="quiet"
                        small
                        onClick={() => pick(i, p)}
                      >
                        {t("orders.pick", { sku: p.sku, name: p.name ?? "" })}
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
              <FormField
                id={`order-desc-${i}`}
                label={t("orders.description")}
                hint={t("orders.description_hint")}
                value={l.description}
                onChange={(v) => setLine(i, { description: v })}
                maxLength={DESCRIPTION_MAX}
              />
              <p role="note" className="mmi-hint">
                {t("orders.health_warning")}
              </p>
            </>
          )}
          <FormField
            id={`order-qty-${i}`}
            label={t("common.quantity")}
            value={l.qty}
            inputMode="numeric"
            onChange={(v) => setLine(i, { qty: v })}
            error={errors[i] ? t(errors[i]!) : undefined}
          />
          {lines.length > 1 && (
            <Button
              variant="quiet"
              small
              onClick={() => {
                setLines((ls) => ls.filter((_, j) => j !== i));
                setQuery((q) => q.filter((_, j) => j !== i));
                setFound({});
              }}
            >
              {t("orders.remove_line")}
            </Button>
          )}
        </fieldset>
      ))}
      <Button
        variant="secondary"
        onClick={() => {
          setLines((ls) => [...ls, emptyLine()]);
          setQuery((q) => [...q, ""]);
        }}
      >
        {t("orders.add_line")}
      </Button>
      <CustomerPicker value={customer} onChange={setCustomer} />
      <FormField
        id="order-date"
        type="date"
        label={t("orders.date_needed")}
        value={dateNeeded}
        onChange={setDateNeeded}
      />
      <Button onClick={submit} loading={busy}>
        {t("orders.register")}
      </Button>
      {done && (
        <div role="status">
          <p>{t(registeredKey(done))}</p>
          <ul>
            {done.lines.map((l) => (
              <li key={l.id}>
                {l.sku ?? l.description} · {t(`orders.state.${l.state}`)}
                {l.sku && l.stock !== undefined
                  ? ` · ${stockText(t, l.stock)}`
                  : ""}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
};
