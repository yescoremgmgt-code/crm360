"use client";

import { useParams } from "next/navigation";

import { LeadReportForm } from "@/components/leads/LeadReportForm";
import { Alert } from "@/components/ui";

export default function LeadReportDayPage() {
  const { day } = useParams<{ day: string }>();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day ?? "")) return <Alert>That date is not valid.</Alert>;
  return <LeadReportForm key={day} base="/employee/lead-reports" day={day} />;
}
