import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, errorMessage, type PageOf, type PageRequest, SupplierReviewItem, SupplierSummary } from "../../api/client";
import { formatDate } from "../../i18n/formatters";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { DataTable, type Column } from "../../ui/DataTable";
import { useTableView, type TableView } from "../../ui/useTableView";

interface Props {
  view: TableView<PageOf<SupplierReviewItem>>;
  suppliers: SupplierSummary[];
  onChanged: () => void;
}

const KINDS = [
  "possible_duplicate", "proposal_reallocation", "payment_terms_unparsed", "link_no_match", "link_ambiguous", "link_inactive_supplier",
  "link_removed", "currency_mismatch", "vat_conflict", "vat_differs", "fx_rate_missing", "fx_rate_stale",
];
/** Kinds whose detail says something people can read: a product by its SKU (feature 022) or a currency. */
const DETAIL_KINDS = new Set(["vat_differs", "vat_conflict", "link_removed", "fx_rate_missing", "fx_rate_stale"]);

const loadItems = (q: PageRequest) => api.getPage<PageOf<SupplierReviewItem>>("/suppliers/review-items/page", q);      // the service returns the open ones

export const useSupplierReview = () => {
  const { t } = useTranslation();
  return useTableView<PageOf<SupplierReviewItem>>({
    id: "revision",
    load: loadItems,
    prefixed: true,
    sorts: ["kind", "created"],
    filters: [{ param: "tipo", query: "kind", label: t("suppliers.review.kind"), options: KINDS.map((c) => ({ value: c, label: t(`suppliers.review.kind.${c}`) })) }],
  });
};

/** Possible duplicates and proposal lines to reassign. A merge is always an explicit choice here, never automatic. */
export const SupplierReview: React.FC<Props> = ({ view, suppliers, onChanged }) => {
  const { t } = useTranslation();
  const [target, setTarget] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const resolve = async (item: SupplierReviewItem, decision: "merge_into" | "keep_both" | "ignore") => {
    setError(null);
    try {
      await api.resolveSupplierReviewItem(item.id, decision, decision === "merge_into" ? target[item.id] : undefined);
      setNote(decision === "merge_into" ? t("suppliers.review.merged") : t("suppliers.review.resolved"));
      onChanged();
    } catch (err) {
      setError(errorMessage(err, t("common.error")));
    }
  };

  const columns: Column<SupplierReviewItem>[] = [
    { id: "kind", header: t("suppliers.review.kind"), cell: (i) => <strong>{t(`suppliers.review.kind.${i.kind}`, { defaultValue: i.kind })}</strong> },
    { id: "supplier", header: t("common.supplier"), cell: (i) => i.supplier_name ?? "—" },
    { id: "detail", header: t("suppliers.review.detail"), cell: (i) => (i.kind === "payment_terms_unparsed" ? t("suppliers.review.terms_hint") : DETAIL_KINDS.has(i.kind) ? i.detail : "—") },
    { id: "created", header: t("suppliers.review.created"), cell: (i) => formatDate(i.created_at) },
    {
      id: "actions",
      header: t("common.actions"),
      cell: (item) => (
        <div className="mmi-actions">
          {item.kind === "possible_duplicate" && (
            <>
              <select aria-label={t("suppliers.review.merge_into")} value={target[item.id] ?? ""} onChange={(e) => setTarget({ ...target, [item.id]: e.target.value })}>
                <option value="">{t("suppliers.review.merge_pick")}</option>
                {suppliers.filter((s) => s.id !== item.supplier_id && s.status !== "deactivated").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
              <Button small variant="secondary" disabled={!target[item.id]} onClick={() => void resolve(item, "merge_into")}>{t("suppliers.review.merge")}</Button>
              <Button small variant="secondary" onClick={() => void resolve(item, "keep_both")}>{t("suppliers.review.keep")}</Button>
            </>
          )}
          <Button small variant="secondary" onClick={() => void resolve(item, "ignore")}>{t("suppliers.review.ignore")}</Button>
        </div>
      ),
    },
  ];

  return (
    <Card as="section" aria-labelledby="review-title">
      <h3 id="review-title">{t("suppliers.review.title")}</h3>
      <DataTable id={view.id} ariaLabel={t("suppliers.review.title")} columns={columns} rows={view.answer?.items ?? []} rowKey={(i) => i.id} view={view} emptyTitle={t("suppliers.review.empty")} emptyHint="" />
      {error && <p role="alert" className="mmi-error">{error}</p>}
      {note && <p role="status" className="mmi-notice">{note}</p>}
    </Card>
  );
};
