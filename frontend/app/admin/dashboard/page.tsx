"use client";

import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  Hourglass,
  Loader,
  MessageSquare,
  Plus,
  Users,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { TaskFormModal } from "@/components/TaskFormModal";
import { LeadReportCard } from "@/components/leads/LeadReportCard";
import { PaymentsToCheckBox } from "@/components/orders/DashboardBoxes";
import { TeamGrid } from "@/components/TeamGrid";
import { Alert, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { boardsService } from "@/services/boards";
import { tasksService } from "@/services/tasks";

function Kpi({
  label,
  value,
  icon: Icon,
  href,
  tone = "navy",
  note,
}: {
  label: string;
  value: number | null;
  icon: typeof Users;
  href?: string;
  tone?: "navy" | "red" | "green" | "amber" | "blue";
  note?: string;
}) {
  const tones = {
    navy: "text-navy-500 bg-navy-50",
    red: "text-red-600 bg-red-50",
    green: "text-emerald-600 bg-emerald-50",
    amber: "text-amber-600 bg-amber-50",
    blue: "text-sky-600 bg-sky-50",
  };
  const body = (
    <Card className={cx("h-full p-4", href && "transition-shadow hover:shadow-md")}>
      <div className="flex items-start justify-between gap-2">
        <span className="text-sm text-slate-500">{label}</span>
        <span className={cx("rounded-md p-1.5", tones[tone])}>
          <Icon className="h-4 w-4" aria-hidden />
        </span>
      </div>
      <div className={cx("mt-2 text-2xl font-semibold tabular-nums", tone === "red" && value ? "text-red-600" : "text-slate-900")}>
        {value ?? "—"}
      </div>
      {note && <div className="mt-0.5 text-xs text-slate-400">{note}</div>}
    </Card>
  );
  return href ? <Link href={href}>{body}</Link> : body;
}

export default function AdminDashboard() {
  const { user } = useAuth();
  const { data, loading, error, reload } = useAsync(() => tasksService.adminDashboard());
  const orderStats = useAsync(() => boardsService.salespersonStats().catch(() => ({})));
  const [creating, setCreating] = useState(false);
  const firstName = user?.full_name.split(" ")[0];

  return (
    <>
      <PageHeader
        title={`Welcome back${firstName ? `, ${firstName}` : ""}`}
        subtitle="Live overview of your core team"
        actions={
          <Button onClick={() => setCreating(true)}>
            <Plus className="h-4 w-4" aria-hidden /> New task
          </Button>
        }
      />

      {error && <Alert>{error}</Alert>}
      {loading && !data ? (
        <Spinner />
      ) : (
        data && (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Kpi label="Total Employees" value={data.total_employees} icon={Users} href="/admin/team" />
              <Kpi label="Total Assigned Tasks" value={data.counts.total} icon={ClipboardList} href="/admin/tasks" />
              <Kpi label="Pending Tasks" value={data.counts.pending} icon={Hourglass} tone="amber" note="Not started, on hold or needing revision" />
              <Kpi label="In Progress" value={data.counts.in_progress} icon={Loader} tone="blue" />
              <Kpi label="Completed" value={data.counts.completed} icon={CheckCircle2} tone="green" />
              <Kpi label="Overdue" value={data.counts.overdue} icon={AlertTriangle} tone="red" />
              <Kpi label="Under Review" value={data.counts.under_review} icon={ClipboardCheck} href="/admin/approvals" tone={data.counts.under_review ? "amber" : "navy"} note={data.counts.under_review ? "Waiting for your approval" : undefined} />
              <Kpi
                label="Awaiting Your Response"
                value={data.awaiting_boss_response}
                icon={MessageSquare}
                href="/admin/conversations?awaiting=1"
                tone={data.awaiting_boss_response ? "amber" : "navy"}
                note={data.awaiting_boss_response ? "Team messages without your reply" : undefined}
              />
            </div>

            <LeadReportCard base="/admin/lead-reports" />
            <div className="mt-6"><PaymentsToCheckBox /></div>

            <div className="mb-3 mt-8 flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">Team Members</h2>
              <Link href="/admin/employees" className="inline-flex items-center gap-1 text-sm font-medium text-navy-700 hover:text-navy-900">
                Manage accounts <ArrowRight className="h-4 w-4" aria-hidden />
              </Link>
            </div>
            <TeamGrid members={data.team} orders={orderStats.data} />
          </>
        )
      )}

      {creating && (
        <TaskFormModal
          onClose={() => setCreating(false)}
          onSaved={() => {
            setCreating(false);
            void reload();
          }}
        />
      )}
    </>
  );
}
