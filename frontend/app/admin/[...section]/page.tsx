"use client";

import { PlannedFeature } from "@/components/PlannedFeature";
import { ADMIN_NAV } from "@/lib/nav";

export default function AdminPlannedPage() {
  return <PlannedFeature nav={ADMIN_NAV} />;
}
