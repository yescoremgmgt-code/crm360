"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { BillForm } from "@/components/bills/BillForm";
import { Spinner } from "@/components/ui";

function Inner() {
  const order = Number(useSearchParams().get("order"));
  return <BillForm base="/employee" orderId={Number.isInteger(order) && order > 0 ? order : null} />;
}

export default function NewBill() {
  return (
    <Suspense fallback={<Spinner />}>
      <Inner />
    </Suspense>
  );
}
