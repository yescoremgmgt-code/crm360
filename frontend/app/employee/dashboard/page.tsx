"use client";

import { AlertTriangle, CalendarClock, CalendarDays, CheckCircle2, ClipboardList, Hourglass, Loader } from "lucide-react";
import Link from "next/link";

import { AnnouncementsCard } from "@/components/Announcements";
import { MyResponsibilitiesCard } from "@/components/Responsibilities";
import { useAuth } from "@/components/AuthProvider";
import { OverdueBadge, PriorityBadge, StatusBadge } from "@/components/TaskBits";
import { LeadReportCard } from "@/components/leads/LeadReportCard";
import { DesignerAttendance } from "@/components/orders/DesignerAttendance";
import { DesignReviewBox, DesignerPlateBox, PaymentNeededBox, PaymentsToCheckBox, UnbilledBox } from "@/components/orders/DashboardBoxes";
import { Alert, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { timeAgo } from "@/lib/format";
import { dueLabel, formatDate } from "@/lib/taskMeta";
import { tasksService } from "@/services/tasks";
import type { TaskSummary } from "@/types";

function Kpi({ label, value, icon: Icon, href, danger }: { label: string; value: number; icon: typeof ClipboardList; href?: string; danger?: boolean }) {
  const body = (
    <Card className={cx("h-full p-4", href && "transition-shadow hover:shadow-md")}>
      <div className="flex items-start justify-between">
        <span className="text-sm text-slate-500">{label}</span>
        <Icon className={cx("h-4 w-4", danger ? "text-red-500" : "text-navy-400")} aria-hidden />
      </div>
      <div className={cx("mt-2 text-2xl font-semibold tabular-nums", danger && value > 0 ? "text-red-600" : "text-slate-900")}>{value}</div>
    </Card>
  );
  return href ? <Link href={href}>{body}</Link> : body;
}

function TaskRows({ tasks, empty }: { tasks: TaskSummary[]; empty: string }) {
  if (tasks.length === 0) return <p className="px-5 py-6 text-sm text-slate-500">{empty}</p>;
  return (
    <ul className="divide-y divide-slate-100">
      {tasks.map((t) => (
        <li key={t.id}>
          <Link href={`/employee/tasks/${t.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-slate-50">
            <div className="min-w-0 flex-1">
              <div className="font-mono text-[11px] text-slate-400">{t.task_code}</div>
              <div className="truncate text-sm font-medium text-slate-900">{t.title}</div>
              <div className="mt-1 flex flex-wrap items-center gap-1.5">
                <StatusBadge status={t.status} />
                <PriorityBadge priority={t.priority} />
                {t.is_overdue && <OverdueBadge />}
              </div>
            </div>
            <div className="shrink-0 text-right text-xs">
              <div className={t.is_overdue ? "font-medium text-red-600" : "text-slate-700"}>{formatDate(t.due_date)}</div>
              <div className="text-slate-400">{dueLabel(t.due_date, false)}</div>
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function EmployeeDashboard() {
  const { user } = useAuth();
  const { data, loading, error } = useAsync(() => tasksService.myDashboard());
  if (!user) return null;
  const firstName = user.full_name.split(" ")[0];

  return (
    <>
      <PageHeader title={`Hello, ${firstName}`} subtitle={user.designation ?? "Your work at a glance"} />
      {user.work_roles?.includes("designer") && <DesignerAttendance mode="self" />}
      <MyResponsibilitiesCard />
      <AnnouncementsCard />
      {user.work_roles?.includes("lead_reporter") && <div className="mb-4"><LeadReportCard base="/employee/lead-reports" /></div>}
      {user.work_roles?.includes("accounts") && <PaymentsToCheckBox />}
      {user.work_roles?.includes("salesperson") && <PaymentNeededBox />}
      {(user.work_roles?.includes("salesperson") || user.work_roles?.includes("management") || user.work_roles?.includes("plate")) && <DesignReviewBox />}
      {user.work_roles?.includes("designer") && <DesignerPlateBox />}
      {(user.work_roles?.includes("salesperson") || user.work_roles?.includes("management")) && <UnbilledBox />}
      {error && <Alert>{error}</Alert>}
      {loading && !data ? (
        <Spinner />
      ) : (
        data && (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
              <Kpi label="Assigned" value={data.counts.total} icon={ClipboardList} href="/employee/tasks" />
              <Kpi label="Pending" value={data.counts.pending} icon={Hourglass} href="/employee/tasks" />
              <Kpi label="In Progress" value={data.counts.in_progress} icon={Loader} href="/employee/tasks/status/in-progress" />
              <Kpi label="Completed" value={data.counts.completed} icon={CheckCircle2} href="/employee/tasks/status/completed" />
              <Kpi label="Overdue" value={data.counts.overdue} icon={AlertTriangle} danger />
              <Kpi label="Due Today" value={data.due_today} icon={CalendarClock} />
              <Kpi label="Due This Week" value={data.due_this_week} icon={CalendarDays} />
            </div>

            {data.counts.revision_required > 0 && (
              <div className="mt-4">
                <Alert tone="amber">
                  {data.counts.revision_required} task{data.counts.revision_required === 1 ? " needs" : "s need"} revision.
                </Alert>
              </div>
            )}

            <div className="mt-6 grid gap-6 lg:grid-cols-2">
              {data.overdue.length > 0 && (
                <Card className="border-red-200">
                  <h2 className="border-b border-red-100 px-5 py-3 text-sm font-semibold text-red-700">Overdue</h2>
                  <TaskRows tasks={data.overdue} empty="" />
                </Card>
              )}
              <Card>
                <h2 className="border-b border-slate-100 px-5 py-3 text-sm font-semibold text-slate-900">Upcoming deadlines</h2>
                <TaskRows tasks={data.upcoming} empty="No upcoming deadlines." />
              </Card>
              <Card>
                <h2 className="border-b border-slate-100 px-5 py-3 text-sm font-semibold text-slate-900">Recent messages</h2>
                {data.recent_messages.length === 0 ? (
                  <p className="px-5 py-6 text-sm text-slate-500">No messages yet.</p>
                ) : (
                  <ul className="divide-y divide-slate-100">
                    {data.recent_messages.map((m) => (
                      <li key={m.id}>
                        <Link href={`/employee/tasks/${m.task_id}#conversation`} className="block px-5 py-3 hover:bg-slate-50">
                          <div className="flex justify-between gap-2 text-xs text-slate-500">
                            <span>
                              <strong className="font-medium text-slate-800">{m.author.full_name}</strong> · {m.task_code}
                            </span>
                            <span>{timeAgo(m.created_at)}</span>
                          </div>
                          <p className="truncate text-sm text-slate-700">{m.snippet}</p>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>
          </>
        )
      )}
    </>
  );
}
