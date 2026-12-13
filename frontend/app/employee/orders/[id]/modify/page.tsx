"use client";

import { useParams } from "next/navigation";

import { OrderFormPage } from "@/components/orders/OrderFormPage";
import { Alert } from "@/components/ui";

export default function OrderFormRoute() {
  const { id } = useParams<{ id: string }>();
  const orderId = Number(id);
  if (!Number.isInteger(orderId) || orderId <= 0) return <Alert>Invalid order link.</Alert>;
  return <OrderFormPage mode="modify" orderId={orderId} base="/employee/orders" />;
}
