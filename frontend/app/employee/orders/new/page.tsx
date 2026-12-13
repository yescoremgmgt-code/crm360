"use client";

import { OrderFormPage } from "@/components/orders/OrderFormPage";

export default function NewOrderPage() {
  return <OrderFormPage mode="create" base="/employee/orders" />;
}
