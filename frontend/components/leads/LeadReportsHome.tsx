"use client";

import { BarChart3, Eye, FileSpreadsheet, History, PenLine, Star, Target } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { CategoryBars, ChartCard, SERIES, TrendLines } from "@/components/Charts";
import { Alert, Badge, Card, cx, Field, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  cplText, dayLabel, isoDay, leadReportsService, n, rupees, STATUS_TONE,
  type FundPair, type LeadConfig, type LeadHistory,
} from "@/services/leadReports";

const daysAgo = (k: number) => { const d = new Date(); d.setDate(d.getDate() - k); return isoDay(d); };

/** Lead reports: today's status, totals, charts and day-by-day history. Boss and lead reporters only. */
export function LeadReportsHome({ base }: { base: "/admin/lead-reports" | "/employee/lead-reports" }) {
  const [cfg, setCfg] = useState<LeadConfig | null>(null);
  const [start, setStart] = useState(daysAgo(29));
  const [end, setEnd] = useState(daysAgo(0));
  const [h, setH] = useState<LeadHistory | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [funds, setFunds] = useState<FundPair[] | null>(null); // v2.56: each ad account's last available funds

  useEffect(() => {
    leadReportsService.config().then(setCfg).catch((e) => setError(errorMessage(e)));
    leadReportsService.fundPairs().then(setFunds).catch(() => setFunds([]));
  }, []);
  useEffect(() => {
    if (!start || !end) return;
    leadReportsService.history(start, end).then(setH).catch((e) => setError(errorMessage(e)));
  }, [start, end]);

  const series = useMemo(() => {
    if (!h) return [];
    return [...h.days].reverse().filter((d) => d.leads !== null).map((d) => ({
      day: d.report_date,
      Leads: d.leads ?? 0,
      Meta: d.platforms.meta?.leads ?? 0,
      Google: d.platforms.google?.leads ?? 0,
      Website: d.platforms.website?.leads ?? 0,
      Spent: n(d.spend) ?? 0,
      CPL: n(d.cpl) ?? 0,
    }));
  }, [h]);

  if (error && !h) return <Alert>{error}</Alert>;
  if (!cfg || !h) return <Spinner />;
  const yesterday = cfg.latest_complete;
  const y = h.days.find((d) => d.report_date === yesterday);

  return (
    <>
      <PageHeader
        title="Daily lead report"
        subtitle={`Leads and ad spend per 24 hours (${cfg.cutoff_time} to ${cfg.cutoff_time} next day)${cfg.reporters.length ? `, filled by ${cfg.reporters.join(", ")}` : ""}, due by ${cfg.due_time}. Click a row for the full report.`}
        actions={
          <div className="flex flex-wrap gap-2">
            {/* v2.106 */}
            <Link href={`${base}/ad-sets`} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <Target className="h-4 w-4" aria-hidden /> Ad sets
            </Link>
            <Link href={`${base}/ad-sets/report`} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <BarChart3 className="h-4 w-4" aria-hidden /> Ad set report
            </Link>
            <Link href={base === "/admin/lead-reports" ? "/admin/lead-quality" : "/employee/lead-quality"} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <Star className="h-4 w-4" aria-hidden /> Lead quality
            </Link>
            {cfg.is_reporter && (
              <Link href={`${base}/import`} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                <History className="h-4 w-4" aria-hidden /> Add past records
              </Link>
            )}
            {cfg.is_reporter ? (
              <Link href={`${base}/${yesterday}`} className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-navy-800">
                <PenLine className="h-4 w-4" aria-hidden /> {y && y.leads !== null ? "Latest report" : "Fill latest report"}
              </Link>
            ) : (
              <Link href={`${base}/${yesterday}`} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                <Eye className="h-4 w-4" aria-hidden /> Latest report in detail
              </Link>
            )}
            <a href={leadReportsService.exportUrl(start, end)} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <FileSpreadsheet className="h-4 w-4" aria-hidden /> Export to Excel
            </a>
          </div>
        }
      />
      {!cfg.reporters.length && cfg.is_boss && (
        <div className="mb-4">
          <Alert tone="amber">
            Nobody fills this report yet. Go to <Link href="/admin/settings" className="font-medium underline">Settings → Daily lead report</Link> and tick Hitesh under &quot;Who fills it&quot;.
          </Alert>
        </div>
      )}

      <Card className="mb-4 flex flex-wrap items-end gap-3 p-3">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm" role="group" aria-label="Period">
          {([["7 days", 6], ["30 days", 29], ["90 days", 89]] as const).map(([label, k]) => (
            <button key={label} onClick={() => { setStart(daysAgo(k)); setEnd(daysAgo(0)); }}
              className={cx("rounded-md px-3 py-1.5", start === daysAgo(k) && end === daysAgo(0) ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-100")}>
              {label}
            </button>
          ))}
        </div>
        <div className="w-40"><Field label="From" name="from" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></div>
        <div className="w-40"><Field label="To" name="to" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></div>
      </Card>

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Leads" value={String(h.totals.leads)} />
        <Stat label="Amount spent" value={rupees(h.totals.spend)} />
        <Stat label="Cost per lead" value={cplText(h.totals.spend, h.totals.leads, h.totals.cpl)} />
        <Stat label="Days with records" value={`${h.submitted_days}`}
          hint={[h.late_days ? `${h.late_days} late` : "", h.past_days ? `${h.past_days} past records` : ""].filter(Boolean).join(" · ") || undefined} />
        <Stat label="Days missing" value={`${h.missing_days}`} tone={h.missing_days ? "red" : undefined} />
      </div>

      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        <ChartCard title="Leads per 24 hours" subtitle={`By platform · each bar starts ${cfg.cutoff_time} that day`}>
          <CategoryBars data={series.map((d) => ({ ...d, day: dayLabel(d.day) }))} category="day" stacked verticalLabels height={300}
            series={[{ key: "Meta", label: "Meta", color: SERIES[0] }, { key: "Google", label: "Google", color: SERIES[1] }, { key: "Website", label: "Website", color: SERIES[2] }]} />
        </ChartCard>
        <ChartCard title="Cost per lead (₹)" subtitle="All platforms together">
          <TrendLines data={series} x="day" xFormat={dayLabel} verticalLabels series={[{ key: "CPL", label: "Cost per lead", color: SERIES[0] }]} />
        </ChartCard>
      </div>

      <div className="mb-4 grid gap-4 md:grid-cols-2">
        <Breakdown title="By platform" rows={h.by_platform} />
        <Breakdown title="By business" rows={h.by_business} />
      </div>

      {funds && funds.length > 0 && (
        <Card className="mb-4 p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">Ad funds — available now</h2>
            <a href={leadReportsService.fundsExportUrl(start, end)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <FileSpreadsheet className="h-4 w-4" aria-hidden /> Funds history (Excel)
            </a>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {funds.map((f) => (
              <div key={`${f.business}|${f.platform}`} className="rounded-lg border border-slate-200 p-3">
                <div className="text-xs text-slate-500">{f.business_label} – {f.platform_label}</div>
                <div className="text-lg font-semibold tabular-nums text-slate-900">{rupees(f.previous)}</div>
                {f.previous_date && <div className="text-xs text-slate-500">as of the report of {dayLabel(f.previous_date)}</div>}
              </div>
            ))}
          </div>
          <p className="mt-2 text-xs text-slate-500">The Excel has, for each ad account and report: previous funds, funds added, available, funds used, leads and cost per lead, for the dates chosen above.</p>
        </Card>
      )}

      <Card className="overflow-x-auto p-0">
        <table className="w-full min-w-[720px] text-sm">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
              <th className="px-3 py-2 font-medium">Period (24 hours)</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 font-medium">Submitted</th>
              <th className="px-3 py-2 text-right font-medium">Leads</th>
              <th className="px-3 py-2 text-right font-medium">Spent</th>
              <th className="px-3 py-2 text-right font-medium">CPL</th>
              <th className="px-3 py-2 text-right font-medium">Meta</th>
              <th className="px-3 py-2 text-right font-medium">Google</th>
              <th className="px-3 py-2 text-right font-medium">Website</th>
            </tr>
          </thead>
          <tbody>
            {h.days.map((d) => (
              <tr key={d.report_date} className="border-b border-slate-100 hover:bg-slate-50">
                <td className="px-3 py-2">
                  <Link href={`${base}/${d.report_date}`} className="whitespace-nowrap font-medium text-navy-700 hover:underline">{d.period_label}</Link>
                </td>
                <td className="px-3 py-2"><Badge tone={STATUS_TONE[d.status]}>{d.status_label}</Badge></td>
                {/* v2.112.1: who submitted it and when */}
                <td className="whitespace-nowrap px-3 py-2 text-xs text-slate-600">
                  {d.submitted_at ? <>{d.submitted_by} · {formatDateTime(d.submitted_at)}
                    {d.late_minutes ? <span className="block text-red-700">late by {d.late_minutes >= 60 ? `${Math.floor(d.late_minutes / 60)}h ${d.late_minutes % 60}m` : `${d.late_minutes}m`}</span> : null}
                    {d.updated_at && <span className="block text-slate-400">changed {formatDateTime(d.updated_at)}{d.updated_by ? ` by ${d.updated_by}` : ""}</span>}
                  </> : "—"}
                </td>
                <td className="px-3 py-2 text-right tabular-nums">{d.leads ?? "—"}</td>
                <td className="px-3 py-2 text-right tabular-nums">{d.spend === null ? "—" : rupees(d.spend)}</td>
                <td className={cx("px-3 py-2 text-right tabular-nums", d.zero_lead_spend && "text-red-700")} title={d.zero_lead_spend ? "Money spent on a row with no leads" : undefined}>
                  {d.leads === null ? "—" : cplText(d.spend, d.leads, d.cpl)}
                </td>
                {(["meta", "google", "website"] as const).map((k) => {
                  const p = d.platforms[k];
                  return (
                    <td key={k} className="px-3 py-2 text-right tabular-nums text-slate-600">
                      {p ? <>{p.leads} <span className="text-xs text-slate-400">· {cplText(p.spend, p.leads, p.cpl)}</span></> : "—"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  );
}

function Breakdown({ title, rows }: { title: string; rows: { key: string; label: string; leads: number; spend: unknown; cpl: unknown }[] }) {
  return (
    <Card className="p-4">
      <h2 className="mb-2 text-sm font-semibold text-slate-900">{title}</h2>
      {rows.length === 0 ? (
        <p className="text-sm text-slate-500">No reports in this period.</p>
      ) : (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-slate-500">
              <th className="py-1 font-medium" />
              <th className="py-1 text-right font-medium">Leads</th>
              <th className="py-1 text-right font-medium">Spent</th>
              <th className="py-1 text-right font-medium">CPL</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="border-t border-slate-100">
                <td className="py-1.5 text-slate-900">{r.label}</td>
                <td className="py-1.5 text-right tabular-nums">{r.leads}</td>
                <td className="py-1.5 text-right tabular-nums">{rupees(r.spend as number)}</td>
                <td className="py-1.5 text-right tabular-nums">{cplText(r.spend as number, r.leads, r.cpl as number)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "red" }) {
  return (
    <Card className="p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cx("text-xl font-semibold", tone === "red" ? "text-red-700" : "text-slate-900")}>{value}</div>
      {hint && <div className="text-xs text-amber-700">{hint}</div>}
    </Card>
  );
}
