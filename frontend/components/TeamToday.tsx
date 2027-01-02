"use client";

/** v2.75: Team today — each person's work for today (due today + overdue), in review, done today. */
import { ChevronDown, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Alert, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { tasksService, type TeamDay } from "@/services/tasks";
import { useVisibleInterval } from "@/lib/visible";

const PRIO: Record<string, string> = { critical: "text-red-700", high: "text-orange-700", medium: "text-slate-700", low: "text-slate-500" };

export function TeamToday({ base }: { base: "/admin" | "/employee" }) {
  const [rows, setRows] = useState<TeamDay[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<number[]>([]);
  const [hideIdle, setHideIdle] = useState(true);

  const load = useCallback(() => {
    tasksService.teamToday().then(setRows).catch((e) => setErr(errorMessage(e)));
  }, []);
  useEffect(() => {
    load();
  }, [load]);
  useVisibleInterval(load, 120_000); // v2.119: paused while the app is in the background

  const shown = (rows ?? []).filter((r) => !hideIdle || r.today + r.overdue + r.in_review + r.done_today > 0);
  const sum = (k: "today" | "overdue" | "in_review" | "done_today") => (rows ?? []).reduce((a, r) => a + r[k], 0);

  return (
    <>
      <PageHeader title="Team today" subtitle="Who has what to do today. Red = overdue (not sent for review in time)." />
      {err && <Alert>{err}</Alert>}
      {!rows ? <Spinner /> : (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            <span className="rounded-full bg-slate-100 px-3 py-1">To do today <b>{sum("today")}</b></span>
            <span className="rounded-full bg-red-100 px-3 py-1 text-red-800">Overdue <b>{sum("overdue")}</b></span>
            <span className="rounded-full bg-amber-100 px-3 py-1 text-amber-900">In review <b>{sum("in_review")}</b></span>
            <span className="rounded-full bg-emerald-100 px-3 py-1 text-emerald-900">Done today <b>{sum("done_today")}</b></span>
            <label className="ml-auto flex items-center gap-1.5 text-slate-600">
              <input type="checkbox" checked={hideIdle} onChange={(e) => setHideIdle(e.target.checked)} /> Hide people with nothing today
            </label>
          </div>
          <Card>
            <ul className="divide-y divide-slate-100">
              {shown.map((p) => {
                const isOpen = open.includes(p.id);
                return (
                  <li key={p.id}>
                    <button type="button" onClick={() => setOpen((o) => (isOpen ? o.filter((x) => x !== p.id) : [...o, p.id]))}
                      className={cx("flex w-full flex-wrap items-center gap-3 px-4 py-3 text-left hover:bg-slate-50", p.overdue > 0 && "bg-red-50/50")}>
                      {isOpen ? <ChevronDown className="h-4 w-4 text-slate-400" /> : <ChevronRight className="h-4 w-4 text-slate-400" />}
                      <span className="min-w-[160px] flex-1">
                        <span className="font-medium text-slate-900">{p.name}</span>
                        {p.designation && <span className="ml-2 text-xs text-slate-500">{p.designation}</span>}
                      </span>
                      <span className="text-xs text-slate-700">{p.today} today</span>
                      <span className={cx("text-xs", p.overdue ? "font-semibold text-red-700" : "text-slate-400")}>{p.overdue} overdue</span>
                      <span className="text-xs text-amber-800">{p.in_review} in review</span>
                      <span className="text-xs text-emerald-700">{p.done_today} done</span>
                    </button>
                    {isOpen && (
                      <ul className="space-y-1 px-11 pb-3 text-sm">
                        {p.tasks.length === 0 && <li className="text-xs text-slate-500">Nothing left to do today.</li>}
                        {p.tasks.map((t) => (
                          <li key={t.id} className={cx("flex flex-wrap items-center gap-2 rounded px-2 py-1", t.overdue && "bg-red-50")}>
                            {base === "/admin"
                              ? <Link href={`/admin/tasks/${t.id}`} className="font-mono text-xs text-navy-700 hover:underline">{t.code}</Link>
                              : <span className="font-mono text-xs text-slate-500">{t.code}</span>}
                            <span className="flex-1 text-slate-800">{t.title}</span>
                            <span className={cx("text-xs capitalize", PRIO[t.priority] ?? "text-slate-600")}>{t.priority}</span>
                            <span className="text-xs text-slate-500">{t.status.replace("_", " ")}</span>
                            <span className={cx("text-xs", t.overdue ? "font-semibold text-red-700" : "text-slate-500")}>
                              {t.overdue ? `due ${new Date(t.due_date).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}` : "today"}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          </Card>
        </>
      )}
    </>
  );
}
