"use client";

import { ChevronLeft, ChevronRight, Download } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Alert, Card, PageHeader, Spinner, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

/** v2.50: designers' attendance record — when each one marked present, day by day (Boss and management). */
interface Mark { present: boolean; first: string | null; last: string | null; by: string | null }
interface Register {
  start: string; end: string; days: string[];
  designers: { id: number; name: string; active: boolean; days: Record<string, Mark>; present: number; absent: number }[];
}

const iso = (d: Date) => d.toLocaleDateString("en-CA");
const t12 = (hm: string | null) => {
  if (!hm) return "";
  const [h, m] = hm.split(":").map(Number);
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
};

export function AttendanceRecord() {
  const now = new Date();
  const [view, setView] = useState<"day" | "month">("day");
  const [day, setDay] = useState(iso(now));
  const [month, setMonth] = useState(iso(now).slice(0, 7));
  const [data, setData] = useState<Register | null>(null);
  const [error, setError] = useState<string | null>(null);

  const range = useMemo(() => {
    if (view === "day") return { start: day, end: day };
    const [y, m] = month.split("-").map(Number);
    return { start: iso(new Date(y, m - 1, 1)), end: iso(new Date(y, m, 0)) };
  }, [view, day, month]);

  useEffect(() => {
    setData(null); setError(null);
    api<Register>(`/designers/attendance/register?start=${range.start}&end=${range.end}`).then(setData).catch((e) => setError(errorMessage(e)));
  }, [range]);

  const shiftDay = (n: number) => { const d = new Date(`${day}T00:00:00`); d.setDate(d.getDate() + n); setDay(iso(d)); };
  const shiftMonth = (n: number) => { const [y, m] = month.split("-").map(Number); const d = new Date(y, m - 1 + n, 1); setMonth(iso(d).slice(0, 7)); };
  const label = view === "day"
    ? new Date(`${day}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" })
    : new Date(`${month}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

  return (
    <>
      <PageHeader title="Attendance record" subtitle="When each designer marked present, day by day"
        actions={<a href={`/api/designers/attendance/register.xlsx?start=${range.start}&end=${range.end}`}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm hover:bg-slate-50"><Download className="h-4 w-4" />Excel</a>} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
          {([["day", "Day"], ["month", "Month"]] as const).map(([v, l]) => (
            <button key={v} onClick={() => setView(v)} className={cx("rounded-md px-4 py-1.5", view === v ? "bg-navy-900 text-white" : "text-slate-600")}>{l}</button>
          ))}
        </div>
        <div className="inline-flex items-center rounded-lg border border-slate-300 bg-white">
          <button onClick={() => (view === "day" ? shiftDay(-1) : shiftMonth(-1))} className="p-2 text-slate-500 hover:bg-slate-50" aria-label="Previous"><ChevronLeft className="h-4 w-4" /></button>
          {view === "day"
            ? <input type="date" value={day} max={iso(now)} onChange={(e) => e.target.value && setDay(e.target.value)} className="border-0 px-1 py-1.5 text-sm" />
            : <input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} className="border-0 px-1 py-1.5 text-sm" />}
          <button onClick={() => (view === "day" ? shiftDay(1) : shiftMonth(1))} className="p-2 text-slate-500 hover:bg-slate-50" aria-label="Next"><ChevronRight className="h-4 w-4" /></button>
        </div>
        <span className="text-sm font-medium text-slate-700">{label}</span>
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!data ? <Spinner /> : data.designers.length === 0 ? (
        <Card className="p-8 text-center text-sm text-slate-500">No designers yet.</Card>
      ) : view === "day" ? (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr><th className="px-4 py-2">Designer</th><th className="px-4 py-2">Attendance</th><th className="px-4 py-2">Marked present at</th><th className="px-4 py-2">Last change</th><th className="px-4 py-2">Marked by</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.designers.map((p) => {
                const x = p.days[day];
                return (
                  <tr key={p.id}>
                    <td className="px-4 py-2.5 font-medium capitalize text-slate-900">{p.name}{!p.active && <span className="ml-1 text-xs text-slate-400">(inactive)</span>}</td>
                    <td className="px-4 py-2.5">{!x ? <span className="text-slate-400">Not marked</span> : x.present
                      ? <span className="rounded bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-800">Present</span>
                      : <span className="rounded bg-slate-200 px-2 py-0.5 text-xs font-semibold text-slate-700">Absent</span>}</td>
                    <td className="px-4 py-2.5 tabular-nums">{x?.present ? t12(x.first) : "—"}</td>
                    <td className="px-4 py-2.5 tabular-nums text-slate-600">{x && x.last !== x.first ? t12(x.last) : "—"}</td>
                    <td className="px-4 py-2.5 text-slate-600">{x ? (x.by ?? "Self") : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="text-xs">
            <thead className="bg-slate-50 text-slate-500">
              <tr>
                <th className="sticky left-0 z-10 bg-slate-50 px-3 py-2 text-left">Designer</th>
                <th className="px-2 text-right">Present</th><th className="px-2 text-right">Absent</th>
                {data.days.map((d) => {
                  const dt = new Date(`${d}T00:00:00`);
                  return <th key={d} className={cx("px-1.5 text-center font-medium", dt.getDay() === 0 && "text-red-400")}>
                    {dt.getDate()}<div className="text-[9px] font-normal">{dt.toLocaleDateString("en-IN", { weekday: "narrow" })}</div></th>;
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.designers.map((p) => (
                <tr key={p.id}>
                  <td className="sticky left-0 z-10 whitespace-nowrap bg-white px-3 py-2 text-sm font-medium capitalize text-slate-900">{p.name}</td>
                  <td className="px-2 text-right font-semibold tabular-nums text-emerald-700">{p.present}</td>
                  <td className="px-2 text-right tabular-nums text-slate-600">{p.absent}</td>
                  {data.days.map((d) => {
                    const x = p.days[d];
                    return (
                      <td key={d} title={x ? `${x.present ? "Present" : "Absent"}${x.first ? ` · ${t12(x.first)}` : ""}${x.by ? ` · by ${x.by}` : ""}` : "Not marked"}
                        className={cx("min-w-[44px] px-1 py-1.5 text-center tabular-nums", x?.present ? "bg-emerald-50 text-emerald-800" : x ? "bg-slate-100 text-slate-500" : "text-slate-300")}>
                        {x ? (x.present ? (x.first ? t12(x.first).replace(" AM", "a").replace(" PM", "p") : "P") : "A") : "·"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="px-3 py-2 text-[11px] text-slate-500">Each box shows the time they marked present (a = AM, p = PM). A = absent, · = not marked. Hover a box for details.</p>
        </Card>
      )}
    </>
  );
}
