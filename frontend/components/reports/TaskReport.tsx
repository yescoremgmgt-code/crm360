"use client";

import { Download, FileSpreadsheet, Info } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState, type ReactNode } from "react";

import { CategoryBars, ChartCard, HorizontalBars, PRIORITY_RAMP, SERIES, TrendLines } from "@/components/Charts";
import { Alert, Card, cx, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate, STATUS_META } from "@/lib/taskMeta";
import { reportsService, type ReportParams } from "@/services/reports";
import { usersService } from "@/services/users";
import type { Department, PerfStats, Report, User } from "@/types";

const selectCls = "rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-700";

function Kpi({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <Card className="p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{value}</div>
      {hint && <div className="mt-0.5 text-[11px] text-slate-400">{hint}</div>}
    </Card>
  );
}

function ExportCsv({ params, section }: { params: ReportParams; section: string }) {
  return (
    <a href={reportsService.exportUrl(params, "csv", section)} className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-navy-700 hover:bg-navy-50">
      <Download className="h-3.5 w-3.5" aria-hidden /> CSV
    </a>
  );
}

function PerfTable({ rows, nameLabel }: { rows: (PerfStats & { name: string; key: string | number })[]; nameLabel: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
          <tr className="border-b border-slate-200">
            <th className="py-2 pr-3">{nameLabel}</th>
            <th className="px-2 py-2 text-right">Assigned</th>
            <th className="px-2 py-2 text-right">Completed</th>
            <th className="px-2 py-2 text-right">On time</th>
            <th className="px-2 py-2 text-right">Avg days</th>
            <th className="px-2 py-2 text-right">Open now</th>
            <th className="px-2 py-2 text-right">Overdue now</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r) => (
            <tr key={r.key}>
              <td className="py-2 pr-3 font-medium text-slate-900">{r.name}</td>
              <td className="px-2 py-2 text-right tabular-nums">{r.assigned}</td>
              <td className="px-2 py-2 text-right tabular-nums">{r.completed}</td>
              <td className="px-2 py-2 text-right tabular-nums">{r.on_time_percent === null ? "—" : `${r.on_time_percent}%`}</td>
              <td className="px-2 py-2 text-right tabular-nums">{r.avg_completion_days ?? "—"}</td>
              <td className="px-2 py-2 text-right tabular-nums">{r.open_now}</td>
              <td className={cx("px-2 py-2 text-right tabular-nums", r.overdue_now > 0 && "font-semibold text-red-600")}>{r.overdue_now}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function TaskReport({ start, end }: { start: string; end: string }) {
  const range = useMemo(() => ({ start, end }), [start, end]);
  const [employee, setEmployee] = useState("");
  const [department, setDepartment] = useState("");
  const [employees, setEmployees] = useState<User[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [data, setData] = useState<Report | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    usersService.list({ role: "employee" }).then(setEmployees).catch(() => undefined);
    usersService.departments().then(setDepartments).catch(() => undefined);
  }, []);

  const params: ReportParams = useMemo(
    () => ({ ...range, employee_id: employee ? Number(employee) : undefined, department_id: department ? Number(department) : undefined }),
    [range, employee, department],
  );

  useEffect(() => {
    if (!range.start || !range.end) return;
    let active = true;
    setLoading(true);
    setError(null);
    reportsService
      .report(params)
      .then((r) => active && setData(r))
      .catch((e) => active && setError(errorMessage(e)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [params, range.start, range.end]);

  const fmtPeriod = (v: string) => new Date(v + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" });

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold text-slate-900">Tasks report</h2>
        <a href={reportsService.exportUrl(params, "xlsx")} className="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 print:hidden">
          <FileSpreadsheet className="h-4 w-4" aria-hidden /> Tasks only (Excel)
        </a>
      </div>

      {/* Filters for the tasks report */}
      <Card className="mb-6 flex flex-wrap items-end gap-2 p-3 print:hidden">
        <select aria-label="Employee" className={selectCls} value={employee} onChange={(e) => setEmployee(e.target.value)}>
          <option value="">All employees</option>
          {employees.map((u) => (
            <option key={u.id} value={u.id}>
              {u.full_name}
            </option>
          ))}
        </select>
        <select aria-label="Department" className={selectCls} value={department} onChange={(e) => setDepartment(e.target.value)}>
          <option value="">All departments</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
        {data && (
          <span className="ml-auto text-xs text-slate-400">
            {formatDate(data.start)} – {formatDate(data.end)} · generated {formatDateTime(data.generated_at)}
          </span>
        )}
      </Card>

      {error && <Alert>{error}</Alert>}
      {!data ? (
        loading ? <Spinner /> : null
      ) : (
        <div className={cx("space-y-6", loading && "opacity-60")}>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <Kpi label="Assigned in period" value={data.totals.assigned} />
            <Kpi label="Completed in period" value={data.totals.completed} />
            <Kpi label="Completed on time" value={data.totals.on_time_percent === null ? "—" : `${data.totals.on_time_percent}%`} hint={`${data.totals.on_time} of ${data.totals.completed}`} />
            <Kpi label="Avg completion time" value={data.totals.avg_completion_days === null ? "—" : `${data.totals.avg_completion_days} d`} hint="start → approval" />
            <Kpi label="Open now" value={data.totals.open_now} hint="current snapshot" />
            <Kpi label="Overdue now" value={<span className={data.totals.overdue_now ? "text-red-600" : undefined}>{data.totals.overdue_now}</span>} hint="current snapshot" />
          </div>

          <div className="grid gap-6 xl:grid-cols-2">
            <ChartCard title="Employee-wise performance" subtitle="Tasks assigned vs completed in the period" actions={<ExportCsv params={params} section="employees" />}>
              <CategoryBars
                data={data.employees.map((e) => ({ name: e.name, assigned: e.assigned, completed: e.completed }))}
                category="name"
                series={[
                  { key: "assigned", label: "Assigned", color: SERIES[0] },
                  { key: "completed", label: "Completed", color: SERIES[1] },
                ]}
              />
              <div className="mt-4 border-t border-slate-100 pt-3">
                <PerfTable rows={data.employees.map((e) => ({ ...e, key: e.user_id }))} nameLabel="Employee" />
              </div>
            </ChartCard>

            <ChartCard title="Task completion trend" subtitle={`Assigned vs completed per ${data.trend_granularity}`} actions={<ExportCsv params={params} section="trend" />}>
              <TrendLines
                data={data.trend}
                x="period"
                xFormat={fmtPeriod}
                series={[
                  { key: "assigned", label: "Assigned", color: SERIES[0] },
                  { key: "completed", label: "Completed", color: SERIES[1] },
                ]}
              />
              <details className="mt-3 text-xs text-slate-500">
                <summary className="cursor-pointer">Show as table</summary>
                <table className="mt-2 min-w-full">
                  <thead>
                    <tr className="text-left">
                      <th className="py-1">{data.trend_granularity === "week" ? "Week of" : "Date"}</th>
                      <th className="py-1 text-right">Assigned</th>
                      <th className="py-1 text-right">Completed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.trend.map((b) => (
                      <tr key={b.period}>
                        <td className="py-0.5">{formatDate(b.period)}</td>
                        <td className="py-0.5 text-right tabular-nums">{b.assigned}</td>
                        <td className="py-0.5 text-right tabular-nums">{b.completed}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
            </ChartCard>

            <ChartCard title="Completed vs pending" subtitle="Current status of tasks assigned in the period" actions={<ExportCsv params={params} section="status" />}>
              <HorizontalBars
                data={data.status_breakdown.map((s) => ({ status: STATUS_META[s.status].label, tasks: s.count }))}
                category="status"
                series={[{ key: "tasks", label: "Tasks", color: SERIES[0] }]}
              />
            </ChartCard>

            <ChartCard title="Workload distribution" subtitle="Open tasks per person by priority (current)" actions={<ExportCsv params={params} section="workload" />}>
              <HorizontalBars
                data={data.workload}
                category="name"
                stacked
                series={[
                  { key: "low", label: "Low", color: PRIORITY_RAMP.low },
                  { key: "medium", label: "Medium", color: PRIORITY_RAMP.medium },
                  { key: "high", label: "High", color: PRIORITY_RAMP.high },
                  { key: "critical", label: "Critical", color: PRIORITY_RAMP.critical },
                ]}
              />
            </ChartCard>
          </div>

          {!employee && (
            <ChartCard title="Department-wise performance" actions={<ExportCsv params={params} section="departments" />}>
              <PerfTable rows={data.departments.map((d) => ({ ...d, key: d.department_id ?? "none" }))} nameLabel="Department" />
            </ChartCard>
          )}

          <ChartCard title="Overdue tasks" subtitle="Open tasks past their due date (current)" actions={<ExportCsv params={params} section="overdue" />}>
            {data.overdue.length === 0 ? (
              <p className="py-4 text-sm text-slate-500">Nothing overdue.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
                    <tr className="border-b border-slate-200">
                      <th className="py-2 pr-3">Task</th>
                      <th className="px-2 py-2">Assigned to</th>
                      <th className="px-2 py-2">Due</th>
                      <th className="px-2 py-2 text-right">Days late</th>
                      <th className="px-2 py-2">Status</th>
                      <th className="px-2 py-2 text-right">Progress</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.overdue.map((t) => (
                      <tr key={t.id}>
                        <td className="py-2 pr-3">
                          <Link href={`/admin/tasks/${t.id}`} className="font-medium text-slate-900 hover:underline">
                            {t.title}
                          </Link>
                          <div className="font-mono text-[11px] text-slate-400">{t.task_code}</div>
                        </td>
                        <td className="px-2 py-2 text-slate-600">{t.assignees.join(", ")}</td>
                        <td className="px-2 py-2 whitespace-nowrap">{formatDate(t.due_date)}</td>
                        <td className="px-2 py-2 text-right font-semibold tabular-nums text-red-600">{t.days_overdue}</td>
                        <td className="px-2 py-2">{STATUS_META[t.status].label}</td>
                        <td className="px-2 py-2 text-right tabular-nums">{t.progress}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </ChartCard>

          <ChartCard title="Expected vs achieved results" subtitle="Tasks completed in the period" actions={<ExportCsv params={params} section="expected_vs_achieved" />}>
            {data.expected_vs_achieved.length === 0 ? (
              <p className="py-4 text-sm text-slate-500">No tasks completed in this period.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
                    <tr className="border-b border-slate-200">
                      <th className="py-2 pr-3">Task</th>
                      <th className="px-2 py-2">Expected</th>
                      <th className="px-2 py-2">Achieved</th>
                      <th className="px-2 py-2">Completed</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 align-top">
                    {data.expected_vs_achieved.map((t) => (
                      <tr key={t.id}>
                        <td className="py-2 pr-3">
                          <Link href={`/admin/tasks/${t.id}`} className="font-medium text-slate-900 hover:underline">
                            {t.title}
                          </Link>
                          <div className="text-xs text-slate-500">{t.assignees.join(", ")}</div>
                        </td>
                        <td className="max-w-xs px-2 py-2 text-slate-700">{t.expected_result ?? <span className="text-slate-400">—</span>}</td>
                        <td className="max-w-xs px-2 py-2 text-slate-700">
                          {t.quantitative_result && <div className="font-medium text-slate-900">{t.quantitative_result}</div>}
                          {t.actual_result ?? (!t.quantitative_result && <span className="text-slate-400">Not recorded</span>)}
                        </td>
                        <td className="whitespace-nowrap px-2 py-2 text-xs">
                          {formatDate(t.completed_on)}
                          <div className={t.on_time ? "text-emerald-700" : "text-red-600"}>{t.on_time ? "✓ On time" : "Late"}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </ChartCard>

          <p className="flex items-start gap-2 text-xs text-slate-500">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            Assigned = tasks created in the period. Completed = tasks approved in the period. On time = completed on or before the due
            date. Average completion time counts days from the start date (or creation) to approval. “Now” figures are a live snapshot
            and do not depend on the date range. Archived tasks are excluded.
          </p>
        </div>
      )}
    </>
  );
}
