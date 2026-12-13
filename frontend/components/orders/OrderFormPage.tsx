"use client";

import { useEffect, useState } from "react";

import { OrderForm } from "@/components/orders/OrderForm";
import { Alert, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { ordersService, type Order, type OrderMeta } from "@/services/orders";

/** New / edit / modify page: loads what the form needs and checks the person may do it. */
export function OrderFormPage({
  mode,
  orderId,
  base,
}: {
  mode: "create" | "edit" | "modify";
  orderId?: number;
  base: "/admin/orders" | "/employee/orders";
}) {
  const [meta, setMeta] = useState<OrderMeta | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  // v2.54: Repeat Order — /orders/new?repeat=<id> fills in the client from that order
  const [repeatId, setRepeatId] = useState<number | null | undefined>(undefined);
  const [repeatFrom, setRepeatFrom] = useState<Order | null>(null);

  useEffect(() => {
    ordersService.meta().then(setMeta).catch((e) => setError(errorMessage(e)));
    if (orderId) ordersService.get(orderId).then(setOrder).catch((e) => setError(errorMessage(e)));
    const r = mode === "create" ? Number(new URLSearchParams(window.location.search).get("repeat") || 0) : 0;
    setRepeatId(r > 0 ? r : null);
    if (r > 0) ordersService.get(r).then(setRepeatFrom).catch((e) => setError(errorMessage(e)));
  }, [orderId, mode]);

  if (error) return <Alert>{error}</Alert>;
  if (!meta || (orderId && !order) || repeatId === undefined || (repeatId && !repeatFrom)) return <Spinner />;
  if (mode === "create" && !meta.can_create) return <Alert>Only salespeople and management can create sales orders.</Alert>;
  if (mode === "edit" && !order?.can.edit) return <Alert>This order can&apos;t be edited at its current stage.</Alert>;
  if (mode === "modify" && !order?.can.modify) return <Alert>Only the Boss, Satish Sir and Lallan Sir can modify an order, and only before it reaches production.</Alert>;

  const title =
    mode === "create" ? (repeatFrom ? `Repeat order of ${repeatFrom.order_code}` : "New sales order") : mode === "edit" ? `Edit ${order!.order_code}` : `Modify ${order!.order_code}`;
  return (
    <>
      <PageHeader
        title={title}
        subtitle={mode === "create" ? "Fields marked * are needed to submit; you can save a draft any time." : order!.customer_name}
      />
      {mode === "modify" && order && order.stage !== "management" && (
        // v2.27: modifying after review — say what it may affect
        <div className="mb-4 space-y-2">
          <Alert tone="amber">
            This order is already at <b>{order.stage_label}</b>. It stays there after your change.
            {["designing", "design", "sales_review", "plate"].includes(order.stage) && " If you change products, sizes or printing details, the designer may need to redo the design — they will be told."}
          </Alert>
          {order.bill && (
            <Alert tone="amber">A bill ({order.bill.invoice_no}) already exists for this order. If the amount changes, edit the bill too.</Alert>
          )}
        </div>
      )}
      <OrderForm mode={mode} order={order ?? undefined} meta={meta} base={base} repeatFrom={repeatFrom ?? undefined} />
    </>
  );
}
