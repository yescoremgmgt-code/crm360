"use client";

import { EstimateForm } from "@/components/estimates/EstimateForm";
import { PageHeader } from "@/components/ui";

export default function NewEstimate() {
  return (
    <>
      <PageHeader title="New estimate" subtitle="Quotation for a customer — no GST. Valid for 10 days unless you change it." />
      <EstimateForm base="/employee" />
    </>
  );
}
