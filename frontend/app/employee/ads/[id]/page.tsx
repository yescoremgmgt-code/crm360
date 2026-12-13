"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect } from "react";

import { marketingService } from "@/services/marketing";

/** v2.44: an old Ad Accounts link opens the matching Marketing client's Funds tab. */
export default function Page() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  useEffect(() => {
    marketingService.byAdClient(Number(id))
      .then((r) => router.replace(r.client_id ? `/employee/marketing/${r.client_id}?tab=funds` : "/employee/marketing"))
      .catch(() => router.replace("/employee/marketing"));
  }, [id, router]);
  return null;
}
