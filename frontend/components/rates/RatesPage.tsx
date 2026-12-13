"use client";

import { useEffect, useState } from "react";

import { FileCoverCalculator } from "@/components/rates/FileCoverCalculator";
import { RateCardSettings } from "@/components/rates/RateCardSettings";
import { Alert, Card, PageHeader } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { ratesService, type RateMeta } from "@/services/rates";

/** v2.15: Rate Calculator page (sales, management, Boss). */
export function RatesPage() {
  const [meta, setMeta] = useState<RateMeta | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    ratesService.meta().then(setMeta).catch((e) => setError(errorMessage(e)));
  }, []);
  if (error) return <Alert>{error}</Alert>;
  if (!meta) return null;
  if (!meta.can_use) return <Alert>The rate calculator is for sales and management.</Alert>;
  return (
    <>
      <PageHeader title="Rate Calculator" subtitle="File covers — one exact rate per file, before GST." />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,26rem)_1fr]">
        <Card className="p-5">
          <FileCoverCalculator />
        </Card>
        {meta.sees_costs && <RateCardSettings canEdit={meta.can_edit} />}
      </div>
    </>
  );
}
