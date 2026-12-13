"use client";

import { useParams } from "next/navigation";

import { OrderDetail } from "@/components/orders/OrderDetail";
import { Alert } from "@/components/ui";

export default function OrderPage() {
  const { id } = useParams<{ id: string }>();
  const orderId = Number(id);
  if (!Number.isInteger(orderId) || orderId <= 0) return <Alert>Invalid order link.</Alert>;
  return <OrderDetail orderId={orderId} base="/employee/orders" />;
}
