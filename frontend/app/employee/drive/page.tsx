"use client";

import { Suspense } from "react";

import { DrivePage } from "@/components/drive/DrivePage";
import { Spinner } from "@/components/ui";

export default function Drive() {
  return (
    <Suspense fallback={<Spinner />}>
      <DrivePage base="/employee" />
    </Suspense>
  );
}
