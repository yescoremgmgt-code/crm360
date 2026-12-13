"use client";

import { AlertTriangle, CalendarClock, CheckCircle2, ClipboardCheck, Flame, MessageSquare, RefreshCw, Timer } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { CategoryBars, ChartCard, SERIES } from "@/components/Charts";
import { PriorityBadge, ProgressBar, StatusBadge } from "@/components/TaskBits";
import { Alert, Avatar, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { timeAgo } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { reportsService } from "@/services/reports";
import type { TaskBrief } from "@/types";

function Panel({ title, icon: Icon, tone, count, children, empty }: { title: string; icon: typeof Flame; tone: string; count: number; children: ReactNode; empty: string }) {
  return (
    <Card className="flex flex-col">
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Icon className={cx("h-4 w-4", tone)} aria-hidden /> {title}
        </h2>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold tabular-nums text-slate-700">{count}</span>
      </div>
      {count === 0 ? <p className="px-4 py-6 text-sm text-slate-500">{empty}</p> : <div className="max-h-80 overflow-y-auto">{children}</div>}
    </Card>
  );
}

function TaskRows({ items, extra }: { items: TaskBrief[]; extra?: (t: TaskBrief) => ReactNode }) {
  return (
    <ul className="divide-y divide-slate-100">
      {items.map((t) => (
        <li key={t.id}>
          <Link href={`/admin/tasks/${t.id}`} className="block px-4 py-2.5 hover:bg-slate-50">
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-sm font-medium text-slate-900">{t.title}</span>
              <span className="shrink-0 text-xs text-slate-500">{extra?.(t)}</span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
              <span className="font-mono text-[11px] text-slate-400">{t.task_code}</span>
              <span className="truncate">{t.assignees.join(", ") || "Unassigned"}</span>
              <PriorityBadge priority={t.priority} />
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function CommandCenterPage() {
  const { data, loading, error, reload } = useAsync(() => reportsService.commandCenter());

  return (
    <>
      <PageHeader
        title="Command Center"
        subtitle="Bottlenecks, deadlines and workloads at a glance"
        actions={
          <Button variant="secondary" onClick={() => void reload()} loading={loading && !!data}>
            <RefreshCw className="h-4 w-4" aria-hidden /> Refresh
          </Button>
        }
      />
      {error && <Alert>{error}</Alert>}
      {!data ? (
        loading ? <Spinner /> : null
      ) : (
        <div className="space-y-6">
          {data.high_workload.length > 0 && (
            <Alert tone="amber">
              <strong>High workload:</strong> {data.high_workload.map((w) => `${w.user.full_name} (${w.open} open${w.overdue ? `, ${w.overdue} overdue` : ""})`).join(" · ")}
            </Alert>
          )}

          <div className="grid gap-6 xl:grid-cols-5">
            <div className="xl:col-span-3">
              <ChartCard title="Team workload comparison" subtitle="Open tasks per person, by state (live)">
                <CategoryBars
                  data={data.workloads.map((w) => ({ name: w.user.full_name, in_progress: w.in_progress, pending: w.pending, under_review: w.under_review }))}
                  category="name"
                  stacked
                  series={[
                    { key: "in_progress", label: "In progress", color: SERIES[0] },
                    { key: "pending", label: "Pending (not started / on hold / revision)", color: SERIES[1] },
                    { key: "under_review", label: "Under review", color: SERIES[2] },
                  ]}
                />
              </ChartCard>
            </div>
            <Card className="overflow-x-auto xl:col-span-2">
              <table className="min-w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-3 py-2.5">Employee</th>
                    <th className="px-2 py-2.5 text-right">Open</th>
                    <th className="px-2 py-2.5 text-right">Overdue</th>
                    <th className="px-2 py-2.5 text-right">Due 7d</th>
                    <th className="px-2 py-2.5 text-right">Urgent</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.workloads.map((w) => (
                    <tr key={w.user.id} className={cx(w.high_workload && "bg-amber-50/60")}>
                      <td className="px-3 py-2">
                        <Link href={`/admin/team/${w.user.slug}`} className="flex items-center gap-2 hover:underline">
                          <Avatar name={w.user.full_name} color={w.user.avatar_color} size="sm" />
                          <span className="min-w-0">
                            <span className="block truncate font-medium text-slate-900">{w.user.full_name}</span>
                            <span className="block text-[11px] text-slate-400">active {timeAgo(w.last_activity_at)}</span>
                          </span>
                        </Link>
                      </td>
                      <td className="px-2 py-2 text-right tabular-nums">{w.open}</td>
                      <td className={cx("px-2 py-2 text-right tabular-nums", w.overdue > 0 && "font-semibold text-red-600")}>{w.overdue}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{w.due_7_days}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{w.urgent}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="px-3 py-2 text-[11px] text-slate-400">Urgent = high or critical priority. Highlighted = 8+ open or 3+ overdue.</p>
            </Card>
          </div>

          <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
            <Panel title="Overdue" icon={AlertTriangle} tone="text-red-600" count={data.overdue.length} empty="Nothing overdue.">
              <TaskRows items={data.overdue} extra={(t) => <span className="font-medium text-red-600">{t.days_overdue}d late</span>} />
            </Panel>
            <Panel title="Due today" icon={CalendarClock} tone="text-amber-600" count={data.due_today.length} empty="Nothing due today.">
              <TaskRows items={data.due_today} extra={(t) => <StatusBadge status={t.status} />} />
            </Panel>
            <Panel title="Due in the next 7 days" icon={Timer} tone="text-navy-500" count={data.due_7_days.length} empty="Nothing due this week.">
              <TaskRows items={data.due_7_days} extra={(t) => formatDate(t.due_date)} />
            </Panel>
            <Panel title={`No update in ${data.stale_days}+ days`} icon={Flame} tone="text-orange-600" count={data.stale.length} empty="Every open task has recent activity.">
              <TaskRows items={data.stale} extra={(t) => `updated ${timeAgo(t.updated_at)}`} />
            </Panel>
            <Panel title="Waiting for your approval" icon={ClipboardCheck} tone="text-navy-600" count={data.waiting_approval.length} empty="No submissions waiting.">
              <ul className="divide-y divide-slate-100">
                {data.waiting_approval.map((p) => (
                  <li key={p.approval_id}>
                    <Link href={`/admin/tasks/${p.task_id}`} className="block px-4 py-2.5 hover:bg-slate-50">
                      <div className="flex justify-between gap-2">
                        <span className="truncate text-sm font-medium text-slate-900">{p.title}</span>
                        <span className="shrink-0 text-xs text-slate-500">{timeAgo(p.submitted_at)}</span>
                      </div>
                      <div className="text-xs text-slate-500">
                        {p.task_code} · {p.submitted_by.full_name}
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
              <Link href="/admin/approvals" className="block border-t border-slate-100 px-4 py-2 text-center text-xs font-medium text-navy-700 hover:bg-slate-50">
                Open Pending Approvals →
              </Link>
            </Panel>
            <Panel title="Awaiting your reply" icon={MessageSquare} tone="text-sky-600" count={data.awaiting_reply.length} empty="No unanswered messages from the team.">
              <ul className="divide-y divide-slate-100">
                {data.awaiting_reply.map((c) => (
                  <li key={c.task_id}>
                    <Link href={`/admin/tasks/${c.task_id}#conversation`} className="block px-4 py-2.5 hover:bg-slate-50">
                      <div className="flex justify-between gap-2">
                        <span className="truncate text-sm font-medium text-slate-900">{c.title}</span>
                        <span className="shrink-0 text-xs text-slate-500">{timeAgo(c.last_message_at)}</span>
                      </div>
                      <p className="truncate text-xs text-slate-500">
                        <strong className="font-medium">{c.last_author.full_name}:</strong> {c.last_snippet}
                      </p>
                    </Link>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>

          <Panel title="Completed in the last 7 days" icon={CheckCircle2} tone="text-emerald-600" count={data.recently_completed.length} empty="No tasks completed this week yet.">
            <ul className="grid divide-y divide-slate-100 md:grid-cols-2 md:divide-y-0">
              {data.recently_completed.map((t) => (
                <li key={t.id} className="md:border-b md:border-slate-100">
                  <Link href={`/admin/tasks/${t.id}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-slate-50">
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium text-slate-900">{t.title}</div>
                      <div className="text-xs text-slate-500">
                        {t.task_code} · {t.assignees.join(", ")} · {timeAgo(t.completed_at)}
                      </div>
                    </div>
                    <div className="w-24">
                      <ProgressBar value={100} />
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      )}
    </>
  );
}
