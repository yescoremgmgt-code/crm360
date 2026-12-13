"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** v2.44: Ad Accounts is now the Funds tab of each Marketing client. */
export default function Page() {
  const router = useRouter();
  useEffect(() => { router.replace("/admin/marketing"); }, [router]);
  return null;
}
