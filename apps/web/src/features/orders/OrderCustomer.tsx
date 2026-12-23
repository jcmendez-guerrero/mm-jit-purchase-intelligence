import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, errorMessage } from "../../api/client";
import { Button } from "../../ui/Button";

/** Phone and e-mail read from Siweb when somebody asks, to call when the goods arrive. Kept only while they are on screen (FR-015). */
export const CustomerContact: React.FC<{
  customerRef: number;
  /** Siweb no longer has the customer: the order is now marked for review. */
  onMissing: () => void;
}> = ({ customerRef, onMissing }) => {
  const { t } = useTranslation();
  const [contact, setContact] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const show = async () => {
    setError(null);
    try {
      const c = await api.getCustomerContact(customerRef);
      setContact(
        [c.phone, c.email].filter(Boolean).join(" · ") ||
          t("orders.detail.contact_none"),
      );
    } catch (err) {
      if (err instanceof ApiError && err.code === "unknown_customer")
        onMissing();
      else setError(errorMessage(err, t("common.error")));
    }
  };
  return (
    <p>
      {error && (
        <span role="alert" className="mmi-error">
          {error}{" "}
        </span>
      )}
      <span role="status">{contact}</span>{" "}
      <Button
        small
        variant="quiet"
        onClick={() => (contact ? setContact(null) : void show())}
      >
        {t(contact ? "orders.detail.contact_hide" : "orders.detail.contact")}
      </Button>
    </p>
  );
};

const REASONS = ["legal_claim", "authority_request"] as const;

/** The administrator's view of blocked customer data, with a recorded reason (FR-019). */
export const BlockedCustomer: React.FC<{ orderId: string }> = ({ orderId }) => {
  const { t } = useTranslation();
  const [reason, setReason] = useState<(typeof REASONS)[number] | "">("");
  const [shown, setShown] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const show = async () => {
    if (!reason) return;
    setError(null);
    try {
      const c = await api.getBlockedCustomer(orderId, reason);
      setShown(
        t("orders.blocked_view.result", {
          name: c.customer_name ?? "—",
          ref: c.customer_ref ?? "—",
        }),
      );
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };
  return (
    <div>
      {error && (
        <p role="alert" className="mmi-error">
          {error}
        </p>
      )}
      <label htmlFor="blocked-reason">{t("orders.blocked_view.reason")}</label>{" "}
      <select
        id="blocked-reason"
        className="mmi-input"
        value={reason}
        aria-describedby="blocked-hint"
        onChange={(e) => {
          setReason(e.target.value as typeof reason);
          setShown(null);
        }}
      >
        <option value="">{t("orders.blocked_view.choose")}</option>
        {REASONS.map((r) => (
          <option key={r} value={r}>
            {t(`orders.blocked_view.${r}`)}
          </option>
        ))}
      </select>{" "}
      <Button small variant="secondary" disabled={!reason} onClick={show}>
        {t("orders.blocked_view.show")}
      </Button>
      <p id="blocked-hint" className="mmi-hint">
        {t("orders.blocked_view.hint")}
      </p>
      <p role="status">{shown}</p>
    </div>
  );
};
