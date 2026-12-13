import type { TaskPriority, TaskStatus } from "@/types";

export type Tone = "green" | "slate" | "amber" | "red" | "navy" | "blue";

export const STATUS_META: Record<TaskStatus, { label: string; tone: Tone; slug: string }> = {
  not_started: { label: "Not Started", tone: "slate", slug: "not-started" },
  in_progress: { label: "In Progress", tone: "blue", slug: "in-progress" },
  on_hold: { label: "On Hold", tone: "amber", slug: "on-hold" },
  under_review: { label: "Under Review", tone: "navy", slug: "under-review" },
  revision_required: { label: "Revision Required", tone: "red", slug: "revision-required" },
  completed: { label: "Completed", tone: "green", slug: "completed" },
  cancelled: { label: "Cancelled", tone: "slate", slug: "cancelled" },
};

export const STATUSES = Object.keys(STATUS_META) as TaskStatus[];

export function statusFromSlug(slug: string): TaskStatus | null {
  const found = STATUSES.find((s) => STATUS_META[s].slug === slug);
  return found ?? null;
}

export const PRIORITY_META: Record<TaskPriority, { label: string; tone: Tone }> = {
  low: { label: "Low", tone: "slate" },
  medium: { label: "Medium", tone: "blue" },
  high: { label: "High", tone: "amber" },
  critical: { label: "Critical", tone: "red" },
};

export const PRIORITIES = Object.keys(PRIORITY_META) as TaskPriority[];

/** Status changes each role may make from the task page (mirrors the backend rules). */
export const EMPLOYEE_NEXT: Partial<Record<TaskStatus, TaskStatus[]>> = {
  not_started: ["in_progress", "on_hold"],
  in_progress: ["on_hold"],
  on_hold: ["in_progress"],
  revision_required: ["in_progress"],
};

export const ADMIN_TARGETS: TaskStatus[] = ["not_started", "in_progress", "on_hold", "completed", "cancelled"];

const dateFmt = new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" });

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.split("-").map(Number);
  return dateFmt.format(new Date(y, m - 1, d));
}

/** "Due in 3 days", "Due today", "2 days overdue" relative to the local date. */
export function dueLabel(iso: string | null, done: boolean): string | null {
  if (!iso || done) return null;
  const [y, m, d] = iso.split("-").map(Number);
  const due = new Date(y, m - 1, d).getTime();
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const days = Math.round((due - today) / 86_400_000);
  if (days === 0) return "Due today";
  if (days === 1) return "Due tomorrow";
  if (days > 1) return `Due in ${days} days`;
  return `${-days} day${days === -1 ? "" : "s"} overdue`;
}

export function isDone(status: TaskStatus): boolean {
  return status === "completed" || status === "cancelled";
}

const FIELD_LABELS: Record<string, string> = {
  title: "title",
  description: "description",
  department_id: "department",
  priority: "priority",
  start_date: "start date",
  due_date: "due date",
  expected_result: "expected result",
  instructions: "instructions",
  additional_notes: "notes",
};

type Details = Record<string, unknown>;

function statusLabel(v: unknown): string {
  return typeof v === "string" && v in STATUS_META ? STATUS_META[v as TaskStatus].label : String(v);
}

/** Human-readable sentence for a task activity entry. */
export function describeActivity(action: string, details: Details): string {
  switch (action) {
    case "task.created":
      return "created the task";
    case "task.status_changed":
      return `changed status from ${statusLabel(details.from)} to ${statusLabel(details.to)}`;
    case "task.progress_updated":
      return `updated progress to ${String(details.to)}%`;
    case "task.overdue":
      return "— the task became overdue";
    case "announcement.created":
      return `posted the announcement “${String(details.title)}”`;
    case "announcement.deleted":
      return `removed the announcement “${String(details.title)}”`;
    case "message.sent":
      return "sent a message";
    case "message.edited":
      return "edited a message";
    case "message.deleted":
      return "deleted a message";
    case "task.submitted":
      return "submitted the task for review";
    case "task.approved":
      return "approved the task";
    case "task.revision_requested":
      return "requested a revision";
    case "task.rejected":
      return "rejected the submission";
    case "task.progress_auto":
      return "switched progress back to milestones";
    case "task.result_updated":
      return "updated the result achieved";
    case "milestone.created":
      return `added milestone “${String(details.title)}”`;
    case "milestone.deleted":
      return `removed milestone “${String(details.title)}”`;
    case "milestone.reordered":
      return "reordered the milestones";
    case "milestone.updated": {
      const changes = (details.changes ?? {}) as Record<string, { from: unknown; to: unknown }>;
      if (changes.status) return `marked “${String(details.title)}” as ${String(changes.status.to).replace("_", " ")}`;
      return `updated milestone “${String(details.title)}”`;
    }
    case "attachment.uploaded":
      return `uploaded ${String(details.filename)}`;
    case "attachment.deleted":
      return `removed file ${String(details.filename)}`;
    case "task.archived":
      return "archived the task";
    case "task.restored":
      return "restored the task";
    case "task.assignees_changed": {
      const names = (list: unknown) =>
        Array.isArray(list) ? list.map((x) => (x as { name: string }).name).join(", ") : "";
      const parts = [];
      if (names(details.added)) parts.push(`assigned ${names(details.added)}`);
      if (names(details.removed)) parts.push(`removed ${names(details.removed)}`);
      return parts.join(" and ") || "changed assignees";
    }
    case "task.updated": {
      const changes = (details.changes ?? {}) as Record<string, { from: unknown; to: unknown }>;
      const parts = Object.entries(changes).map(([field, c]) => {
        const label = FIELD_LABELS[field] ?? field;
        if (field === "due_date" || field === "start_date")
          return `${label} ${formatDate(c.from as string | null)} → ${formatDate(c.to as string | null)}`;
        if (field === "priority") return `priority ${String(c.from)} → ${String(c.to)}`;
        return label;
      });
      return `changed ${parts.join(", ")}`;
    }
    default:
      return action;
  }
}
