import React from "react";
import { useTranslation } from "react-i18next";
import { Link, useInRouterContext } from "react-router-dom";
import type { CoveredOrder } from "../../api/client";
import { orderLabel } from "./proposalModel";

/** A customer order named by date and SKU; a link to it for the roles that can open "Pedidos" (feature 022, FR-011). */
export const OrderLink: React.FC<{ order: CoveredOrder; sku: string | null | undefined; canOpen: boolean }> = ({ order, sku, canOpen }) => {
  const { t } = useTranslation();
  const inRouter = useInRouterContext();
  const label = orderLabel(t, order, sku);
  return canOpen && inRouter ? <Link to={`/pedidos?pedido=${encodeURIComponent(order.order_id)}`}>{label}</Link> : <>{label}</>;
};
