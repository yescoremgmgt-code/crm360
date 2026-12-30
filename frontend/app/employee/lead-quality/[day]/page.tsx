"use client";

import { useParams } from "next/navigation";

import { LeadQualityForm } from "@/components/leads/LeadQuality";
import { Alert } from "@/components/ui";

export default function Page() {
  const { day } = useParams<{ day: string }>();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day ?? "")) return <Alert>That date is not valid.</Alert>;
  return <LeadQualityForm key={day} base="/employee/lead-quality" day={day} />;
}
