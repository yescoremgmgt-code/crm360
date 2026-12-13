"use client";

import { ArrowRight, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Badge, Card } from "@/components/ui";
import { cplText, leadReportsService, rupees, STATUS_TONE, type LeadOverview } from "@/services/leadReports";

/** Dashboard card: yesterday's lead report at a glance. Hidden for people who can't see lead reports. */
export function LeadReportCard({ base }: { base: "/admin/lead-reports" | "/employee/lead-reports" }) {
  const [o, setO] = useState<LeadOverview | null>(null);
  useEffect(() => {
    leadReportsService.overview().then(setO).catch(() => setO(null));
  }, []);
  if (!o) return null;
  const has = o.status === "submitted" || o.status === "late";
  return (
    <Card className="mt-6 p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <TrendingUp className="h-4 w-4 text-slate-400" aria-hidden /> Leads · {o.period_label}
        </h2>
        <div className="flex items-center gap-2">
          <Badge tone={STATUS_TONE[o.status]}>{o.status_label}</Badge>
          <Link href={`${base}/${o.report_date}`} className="inline-flex items-center gap-1 text-sm font-medium text-navy-700 hover:text-navy-900">
            {has ? "Open" : o.can_edit ? "Fill report" : "Open"} <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        </div>
      </div>
      {has ? (
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
          <Mini label="Leads" value={String(o.totals.leads)} />
          <Mini label="Spent" value={rupees(o.totals.spend)} />
          <Mini label="Cost per lead" value={cplText(o.totals.spend, o.totals.leads, o.totals.cpl)} />
          {o.by_platform.map((p) => (
            <Mini key={p.key} label={p.label} value={`${p.leads} · ${cplText(p.spend, p.leads, p.cpl)}`} />
          ))}
        </div>
      ) : (
        <p className="text-sm text-slate-600">
          {o.status === "missing" ? `Not submitted — it was due at ${o.due_time} today.` : `Due today by ${o.due_time}.`}
          {o.reporters.length ? ` Filled by ${o.reporters.join(", ")}.` : " Nobody has the Daily lead report role yet."}
        </p>
      )}
    </Card>
  );
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs text-slate-500">{label}</div>
      <div className="font-semibold tabular-nums text-slate-900">{value}</div>
    </div>
  );
}
