"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { EstimateForm } from "@/components/estimates/EstimateForm";
import { Alert, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { estimatesService, type Estimate } from "@/services/estimates";

export default function EditEstimate() {
  const { id } = useParams<{ id: string }>();
  const [e, setE] = useState<Estimate | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    estimatesService.get(Number(id)).then(setE).catch((err) => setError(errorMessage(err)));
  }, [id]);
  if (error) return <Alert>{error}</Alert>;
  if (!e) return <Spinner />;
  if (!e.can.edit) return <Alert>This estimate has been made into a sales order and can't be changed.</Alert>;
  return (
    <>
      <PageHeader title={`Edit ${e.estimate_code}`} subtitle={e.customer_name} />
      <EstimateForm base="/employee" estimate={e} />
    </>
  );
}
