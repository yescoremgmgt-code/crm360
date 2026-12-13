"use client";

import { AlertTriangle } from "lucide-react";

import { Avatar, Badge, cx } from "@/components/ui";
import { dueLabel, formatDate, isDone, PRIORITY_META, STATUS_META } from "@/lib/taskMeta";
import type { Task, TaskPriority, TaskStatus, UserBrief } from "@/types";

export function StatusBadge({ status }: { status: TaskStatus }) {
  const m = STATUS_META[status];
  return <Badge tone={m.tone}>{m.label}</Badge>;
}

export function PriorityBadge({ priority }: { priority: TaskPriority }) {
  const m = PRIORITY_META[priority];
  return <Badge tone={m.tone}>{m.label}</Badge>;
}

export function OverdueBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-red-600 px-2 py-0.5 text-xs font-medium text-white">
      <AlertTriangle className="h-3 w-3" aria-hidden /> Overdue
    </span>
  );
}

export function ProgressBar({ value, className }: { value: number; className?: string }) {
  const v = Math.max(0, Math.min(100, value));
  return (
    <div className={cx("flex items-center gap-2", className)}>
      <div className="h-1.5 w-full min-w-12 overflow-hidden rounded-full bg-slate-200">
        <div
          className={cx("h-full rounded-full", v === 100 ? "bg-emerald-500" : "bg-navy-600")}
          style={{ width: `${v}%` }}
        />
      </div>
      <span className="w-9 shrink-0 text-right text-xs tabular-nums text-slate-600">{v}%</span>
    </div>
  );
}

export function DueDate({ date, status, overdue }: { date: string | null; status: TaskStatus; overdue: boolean }) {
  const hint = dueLabel(date, isDone(status));
  return (
    <div>
      <div className={cx("whitespace-nowrap", overdue ? "font-medium text-red-600" : "text-slate-700")}>
        {formatDate(date)}
      </div>
      {hint && <div className={cx("text-xs", overdue ? "text-red-500" : "text-slate-400")}>{hint}</div>}
    </div>
  );
}

export function AssigneeStack({ users, max = 3 }: { users: UserBrief[]; max?: number }) {
  if (users.length === 0) return <span className="text-slate-400">—</span>;
  const shown = users.slice(0, max);
  return (
    <div className="flex items-center gap-2">
      <div className="flex -space-x-2">
        {shown.map((u) => (
          <span key={u.id} className="rounded-full ring-2 ring-white" title={u.full_name}>
            <Avatar name={u.full_name} color={u.avatar_color} size="sm" />
          </span>
        ))}
      </div>
      <span className="truncate text-sm text-slate-700">
        {users.length === 1 ? users[0].full_name : `${users[0].full_name} +${users.length - 1}`}
      </span>
    </div>
  );
}

/** Small tag for tasks an employee added for themselves (not given by the boss). */
export function SelfAddedBadge({ task }: { task: Pick<Task, "created_by" | "assigner"> }) {
  if (task.assigner) {
    return (
      <span
        className="inline-flex items-center rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-medium text-violet-700 ring-1 ring-inset ring-violet-200"
        title={`Assigned by ${task.assigner.full_name}`}
      >
        From {task.assigner.full_name}
      </span>
    );
  }
  if (task.created_by?.role !== "employee") return null;
  return (
    <span
      className="inline-flex items-center rounded-full bg-sky-50 px-2 py-0.5 text-[11px] font-medium text-sky-700 ring-1 ring-inset ring-sky-200"
      title={`Added by ${task.created_by.full_name}`}
    >
      Self-added
    </span>
  );
}
