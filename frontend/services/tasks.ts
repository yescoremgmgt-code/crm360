import { api, apiUpload } from "@/lib/api";
import type {
  ActivityFeed,
  Approval,
  PendingApproval,
  AdminDashboard,
  Attachment,
  AttachmentCategory,
  CalendarItem,
  Milestone,
  MilestoneDraft,
  MilestoneStatus,
  TaskResult,
  EmployeeDashboard,
  Task,
  TaskActivity,
  TaskInput,
  TaskLabel,
  TaskList,
  TaskPriority,
  TaskStatus,
  UserBrief,
} from "@/types";

/** v2.75: one person's day (Team today). */
export type TeamDay = {
  id: number; name: string; designation: string | null; today: number; overdue: number; in_review: number; done_today: number;
  tasks: { id: number; code: string; title: string; status: string; priority: string; due_date: string; overdue: boolean }[];
};

export interface TaskQuery {
  q?: string;
  status?: TaskStatus[];
  priority?: TaskPriority[];
  assignee_id?: number;
  department_id?: number;
  start_from?: string;
  start_to?: string;
  due_from?: string;
  due_to?: string;
  overdue?: boolean;
  include_archived?: boolean;
  added_by?: "admin" | "employee" | "assigned";
  /** Employee: tasks I assigned to others. */
  assigned_by_me?: boolean;
  /** v2.19 */
  label_id?: number;
  starred?: boolean;
  view?: "today" | "overdue" | "upcoming" | "in_review" | "done" | "cancel_requests"; // v2.75
  sort?: string;
  order?: "asc" | "desc";
  page?: number;
  page_size?: number;
}

function toQuery(params: TaskQuery): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => qs.append(key, String(v)));
    else qs.set(key, String(value));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

/** v2.68: how a recurring task repeats. Weekdays: 0 = Monday ... 6 = Sunday. */
export type RepeatInput = {
  freq: "daily" | "weekly" | "monthly" | "every_n";
  every_n?: number | null;
  weekdays?: number[];
  skip_weekdays?: number[];
  month_day?: number | null;
  start_date?: string | null;
  end_mode: "never" | "count" | "until";
  end_count?: number | null;
  end_date?: string | null;
};

export type TaskSeries = {
  id: number;
  title: string;
  label: string;
  status: "active" | "paused" | "stopped" | "finished";
  created_count: number;
  done_count: number;
  end_count: number | null;
  start_date: string;
  assignee_ids: number[];
  created_by: string | null;
  can_manage: boolean;
};

