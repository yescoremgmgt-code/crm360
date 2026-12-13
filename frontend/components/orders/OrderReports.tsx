"use client";

import { Download, FileSpreadsheet, LayoutGrid } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { Alert, Card, cx, Field, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { formatHours, orderReportsService, type OrderReport } from "@/services/orderReports";

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return iso(d);
};
const monthStart = () => {
  const d = new Date();
  return iso(new Date(d.getFullYear(), d.getMonth(), 1));
};
const n = (v: number | null | undefined, suffix = "") => (v === null || v === undefined ? "—" : `${v}${suffix}`);

/** Sales order reports: stage times, 30-minute call compliance, design, vendor turnaround, salespeople, delays. */
export function OrderReports({ base }: { base: "/admin/orders" | "/employee/orders" }) {
  const [start, setStart] = useState(monthStart());
  const [end, setEnd] = useState(iso(new Date()));
  const [data, setData] = useState<OrderReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!start || !end) return;
    let live = true;
    setLoading(true);
    orderReportsService
      .report(start, end)
      .then((r) => {
        if (!live) return;
        setData(r);
        setError(null);
      })
      .catch((e) => live && setError(errorMessage(e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [start, end]);

  const csv = (section: string) => (
    <a href={orderReportsService.exportUrl(start, end, "csv", section)} className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-navy-700 hover:bg-navy-50">
      <Download className="h-3.5 w-3.5" aria-hidden /> CSV
    </a>
  );

  return (
    <>
      <PageHeader
        title="Sales order reports"
        subtitle="Calculated live from order records"
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href={`${base}/pipeline`} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <LayoutGrid className="h-4 w-4" aria-hidden /> Pipeline board
            </Link>
            <a href={orderReportsService.exportUrl(start, end, "xlsx")} className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-navy-800">
              <FileSpreadsheet className="h-4 w-4" aria-hidden /> Export to Excel
            </a>
          </div>
        }
      />

      <Card className="mb-5 flex flex-wrap items-end gap-3 p-3">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm" role="group" aria-label="Date range">
          {([["7 days", daysAgo(6)], ["30 days", daysAgo(29)], ["This month", monthStart()], ["90 days", daysAgo(89)]] as const).map(([label, s]) => (
            <button
              key={label}
              className={cx("rounded-md px-3 py-1.5", start === s && end === iso(new Date()) ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-100")}
              onClick={() => {
                setStart(s);
                setEnd(iso(new Date()));
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="w-40"><Field label="From" name="from" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></div>
        <div className="w-40"><Field label="To" name="to" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></div>
        {loading && <Spinner />}
      </Card>

      {error && <div className="mb-4"><Alert>{error}</Alert></div>}
      {data && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Orders submitted" value={data.summary.submitted} />
            <Stat label="Orders completed" value={data.summary.completed} />
            <Stat label="Avg lead time (submit → delivered)" value={data.summary.avg_lead_days === null ? "—" : `${data.summary.avg_lead_days} days`} />
            <Stat label="On-time delivery" value={n(data.summary.on_time_delivery_percent, "%")} hint={data.summary.delivered_late ? `${data.summary.delivered_late} delivered late` : undefined} />
            <Stat label="Open now" value={data.summary.open_now} />
            <Stat label="Delayed now" value={data.summary.delayed_now} tone={data.summary.delayed_now ? "red" : undefined} />
            <Stat label="Cancelled" value={data.summary.cancelled} />
          </div>

          <Section title="Time in each stage" note="Orders that left the stage in this period" action={csv("stage_times")}>
            <Table
              head={["Stage", "Passed", "Avg time", "Longest", "Target", "Within target", "In stage now", "Delayed now"]}
              rows={data.stage_times.map((s) => [
                s.label, s.passed, formatHours(s.avg_hours), formatHours(s.max_hours), s.target_hours ? formatHours(s.target_hours) : "No target",
                <Pct key="p" v={s.within_target_percent} />, s.in_stage_now, s.delayed_now ? <span key="d" className="font-semibold text-red-700">{s.delayed_now}</span> : 0,
              ])}
            />
          </Section>

          <Section title="30-minute call compliance" note="Orders assigned to a designer in this period" action={csv("calls")}>
            <Table
              head={["Designer", "Assigned", "Called on time", "Called late", "Missed", "Within time now", "On-time %", "Avg time to call"]}
              rows={data.calls.map((c) => [c.designer, c.assigned, c.on_time, c.late, c.missed, c.waiting, <Pct key="p" v={c.on_time_percent} />, c.avg_minutes_to_call === null ? "—" : `${c.avg_minutes_to_call} min`])}
            />
          </Section>

          <Section title="Design versions" note="Versions sent to customers in this period" action={csv("design")}>
            <Table
              head={["Designer", "Orders", "Versions sent", "Approved", "Rejected", "Waiting", "Versions / order", "First-time approval", "Extra versions"]}
              rows={data.design.map((d) => [d.designer, d.orders, d.versions_sent, d.approved, d.rejected, d.pending, n(d.versions_per_order), <Pct key="p" v={d.first_time_approval_percent} />, d.extra_permissions_used])}
            />
          </Section>

          <Section title="Vendor turnaround" note="Jobs sent or started in this period" action={csv("vendors")}>
            <Table
              head={["Vendor", "Process", "Jobs", "Finished", "Open", "Avg days", "Oldest open", "Qty sent", "Qty rejected"]}
              rows={data.vendors.map((v) => [v.vendor, v.process, v.jobs, v.finished, v.open, n(v.avg_days), v.oldest_open_days === null ? "—" : `${v.oldest_open_days} days`, v.qty_sent, v.qty_rejected])}
            />
          </Section>

          <Section title="Salespeople" note="Orders submitted in this period" action={csv("salespeople")}>
            <Table
              head={["Salesperson", "Submitted", "Returned by management", "Completed", "Open", "Cancelled"]}
              rows={data.salespeople.map((s) => [s.salesperson, s.submitted, s.returned_by_management, s.completed, s.open, s.cancelled])}
            />
          </Section>

          <Section title="Delayed now" note="Past the stage target time" action={csv("delayed")}>
            <Table
              head={["Order", "Customer", "Stage", "Status", "In stage", "Target", "Delivery date"]}
              rows={data.delayed.map((o) => [
                <Link key="l" href={`${base}/${o.id}`} className="font-medium text-navy-700 hover:underline">{o.order_code}</Link>,
                o.customer_company || o.customer_name, data.stage_times.find((s) => s.stage === o.stage)?.label ?? o.stage, o.status_label,
                <span key="h" className="font-semibold text-red-700">{formatHours(o.hours_in_stage)}</span>, formatHours(o.target_hours), o.delivery_date ? formatDate(o.delivery_date) : "—",
              ])}
            />
          </Section>
        </div>
      )}
    </>
  );
}

function Section({ title, note, action, children }: { title: string; note: string; action: ReactNode; children: ReactNode }) {
  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          <p className="text-xs text-slate-500">{note}</p>
        </div>
        {action}
      </div>
      {children}
    </Card>
  );
}

function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  if (rows.length === 0) return <p className="py-4 text-center text-sm text-slate-500">Nothing in this period.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
            {head.map((h) => <th key={h} className="whitespace-nowrap px-2 py-2 font-medium">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-slate-100 last:border-0">
              {r.map((c, j) => <td key={j} className={cx("whitespace-nowrap px-2 py-2", j === 0 ? "text-slate-900" : "text-slate-700")}>{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Pct({ v }: { v: number | null }) {
  if (v === null) return <>—</>;
  return <span className={v >= 90 ? "text-emerald-700" : v >= 70 ? "text-amber-700" : "text-red-700"}>{v}%</span>;
}

function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: "red" }) {
  return (
    <Card className="p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cx("text-2xl font-semibold", tone === "red" ? "text-red-700" : "text-slate-900")}>{value}</div>
      {hint && <div className="text-xs text-amber-700">{hint}</div>}
    </Card>
  );
}
