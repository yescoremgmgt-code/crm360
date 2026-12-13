"use client";

import { useParams } from "next/navigation";

import { EstimateView } from "@/components/estimates/EstimateView";
import { Alert } from "@/components/ui";

export default function EstimatePage() {
  const { id } = useParams<{ id: string }>();
  const n = Number(id);
  if (!Number.isInteger(n) || n <= 0) return <Alert>Invalid estimate link.</Alert>;
  return <EstimateView id={n} base="/employee" />;
}
