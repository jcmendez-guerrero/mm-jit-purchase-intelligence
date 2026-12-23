import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, AttentionLine, errorMessage } from "../../api/client";

/** Feature 022 (FR-010): open order lines the buyer must act on, with the reason. No customer data. */
export const AttentionList: React.FC<{ onOpen: (orderId: string) => void }> = ({
  onOpen,
}) => {
  const { t } = useTranslation();
  const [lines, setLines] = useState<AttentionLine[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.getOrderAttention().then(
      (r) => setLines(r.lines),
      (err) => setError(errorMessage(err, t("common.error"))),
    );
  }, [t]);
  if (error)
    return (
      <p role="alert" className="mmi-error">
        {error}
      </p>
    );
  if (!lines || lines.length === 0) return null;
  return (
    <section aria-labelledby="attention-title">
      <h3 id="attention-title">{t("orders.attention.title")}</h3>
      <ul>
        {lines.map((l) => (
          <li key={l.line_id}>
            <button
              type="button"
              className="mmi-link"
              onClick={() => onOpen(l.order_id)}
            >
              {t("orders.attention.item", {
                sku: [l.sku ?? t("common.no_sku"), l.product_name]
                  .filter(Boolean)
                  .join(" · "),
                qty: l.qty,
                reason: t(`orders.attention.reason.${l.reason}`),
              })}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
};