export const tasksService = {
  list: (params: TaskQuery = {}) => api<TaskList>(`/tasks${toQuery(params)}`),
  // v2.75
  viewCounts: (assignedByMe = false) => api<Record<string, number>>(`/tasks/view-counts${assignedByMe ? "?assigned_by_me=true" : ""}`),
  teamToday: () => api<TeamDay[]>("/tasks/team-today"),
  cancelRequest: (id: number, reason: string) => api<Task>(`/tasks/${id}/cancel-request`, { method: "POST", body: { reason } }),
  cancelDecision: (id: number, approve: boolean, reply?: string) =>
    api<Task>(`/tasks/${id}/cancel-decision`, { method: "POST", body: { approve, reply: reply || null } }),
  // v2.19: personal labels and stars
  labels: (everyone = false) => api<{ labels: TaskLabel[]; colors: string[] }>(`/task-labels${everyone ? "?everyone=true" : ""}`),
  createLabel: (name: string, color: string) => api<TaskLabel>("/task-labels", { method: "POST", body: { name, color } }),
  updateLabel: (id: number, name: string, color: string) => api<TaskLabel>(`/task-labels/${id}`, { method: "PUT", body: { name, color } }),
  deleteLabel: (id: number) => api<void>(`/task-labels/${id}`, { method: "DELETE" }),
  setMyLabels: (taskId: number, labelIds: number[]) =>
    api<{ labels: TaskLabel[] }>(`/tasks/${taskId}/my-labels`, { method: "PUT", body: { label_ids: labelIds } }),
  star: (taskId: number, starred: boolean) => api<{ starred: boolean }>(`/tasks/${taskId}/star`, { method: "PUT", body: { starred } }),
  get: (id: number) => api<Task>(`/tasks/${id}`),
  /** People the current user may assign tasks to (besides themselves). */
  assignable: () => api<UserBrief[]>("/tasks/assignable"),
  create: (input: TaskInput) => api<Task>("/tasks", { method: "POST", body: input }),
  // v2.68: recurring tasks
  createRecurring: (input: TaskInput & { repeat: RepeatInput }) =>
    api<{ series: TaskSeries; task_id: number | null }>("/tasks/recurring", { method: "POST", body: input }),
  recurring: () => api<TaskSeries[]>("/tasks/recurring"),
  recurringAction: (id: number, action: "pause" | "resume" | "stop") =>
    api<TaskSeries>(`/tasks/recurring/${id}/${action}`, { method: "POST" }),
  update: (id: number, input: Partial<TaskInput>) => api<Task>(`/tasks/${id}`, { method: "PATCH", body: input }),
  setStatus: (id: number, status: TaskStatus, note?: string) =>
    api<Task>(`/tasks/${id}/status`, { method: "POST", body: { status, note: note || null } }),
  setProgress: (id: number, progress: number, note?: string) =>
    api<Task>(`/tasks/${id}/progress`, { method: "POST", body: { progress, note: note || null } }),
  archive: (id: number) => api<Task>(`/tasks/${id}/archive`, { method: "POST" }),
  restore: (id: number) => api<Task>(`/tasks/${id}/restore`, { method: "POST" }),
  activity: (id: number) => api<TaskActivity[]>(`/tasks/${id}/activity`),
  switchToMilestoneProgress: (id: number) => api<Task>(`/tasks/${id}/progress/auto`, { method: "POST" }),

  // milestones
  milestones: (taskId: number) => api<Milestone[]>(`/tasks/${taskId}/milestones`),
  addMilestone: (taskId: number, m: MilestoneDraft) =>
    api<Milestone[]>(`/tasks/${taskId}/milestones`, { method: "POST", body: m }),
  updateMilestone: (
    taskId: number,
    id: number,
    changes: Partial<MilestoneDraft> & { status?: MilestoneStatus; remarks?: string | null },
  ) => api<Milestone[]>(`/tasks/${taskId}/milestones/${id}`, { method: "PATCH", body: changes }),
  deleteMilestone: (taskId: number, id: number) =>
    api<Milestone[]>(`/tasks/${taskId}/milestones/${id}`, { method: "DELETE" }),
  reorderMilestones: (taskId: number, ids: number[]) =>
    api<Milestone[]>(`/tasks/${taskId}/milestones/reorder`, { method: "POST", body: { ids } }),

  // result achieved
  result: (taskId: number) => api<TaskResult>(`/tasks/${taskId}/result`),
  saveResult: (taskId: number, r: Partial<TaskResult>) =>
    api<TaskResult>(`/tasks/${taskId}/result`, { method: "PUT", body: r }),

  // attachments
  attachments: (taskId: number) => api<Attachment[]>(`/tasks/${taskId}/attachments`),
  upload: (taskId: number, file: File, category: AttachmentCategory = "general") => {
    const form = new FormData();
    form.append("file", file);
    form.append("category", category);
    return apiUpload<Attachment>(`/tasks/${taskId}/attachments`, form);
  },
  deleteAttachment: (id: number) => api<void>(`/attachments/${id}`, { method: "DELETE" }),

  // calendar & activity log
  calendar: (start: string, end: string, assigneeId?: number) =>
    api<CalendarItem[]>(
      `/tasks/calendar?start=${start}&end=${end}${assigneeId ? `&assignee_id=${assigneeId}` : ""}`,
    ),
  activityFeed: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && qs.set(k, String(v)));
    return api<ActivityFeed>(`/activity?${qs.toString()}`);
  },

  // review workflow
  submit: (taskId: number, note?: string) =>
    api<Task>(`/tasks/${taskId}/submit`, { method: "POST", body: { note: note || null } }),
  review: (taskId: number, decision: "approved" | "revision_requested" | "rejected", note?: string) =>
    api<Task>(`/tasks/${taskId}/review`, { method: "POST", body: { decision, note: note || null } }),
  approvals: (taskId: number) => api<Approval[]>(`/tasks/${taskId}/approvals`),
  pendingApprovals: () => api<PendingApproval[]>("/approvals/pending"),

  adminDashboard: () => api<AdminDashboard>("/dashboard/admin"),
  myDashboard: () => api<EmployeeDashboard>("/dashboard/me"),
};
