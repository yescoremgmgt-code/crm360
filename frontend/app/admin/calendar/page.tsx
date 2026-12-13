"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { Alert, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { STATUS_META } from "@/lib/taskMeta";
import { tasksService } from "@/services/tasks";
import { usersService } from "@/services/users";
import type { CalendarItem, User } from "@/types";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const iso = (d: Date) => d.toLocaleDateString("en-CA"); // yyyy-mm-dd in local time

function gridStart(month: Date): Date {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const offset = (first.getDay() + 6) % 7; // Monday = 0
  return new Date(first.getFullYear(), first.getMonth(), 1 - offset);
}

function chipClass(t: CalendarItem): string {
  if (t.is_overdue) return "bg-red-50 text-red-700 border-red-200";
  if (t.status === "completed") return "bg-emerald-50 text-emerald-700 border-emerald-200 line-through";
  if (t.status === "cancelled") return "bg-slate-50 text-slate-400 border-slate-200 line-through";
  if (t.status === "under_review") return "bg-navy-50 text-navy-700 border-navy-200";
  if (t.priority === "critical" || t.priority === "high") return "bg-amber-50 text-amber-800 border-amber-200";
  return "bg-sky-50 text-sky-800 border-sky-200";
}

export default function CalendarPage() {
  const [month, setMonth] = useState(() => {
    const n = new Date();
    return new Date(n.getFullYear(), n.getMonth(), 1);
  });
  const [assignee, setAssignee] = useState("");
  const [employees, setEmployees] = useState<User[]>([]);
  const [items, setItems] = useState<CalendarItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string>(iso(new Date()));

  const days = useMemo(() => {
    const start = gridStart(month);
    return Array.from({ length: 42 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
  }, [month]);

  useEffect(() => {
    usersService.list({ role: "employee" }).then(setEmployees).catch(() => undefined);
  }, []);

  useEffect(() => {
    let active = true;
    setItems(null);
    tasksService
      .calendar(iso(days[0]), iso(days[41]), assignee ? Number(assignee) : undefined)
      .then((d) => active && setItems(d))
      .catch((e) => active && setError(errorMessage(e)));
    return () => {
      active = false;
    };
  }, [days, assignee]);

  const byDay = useMemo(() => {
    const map: Record<string, CalendarItem[]> = {};
    for (const t of items ?? []) if (t.due_date) (map[t.due_date] ??= []).push(t);
    return map;
  }, [items]);

  const todayIso = iso(new Date());
  const monthLabel = month.toLocaleDateString("en-IN", { month: "long", year: "numeric" });
  const selectedItems = byDay[selected] ?? [];

  return (
    <>
      <PageHeader title="Task Calendar" subtitle="Tasks by due date" />
      {error && <Alert>{error}</Alert>}

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 p-3">
          <div className="flex items-center gap-1">
            <Button variant="ghost" aria-label="Previous month" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}>
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <h2 className="min-w-40 text-center text-base font-semibold text-slate-900">{monthLabel}</h2>
            <Button variant="ghost" aria-label="Next month" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}>
              <ChevronRight className="h-4 w-4" />
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                const n = new Date();
                setMonth(new Date(n.getFullYear(), n.getMonth(), 1));
                setSelected(iso(n));
              }}
            >
              Today
            </Button>
          </div>
          <select
            aria-label="Employee"
            value={assignee}
            onChange={(e) => setAssignee(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-700"
          >
            <option value="">All employees</option>
            {employees.map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name}
              </option>
            ))}
          </select>
        </div>

        {!items ? (
          <Spinner />
        ) : (
          <div className="grid grid-cols-7 text-xs">
            {WEEKDAYS.map((d) => (
              <div key={d} className="border-b border-slate-200 bg-slate-50 px-2 py-2 text-center font-medium text-slate-500">
                {d}
              </div>
            ))}
            {days.map((d) => {
              const key = iso(d);
              const list = byDay[key] ?? [];
              const inMonth = d.getMonth() === month.getMonth();
              return (
                <button
                  key={key}
                  onClick={() => setSelected(key)}
                  className={cx(
                    "min-h-16 border-b border-r border-slate-100 p-1 text-left align-top transition-colors sm:min-h-24",
                    !inMonth && "bg-slate-50/60 text-slate-400",
                    selected === key && "ring-2 ring-inset ring-navy-400",
                  )}
                >
                  <span className={cx("inline-flex h-6 w-6 items-center justify-center rounded-full text-xs", key === todayIso ? "bg-navy-900 font-semibold text-white" : "text-slate-600")}>
                    {d.getDate()}
                  </span>
                  {/* Small screens: dots; larger: chips */}
                  {list.length > 0 && (
                    <span className="ml-1 inline-flex gap-0.5 sm:hidden">
                      {list.slice(0, 3).map((t) => (
                        <span key={t.id} className={cx("h-1.5 w-1.5 rounded-full", t.is_overdue ? "bg-red-500" : "bg-navy-500")} />
                      ))}
                    </span>
                  )}
                  <div className="mt-1 hidden space-y-1 sm:block">
                    {list.slice(0, 3).map((t) => (
                      <div key={t.id} className={cx("truncate rounded border px-1.5 py-0.5 text-[11px]", chipClass(t))} title={`${t.task_code} ${t.title}`}>
                        {t.title}
                      </div>
                    ))}
                    {list.length > 3 && <div className="px-1 text-[11px] text-slate-500">+{list.length - 3} more</div>}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </Card>

      <Card className="mt-4">
        <h3 className="border-b border-slate-100 px-5 py-3 text-sm font-semibold text-slate-900">
          Due {new Date(selected + "T00:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}
        </h3>
        {selectedItems.length === 0 ? (
          <p className="px-5 py-6 text-sm text-slate-500">No tasks due on this day.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {selectedItems.map((t) => (
              <li key={t.id}>
                <Link href={`/admin/tasks/${t.id}`} className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50">
                  <div className="min-w-0">
                    <div className="font-mono text-[11px] text-slate-400">{t.task_code}</div>
                    <div className="truncate text-sm font-medium text-slate-900">{t.title}</div>
                    <div className="truncate text-xs text-slate-500">{t.assignees.join(", ")}</div>
                  </div>
                  <span className={cx("shrink-0 rounded border px-2 py-0.5 text-xs", chipClass(t))}>
                    {t.is_overdue ? "Overdue" : STATUS_META[t.status].label}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
