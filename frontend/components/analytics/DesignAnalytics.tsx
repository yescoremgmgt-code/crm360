"use client";

import { ChevronDown, ChevronRight, Download, FileSpreadsheet } from "lucide-react";
import Link from "next/link";
import { Fragment, useEffect, useMemo, useState } from "react";

import { Alert, Card, PageHeader, Spinner, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { designAnalyticsService, type DAFilters, type DesignAnalyticsData, type Tally } from "@/services/designAnalytics";

type Role = "admin" | "employee";
type Period = "month" | "year" | "custom" | "all";

const iso = (d: Date) => d.toLocaleDateString("en-CA");
const pct = (v: number | null) => (v === null ? "—" : `${v}%`);

function rangeFor(p: Period, month: string, year: string): { start?: string; end?: string } {
  if (p === "month") {
    const [y, m] = month.split("-").map(Number);
    return { start: iso(new Date(y, m - 1, 1)), end: iso(new Date(y, m, 0)) };
  }
  if (p === "year") return { start: `${year}-01-01`, end: `${year}-12-31` };
  return {};
}

/** v2.46: Design Analytics — graphic and video jobs, every number counted live from each job. */
export function DesignAnalytics({ role }: { role: Role }) {
  const now = new Date();
  const [period, setPeriod] = useState<Period>("month");
  const [month, setMonth] = useState(iso(now).slice(0, 7));
  const [year, setYear] = useState(String(now.getFullYear()));
  const [custom, setCustom] = useState({ start: iso(new Date(now.getFullYear(), now.getMonth(), 1)), end: iso(now) });
  const [kind, setKind] = useState("");
  const [clientId, setClientId] = useState<number | null>(null);
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [personId, setPersonId] = useState<number | null>(null);
  const [data, setData] = useState<DesignAnalyticsData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<number>>(new Set());

  const filters: DAFilters = useMemo(() => ({
    ...(period === "custom" ? custom : rangeFor(period, month, year)),
    kind: kind || undefined, client_id: clientId, category: category || undefined, status: status || undefined, person_id: personId,
  }), [period, month, year, custom, kind, clientId, category, status, personId]);

  useEffect(() => {
    setError(null);
    designAnalyticsService.get(filters).then(setData).catch((e) => setError(errorMessage(e)));
  }, [filters]);

  const base = role === "admin" ? "/admin" : "/employee";
  const sel = "rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm";
  const c = data?.cards;

  return (
    <>
      <PageHeader title="Design Analytics" subtitle="Graphic and video jobs — approvals, rejections and posting, counted live. Graphics are counted one by one: each image = 1, each PDF = its number of pages. A video = 1."
        actions={data ? (
          <div className="flex gap-2">
            <a href={designAnalyticsService.excelUrl(filters)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm hover:bg-slate-50"><FileSpreadsheet className="h-4 w-4" />Excel</a>
            <a href={designAnalyticsService.pdfUrl(filters)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm hover:bg-slate-50"><Download className="h-4 w-4" />PDF</a>
          </div>
        ) : undefined} />

      {/* filters: one row */}
      <Card className="mb-4 flex flex-wrap items-center gap-2 p-3">
        <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-sm">
          {([["month", "Monthly"], ["year", "Yearly"], ["custom", "Dates"], ["all", "All time"]] as const).map(([v, l]) => (
            <button key={v} onClick={() => setPeriod(v)} className={cx("rounded-md px-2.5 py-1", period === v ? "bg-white font-medium shadow-xs" : "text-slate-600")}>{l}</button>
          ))}
        </div>
        {period === "month" && <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} className={sel} />}
        {period === "year" && (
          <select value={year} onChange={(e) => setYear(e.target.value)} className={sel}>
            {Array.from({ length: 5 }, (_, i) => String(now.getFullYear() - i)).map((y) => <option key={y}>{y}</option>)}
          </select>
        )}
        {period === "custom" && (
          <>
            <input type="date" value={custom.start} onChange={(e) => setCustom({ ...custom, start: e.target.value })} className={sel} />
            <span className="text-sm text-slate-500">to</span>
            <input type="date" value={custom.end} onChange={(e) => setCustom({ ...custom, end: e.target.value })} className={sel} />
          </>
        )}
        <select value={kind} onChange={(e) => setKind(e.target.value)} className={sel}>
          <option value="">Graphics + videos</option><option value="graphic">Graphics only</option><option value="video">Videos only</option>
        </select>
        <select value={clientId ?? ""} onChange={(e) => setClientId(e.target.value ? Number(e.target.value) : null)} className={sel}>
          <option value="">All clients</option>
          {data?.options.clients.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
        <select value={category} onChange={(e) => setCategory(e.target.value)} className={sel}>
          <option value="">All categories</option>
          {data && Object.entries(data.options.categories).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className={sel}>
          <option value="">All statuses</option>
          {data && Object.entries(data.options.statuses).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        {data && data.options.people.length > 1 && (
          <select value={personId ?? ""} onChange={(e) => setPersonId(e.target.value ? Number(e.target.value) : null)} className={sel}>
            <option value="">All designers / editors</option>
            {data.options.people.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        )}
      </Card>

      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!data || !c ? <Spinner /> : (
        <div className="space-y-4">
          {/* stat tiles */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
            {([["Total graphics / videos", c.total, c.designs != null && c.designs !== c.total ? `${c.designs} jobs` : ""], ["Approved", c.approved, "by client"], ["Pending", c.pending, `${c.with_client} with client`],
              ["Rejected", c.rejected, `${c.internal_rejections} assignee · ${c.client_rejections} client`],
              ["Posted", c.posted, ""], ["Left to post", c.left_to_post, "approved"], ["Approval", pct(c.approval_pct), "approved ÷ total"],
              ["First time", pct(c.first_time_pct), "approved without changes"]] as const).map(([l, v, sub]) => (
              <Card key={l} className="p-3">
                <div className="text-xs font-medium text-slate-500">{l}</div>
                <div className="text-2xl font-bold tabular-nums text-slate-900">{v}</div>
                {sub && <div className="text-[11px] text-slate-400">{sub}</div>}
              </Card>
            ))}
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2">
              <h2 className="mb-1 text-sm font-semibold text-slate-900">Month by month</h2>
              <Legend />
              <MonthBars months={data.months} />
            </Card>
            <Card className="p-4">
              <h2 className="mb-1 text-sm font-semibold text-slate-900">Status split</h2>
              <StatusBar t={c} />
              <h2 className="mb-2 mt-5 text-sm font-semibold text-slate-900">Approval % by month</h2>
              <ul className="space-y-1.5">
                {data.months.length === 0 && <li className="text-sm text-slate-500">No jobs in this period.</li>}
                {data.months.map((m) => (
                  <li key={m.month} className="flex items-center gap-2 text-xs">
                    <span className="w-16 text-slate-600">{m.label}</span>
                    <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
                      <div className="h-full rounded-full bg-emerald-600" style={{ width: `${m.approval_pct ?? 0}%` }} />
                    </div>
                    <span className="w-10 text-right tabular-nums text-slate-700">{pct(m.approval_pct)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          {/* client-wise */}
          <Card className="overflow-x-auto p-0">
            <h2 className="border-b border-slate-100 px-4 py-2.5 text-sm font-semibold text-slate-900">Client-wise <span className="font-normal text-slate-500">— click a client for its categories</span></h2>
            <TallyTable first="Client" rows={data.clients.map((r) => ({ key: r.client_id ?? 0, name: r.client, t: r, sub: r.categories.map((x) => ({ name: x.label, t: x })) }))}
              open={open} toggle={(k) => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; })} />
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="overflow-x-auto p-0">
              <h2 className="border-b border-slate-100 px-4 py-2.5 text-sm font-semibold text-slate-900">Category-wise</h2>
              <TallyTable first="Category" rows={data.categories.map((r, i) => ({ key: i, name: r.label, t: r }))} />
            </Card>
            <Card className="overflow-x-auto p-0">
              <h2 className="border-b border-slate-100 px-4 py-2.5 text-sm font-semibold text-slate-900">Designers / editors</h2>
              <TallyTable first="Person" firstTime rows={data.people.map((r) => ({ key: r.person_id, name: r.person, t: r }))} />
            </Card>
          </div>

          {/* every job */}
          <Card className="overflow-x-auto p-0">
            <h2 className="border-b border-slate-100 px-4 py-2.5 text-sm font-semibold text-slate-900">
              Every job ({data.jobs_total}){data.jobs_total > data.jobs.length && <span className="font-normal text-slate-500"> — first {data.jobs.length} shown; Excel has all</span>}
            </h2>
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr><th className="px-3 py-2">Date</th><th className="px-3">Job</th><th className="px-3">Client</th><th className="px-3">Category</th>
                  <th className="px-3">Status</th><th className="px-3">By</th><th className="px-3 text-right">Sent back</th><th className="px-3">Posted</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.jobs.map((j) => (
                  <tr key={j.id} className="hover:bg-slate-50">
                    <td className="whitespace-nowrap px-3 py-1.5 text-xs text-slate-500">{formatDate(j.job_date)}</td>
                    <td className="px-3"><Link href={`${base}/${j.kind === "graphic" ? "graphic-jobs" : "video-jobs"}/${j.id}`} className="text-navy-700 hover:underline">
                      <span className="mr-1 font-mono text-[11px] text-slate-400">{j.code}</span>{j.title}</Link>
                      {(j.posts ?? 1) > 1 && <span className="ml-1 rounded bg-slate-100 px-1.5 text-[11px] text-slate-600">{j.posts} graphics</span>}</td>
                    <td className="px-3">{j.client}</td>
                    <td className="px-3 text-xs">{j.category}</td>
                    <td className="px-3 text-xs">{j.status_label}</td>
                    <td className="px-3 text-xs">{j.person}</td>
                    <td className={cx("px-3 text-right tabular-nums text-xs", (j.internal_rejections + j.client_rejections) > 0 && "text-red-600")}>
                      {j.internal_rejections} / {j.client_rejections}</td>
                    <td className="whitespace-nowrap px-3 text-xs text-emerald-700">{j.posted_on ? `${formatDate(j.posted_on)}${j.posted_platform ? ` · ${j.posted_platform}` : ""}` : ""}</td>
                  </tr>
                ))}
                {data.jobs.length === 0 && <tr><td colSpan={8} className="p-6 text-center text-slate-500">No jobs match these filters.</td></tr>}
              </tbody>
            </table>
          </Card>
          <p className="text-xs text-slate-500">
            Sent back = times the assignee / the client asked for changes. Rejected = jobs sent back at least once.
            {!data.is_boss && " You see the jobs you made, gave or created."}
          </p>
        </div>
      )}
    </>
  );
}

// status colours (fixed): approved green, pending amber, rejected red — always with a text label beside them
const C = { total: "#94a3b8", approved: "#047857", pending: "#d97706", rejected: "#b91c1c" };

function Legend() {
  return (
    <div className="mb-2 flex flex-wrap gap-3 text-xs text-slate-600">
      {([["Total", C.total], ["Approved", C.approved], ["Pending", C.pending], ["Rejected (sent back at least once)", C.rejected]] as const).map(([l, col]) => (
        <span key={l} className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: col }} />{l}</span>
      ))}
    </div>
  );
}

function MonthBars({ months }: { months: DesignAnalyticsData["months"] }) {
  if (months.length === 0) return <p className="py-8 text-center text-sm text-slate-500">No jobs in this period.</p>;
  const max = Math.max(1, ...months.map((m) => m.total));
  return (
    <div className="flex h-48 items-end gap-3 overflow-x-auto border-b border-slate-200 pt-2">
      {months.map((m) => (
        <div key={m.month} className="flex min-w-[64px] flex-1 flex-col items-center gap-1">
          <div className="flex h-40 w-full items-end justify-center gap-[2px]">
            {(["total", "approved", "pending", "rejected"] as const).map((k) => (
              <div key={k} title={`${m.label} · ${k}: ${m[k]}`} className="w-3 rounded-t-[4px] transition-opacity hover:opacity-80"
                style={{ height: `${(m[k] / max) * 100}%`, minHeight: m[k] ? 2 : 0, background: C[k] }} />
            ))}
          </div>
          <span className="whitespace-nowrap text-[11px] text-slate-500">{m.label}</span>
        </div>
      ))}
    </div>
  );
}

function StatusBar({ t }: { t: Tally }) {
  const parts = [["Approved", t.approved, C.approved], ["Pending", t.pending, C.pending]] as const;
  const total = Math.max(1, t.approved + t.pending);
  return (
    <div>
      <div className="flex h-4 w-full gap-[2px] overflow-hidden rounded-full bg-slate-100">
        {parts.map(([l, n, col]) => n > 0 && <div key={l} title={`${l}: ${n}`} style={{ width: `${(n / total) * 100}%`, background: col }} />)}
      </div>
      <ul className="mt-2 space-y-1 text-sm">
        {parts.map(([l, n, col]) => (
          <li key={l} className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: col }} />
            <span className="flex-1 text-slate-700">{l}</span><span className="tabular-nums font-medium">{n}</span></li>
        ))}
        <li className="flex items-center gap-2 text-slate-600"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: C.rejected }} />
          <span className="flex-1">Rejected at least once</span><span className="tabular-nums font-medium">{t.rejected}</span></li>
        <li className="flex items-center gap-2 text-slate-600"><span className="h-2.5 w-2.5" />
          <span className="flex-1">Posted / left to post</span><span className="tabular-nums font-medium">{t.posted} / {t.left_to_post}</span></li>
      </ul>
    </div>
  );
}

function TallyTable({ first, rows, open, toggle, firstTime }: {
  first: string; rows: { key: number; name: string; t: Tally; sub?: { name: string; t: Tally }[] }[];
  open?: Set<number>; toggle?: (k: number) => void; firstTime?: boolean;
}) {
  const cells = (t: Tally) => (
    <>
      <td className="px-3 text-right tabular-nums">{t.total}</td>
      <td className="px-3 text-right tabular-nums text-emerald-700">{t.approved}</td>
      <td className="px-3 text-right tabular-nums text-amber-700">{t.pending}</td>
      <td className="px-3 text-right tabular-nums text-red-600">{t.rejected}</td>
      <td className="px-3 text-right tabular-nums">{t.posted}</td>
      <td className="px-3 text-right tabular-nums">{t.left_to_post}</td>
      <td className="px-3 text-right tabular-nums font-medium">{pct(t.approval_pct)}</td>
      {firstTime && <td className="px-3 text-right tabular-nums">{pct(t.first_time_pct)}</td>}
    </>
  );
  return (
    <table className="w-full text-sm">
      <thead className="bg-slate-50 text-xs text-slate-500">
        <tr><th className="px-3 py-2 text-left">{first}</th><th className="px-3 text-right">Total</th><th className="px-3 text-right">Approved</th>
          <th className="px-3 text-right">Pending</th><th className="px-3 text-right">Rejected</th><th className="px-3 text-right">Posted</th>
          <th className="px-3 text-right">Left</th><th className="px-3 text-right">Approval</th>{firstTime && <th className="px-3 text-right">First time</th>}</tr>
      </thead>
      <tbody className="divide-y divide-slate-100">
        {rows.length === 0 && <tr><td colSpan={9} className="p-4 text-center text-slate-500">No jobs.</td></tr>}
        {rows.map((r) => {
          const isOpen = !!open?.has(r.key);
          return (
            <Fragment key={r.key}>
              <tr className={cx(r.sub && "cursor-pointer hover:bg-slate-50")} onClick={() => r.sub && toggle?.(r.key)}>
                <td className="px-3 py-1.5 font-medium text-slate-800">
                  {r.sub && (isOpen ? <ChevronDown className="mr-1 inline h-3.5 w-3.5 text-slate-400" /> : <ChevronRight className="mr-1 inline h-3.5 w-3.5 text-slate-400" />)}
                  {r.name}
                </td>
                {cells(r.t)}
              </tr>
              {isOpen && r.sub?.map((x) => (
                <tr key={x.name} className="bg-slate-50/60 text-xs">
                  <td className="py-1 pl-8 pr-3 text-slate-600">{x.name}</td>{cells(x.t)}
                </tr>
              ))}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}
