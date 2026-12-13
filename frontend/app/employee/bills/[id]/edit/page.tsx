"use client";

import { useParams } from "next/navigation";

import { BillForm } from "@/components/bills/BillForm";
import { Alert } from "@/components/ui";

export default function EditBill() {
  const { id } = useParams<{ id: string }>();
  const n = Number(id);
  if (!Number.isInteger(n) || n <= 0) return <Alert>Invalid bill link.</Alert>;
  return <BillForm base="/employee" orderId={null} editId={n} />;
}
