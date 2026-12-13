"use client";

import { FileSpreadsheet, Printer } from "lucide-react";
import { useState } from "react";

import {
  EstimatesSection, PaymentsSection, SalesSection, type EstimatesReport, type PaymentsReport, type SalesReport,
} from "@/components/reports/BusinessReports";
import { TaskReport } from "@/components/reports/TaskReport";
import { Alert, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";

type Kind = "sales" | "payments" | "estimates" | "tasks";
type Preset = "today" | "yesterday" | "7d" | "30d" | "month" | "last_month" | "custom";

const KINDS: { key: Kind; label: string; hint: string }[] = [
  { key: "sales", label: "Sales", hint: "orders, value, salespeople, products" },
  { key: "payments", label: "Payments", hint: "collected, verified, bank check, balances" },
  { key: "estimates", label: "Estimates", hint: "made, accepted, rejected, win rate" },
  { key: "tasks", label: "Tasks", hint: "employees, departments, overdue" },
];
const PRESETS: [Preset, string][] = [
  ["today", "Today"], ["yesterday", "Yesterday"], ["7d", "Last 7 days"], ["30d", "Last 30 days"],
  ["month", "This month"], ["last_month", "Last month"], ["custom", "Custom"],
];

const iso = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

function range(p: Preset): { start: string; end: string } {
  const now = new Date();
  const day = (offset: number) => { const d = new Date(now); d.setDate(d.getDate() + offset); return iso(d); };
  const today = iso(now);
  const [y, m] = today.split("-").map(Number);
  switch (p) {
    case "today": return { start: today, end: today };
    case "yesterday": return { start: day(-1), end: day(-1) };
    case "7d": return { start: day(-6), end: today };
    case "30d": return { start: day(-29), end: today };
    case "month": return { start: `${today.slice(0, 7)}-01`, end: today };
    case "last_month": {
      const first = new Date(Date.UTC(m === 1 ? y - 1 : y, m === 1 ? 11 : m - 2, 1));
      const last = new Date(Date.UTC(y, m - 1, 0));
      return { start: first.toISOString().slice(0, 10), end: last.toISOString().slice(0, 10) };
    }
    default: return { start: day(-6), end: today };
  }
}

interface Combined {
  start: string;
  end: string;
  sales?: SalesReport;
  payments?: PaymentsReport;
  estimates?: EstimatesReport;
  tasks?: unknown;
}

/** Boss only: Sales, Payments, Estimates and Tasks reports for one period, fetched together. */
export default function ReportsPage() {
  const [kinds, setKinds] = useState<Kind[]>(["sales", "payments", "estimates", "tasks"]);
  const [preset, setPreset] = useState<Preset>("7d");
  const [dates, setDates] = useState(range("7d"));
  const [data, setData] = useState<Combined | null>(null);
  const [shown, setShown] = useState<Kind[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const qs = `start=${dates.start}&end=${dates.end}&types=${kinds.join(",")}`;

  async function get() {
    if (!kinds.length || !dates.start || !dates.end) return;
    setLoading(true);
    setError(null);
    try {
      setData(await api<Combined>(`/reports/combined?${qs}`));
      setShown(kinds);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <PageHeader title="Reports" subtitle="Choose the reports and the period, then get them all at once." />

      <Card className="mb-6 p-4 print:hidden">
        <div className="mb-3">
          <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Reports</div>
          <div className="flex flex-wrap gap-2">
            {KINDS.map((k) => {
              const on = kinds.includes(k.key);
              return (
                <label key={k.key} className={cx("flex cursor-pointer items-start gap-2 rounded-lg border px-3 py-2 text-sm", on ? "border-navy-700 bg-navy-50" : "border-slate-200 bg-white")}>
                  <input type="checkbox" className="mt-0.5" checked={on}
                    onChange={(e) => setKinds((ks) => (e.target.checked ? [...ks, k.key] : ks.filter((x) => x !== k.key)))} />
                  <span><b>{k.label}</b><span className="block text-xs text-slate-500">{k.hint}</span></span>
                </label>
              );
            })}
          </div>
        </div>
        <div className="mb-3">
          <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Period</div>
          <div className="flex flex-wrap items-end gap-2">
            <div className="inline-flex flex-wrap rounded-lg border border-slate-200 bg-white p-0.5 text-sm" role="group" aria-label="Period">
              {PRESETS.map(([p, label]) => (
                <button key={p} type="button"
                  onClick={() => { setPreset(p); if (p !== "custom") setDates(range(p)); }}
                  className={cx("rounded-md px-3 py-1.5", preset === p ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>
                  {label}
                </button>
              ))}
            </div>
            {preset === "custom" && (
              <>
                <label className="text-xs text-slate-600">From
                  <input type="date" className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" value={dates.start} max={dates.end}
                    onChange={(e) => setDates((d) => ({ ...d, start: e.target.value }))} />
                </label>
                <label className="text-xs text-slate-600">To
                  <input type="date" className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" value={dates.end} min={dates.start}
                    onChange={(e) => setDates((d) => ({ ...d, end: e.target.value }))} />
                </label>
              </>
            )}
          </div>
          <p className="mt-1 text-xs text-slate-500">{formatDate(dates.start)}{dates.end !== dates.start ? ` – ${formatDate(dates.end)}` : ""}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => void get()} loading={loading} disabled={!kinds.length}>Get reports</Button>
          <a href={kinds.length ? `/api/reports/combined/export?${qs}` : undefined}
            className={cx("inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50", !kinds.length && "pointer-events-none opacity-50")}>
            <FileSpreadsheet className="h-4 w-4" aria-hidden /> Download Excel
          </a>
          {data && (
            <Button variant="secondary" onClick={() => window.print()}><Printer className="mr-1 h-4 w-4" aria-hidden /> Print / PDF</Button>
          )}
        </div>
      </Card>

      {error && <div className="mb-4"><Alert>{error}</Alert></div>}
      {loading && !data && <Spinner />}

      {data && (
        <>
          <p className="mb-4 text-sm text-slate-600">
            Period: <b>{formatDate(data.start)}{data.end !== data.start ? ` – ${formatDate(data.end)}` : ""}</b>
          </p>
          {shown.includes("sales") && data.sales && <SalesSection r={data.sales} />}
          {shown.includes("payments") && data.payments && <PaymentsSection r={data.payments} />}
          {shown.includes("estimates") && data.estimates && <EstimatesSection r={data.estimates} />}
          {shown.includes("tasks") && (
            <section className="mb-10">
              <TaskReport start={data.start} end={data.end} />
            </section>
          )}
        </>
      )}
    </>
  );
}
