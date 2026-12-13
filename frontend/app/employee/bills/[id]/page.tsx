"use client";

import { useParams } from "next/navigation";

import { BillView } from "@/components/bills/BillView";
import { Alert } from "@/components/ui";

export default function BillPage() {
  const { id } = useParams<{ id: string }>();
  const billId = Number(id);
  if (!Number.isInteger(billId) || billId <= 0) return <Alert>Invalid bill link.</Alert>;
  return <BillView id={billId} base="/employee" />;
}
