"use client";

import { ArrowLeft, ChevronDown, ChevronRight, ExternalLink } from "lucide-react";
import Link from "next/link";
import { Fragment, useEffect, useState } from "react";

import { Alert, Badge, Card, cx, Field, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import {
  adSetsService, cplText, dayLabel, isoDay, n, QUALITY_ORDER, QUALITY_TONE, rupees,
  type AdSetPerf, type AdSetReport as Report,
} from "@/services/leadReports";

const ago = (k: number) => { const d = new Date(); d.setDate(d.getDate() - k); return isoDay(d); };
function monthRange(offset: number): [string, string] {
  const now = new Date();
  const a = new Date(now.getFullYear(), now.getMonth() + offset, 1);
  const b = offset === 0 ? now : new Date(now.getFullYear(), now.getMonth() + offset + 1, 0);
  return [isoDay(a), isoDay(b)];
}

/** v2.106: which ad set gives cheap AND good leads — spend, leads, cost per lead and lead quality per ad set. */
export function AdSetReport({ base }: { base: "/admin/lead-reports" | "/employee/lead-reports" }) {
  const [start, setStart] = useState(ago(29));
  const [end, setEnd] = useState(ago(0));
  const [r, setR] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    if (!start || !end) return;
    setError(null);
    adSetsService.report(start, end).then(setR).catch((e) => setError(errorMessage(e)));
  }, [start, end]);

  const preset = (a: string, b: string) => { setStart(a); setEnd(b); };
  const btn = "rounded-full border border-slate-300 bg-white px-3 py-1 text-sm text-slate-700 hover:bg-slate-50";

  return (
    <>
      <PageHeader
        title="Ad set report"
        subtitle="Spend, leads and cost per lead of every ad set, with the lead quality rated each day. Cheapest leads first. Click an ad set for its day-by-day figures."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href={`${base}/ad-sets`} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <ArrowLeft className="h-4 w-4" aria-hidden /> Ad sets
            </Link>
          </div>
        }
      />
      <Card className="mb-4 flex flex-wrap items-end gap-3 p-3">
        <div className="flex flex-wrap gap-1.5">
          <button type="button" className={btn} onClick={() => preset(ago(0), ago(0))}>Today</button>
          <button type="button" className={btn} onClick={() => preset(ago(6), ago(0))}>Last 7 days</button>
          <button type="button" className={btn} onClick={() => preset(...monthRange(0))}>This month</button>
          <button type="button" className={btn} onClick={() => preset(...monthRange(-1))}>Previous month</button>
        </div>
        <div className="flex gap-2">
          <Field label="From" name="asr-start" type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} />
          <Field label="To" name="asr-end" type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} />
        </div>
      </Card>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!r ? <Spinner /> : r.ad_sets.length === 0 ? (
        <Card className="p-6 text-center text-sm text-slate-500">No ad set figures in these dates. They appear once the daily lead report is filled per ad set.</Card>
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[860px] text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                <th className="w-8 px-2 py-2" aria-label="Open" />
                <th className="px-3 py-2 font-medium">Ad set</th>
                <th className="px-3 py-2 text-right font-medium">Daily budget</th>
                <th className="px-3 py-2 text-right font-medium">Days</th>
                <th className="px-3 py-2 text-right font-medium">Spent</th>
                <th className="px-3 py-2 text-right font-medium">Leads</th>
                <th className="px-3 py-2 text-right font-medium">Cost per lead</th>
                <th className="px-3 py-2 font-medium">Lead quality</th>
                <th className="px-3 py-2 font-medium">Reels</th>
              </tr>
            </thead>
            <tbody>
              {r.ad_sets.map((a) => (
                <Fragment key={a.id}>
                  <tr className={cx("cursor-pointer border-b border-slate-100 hover:bg-slate-50", open === a.id && "bg-slate-50")} onClick={() => setOpen(open === a.id ? null : a.id)}>
                    <td className="px-2 py-2 text-slate-400">{open === a.id ? <ChevronDown className="h-4 w-4" aria-hidden /> : <ChevronRight className="h-4 w-4" aria-hidden />}</td>
                    <td className="px-3 py-2">
                      <div className="font-medium text-slate-900">{a.name}</div>
                      <div className="text-xs text-slate-500">{a.business_label} · {a.platform_label}{a.status !== "running" && ` · ${a.status_label}`}</div>
                      {a.whatsapp_number && <div className="text-xs text-slate-500">WhatsApp {a.whatsapp_number}{a.whatsapp_holder && ` · ${a.whatsapp_holder}`}</div>}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{rupees(a.daily_budget)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {a.days_run}
                      {a.days_over_budget > 0 && <span className="block text-xs text-amber-700" title="Days the spend was above the daily budget">⚠ {a.days_over_budget} over budget</span>}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{rupees(a.spend)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{a.leads}</td>
                    <td className="px-3 py-2 text-right font-semibold tabular-nums">{cplText(a.spend, a.leads, a.cpl)}</td>
                    <td className="px-3 py-2"><QualityCell a={a} /></td>
                    <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                      <div className="flex flex-wrap gap-1">
                        {a.reel_links.map((l, i) => (
                          <a key={l} href={l} target="_blank" rel="noreferrer" title={l} className="inline-flex items-center gap-0.5 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-navy-700 hover:bg-slate-200">
                            {i + 1} <ExternalLink className="h-3 w-3" aria-hidden />
                          </a>
                        ))}
                      </div>
                    </td>
                  </tr>
                  {open === a.id && (
                    <tr className="border-b border-slate-200 bg-slate-50/60">
                      <td colSpan={9} className="px-4 py-3"><DayDetail a={a} /></td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
            <tfoot>
              <tr className="bg-slate-50 font-semibold text-slate-900">
                <td />
                <td className="px-3 py-2" colSpan={3}>Total ({r.ad_sets.length} ad sets)</td>
                <td className="px-3 py-2 text-right tabular-nums">{rupees(r.totals.spend)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{r.totals.leads}</td>
                <td className="px-3 py-2 text-right tabular-nums">{cplText(r.totals.spend, r.totals.leads, r.totals.cpl)}</td>
                <td colSpan={2} />
              </tr>
            </tfoot>
          </table>
        </Card>
      )}
    </>
  );
}

function QualityCell({ a }: { a: AdSetPerf }) {
  if (!a.rated_days) return <span className="text-xs text-slate-400">Not rated</span>;
  const best = QUALITY_ORDER.filter((k) => a.quality_counts[k]);
  return (
    <div>
      {a.quality_label && <Badge tone={QUALITY_TONE[QUALITY_ORDER.find((k) => labelOf(k) === a.quality_label) ?? "average"]}>{a.quality_label}</Badge>}
      <div className="mt-0.5 text-xs text-slate-500">
        {best.map((k) => `${labelOf(k)} ${a.quality_counts[k]}`).join(" · ")} · {a.analysed} analysed
      </div>
    </div>
  );
}

const LABEL: Record<string, string> = { excellent: "Excellent", good: "Good", average: "Average", below_average: "Below average", bad: "Bad" };
const labelOf = (k: string) => LABEL[k] ?? k;

/** Day-by-day figures of one ad set, with a small cost-per-lead line. */
function DayDetail({ a }: { a: AdSetPerf }) {
  const pts = a.days.filter((d) => n(d.cpl) !== null).map((d) => ({ day: d.report_date, v: n(d.cpl) as number }));
  const W = 560, H = 120, P = 24;
  const max = Math.max(1, ...pts.map((p) => p.v));
  const x = (i: number) => (pts.length <= 1 ? W / 2 : P + (i * (W - 2 * P)) / (pts.length - 1));
  const y = (v: number) => H - P - (v / max) * (H - 2 * P);
  return (
    <div className="space-y-3">
      {a.targeting && <p className="whitespace-pre-wrap text-xs text-slate-600"><b className="text-slate-700">Targeting:</b> {a.targeting}</p>}
      {pts.length > 1 && (
        <figure>
          <figcaption className="mb-1 text-xs font-medium text-slate-600">Cost per lead, day by day</figcaption>
          <svg viewBox={`0 0 ${W} ${H}`} className="h-32 w-full max-w-xl" role="img" aria-label={`Cost per lead of ${a.name} day by day`}>
            <line x1={P} x2={W - P} y1={H - P} y2={H - P} stroke="#cbd5e1" strokeWidth={1} />
            <polyline fill="none" stroke="#1e3a8a" strokeWidth={2} strokeLinejoin="round" points={pts.map((p, i) => `${x(i)},${y(p.v)}`).join(" ")} />
            {pts.map((p, i) => (
              <g key={p.day}>
                <circle cx={x(i)} cy={y(p.v)} r={4} fill="#1e3a8a" stroke="#fff" strokeWidth={2}><title>{`${dayLabel(p.day)}: ${rupees(p.v)}`}</title></circle>
              </g>
            ))}
            <text x={P} y={H - 6} fontSize={10} fill="#64748b">{dayLabel(pts[0].day)}</text>
            <text x={W - P} y={H - 6} fontSize={10} fill="#64748b" textAnchor="end">{dayLabel(pts[pts.length - 1].day)}</text>
            <text x={P} y={12} fontSize={10} fill="#64748b">{rupees(max)}</text>
          </svg>
        </figure>
      )}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-xs">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="py-1 pr-3 font-medium">Day</th>
              <th className="py-1 pr-3 text-right font-medium">Budget</th>
              <th className="py-1 pr-3 text-right font-medium">Spent</th>
              <th className="py-1 pr-3 text-right font-medium">Leads</th>
              <th className="py-1 pr-3 text-right font-medium">Cost per lead</th>
              <th className="py-1 pr-3 font-medium">Quality</th>
              <th className="py-1 font-medium">Observation</th>
            </tr>
          </thead>
          <tbody>
            {a.days.map((d) => {
              const over = n(d.budget) !== null && (n(d.spend) ?? 0) > (n(d.budget) as number);
              return (
                <tr key={d.report_date} className="border-t border-slate-200">
                  <td className="py-1 pr-3 text-slate-700">{dayLabel(d.report_date)}</td>
                  <td className="py-1 pr-3 text-right tabular-nums">{rupees(d.budget)}</td>
                  <td className={cx("py-1 pr-3 text-right tabular-nums", over && "font-semibold text-amber-700")}>{rupees(d.spend)}{over && " ⚠"}</td>
                  <td className="py-1 pr-3 text-right tabular-nums">{d.leads ?? "—"}</td>
                  <td className="py-1 pr-3 text-right tabular-nums">{d.leads === null ? "—" : cplText(d.spend, d.leads, d.cpl)}</td>
                  <td className="py-1 pr-3">{d.quality ? <Badge tone={QUALITY_TONE[d.quality]}>{d.quality_label}</Badge> : <span className="text-slate-400">—</span>}{d.analysed !== null && <span className="ml-1 text-slate-500">({d.analysed})</span>}</td>
                  <td className="py-1 text-slate-600">{d.observation ?? ""}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
