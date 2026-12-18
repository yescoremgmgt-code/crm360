export type Role = "admin" | "employee";

export interface Department {
  id: number;
  name: string;
  code: string;
  description: string | null;
}

export interface User {
  id: number;
  username: string;
  full_name: string;
  slug: string;
  email: string | null;
  phone: string | null;
  role: Role;
  designation: string | null;
  department: Department | null;
  is_active: boolean;
  must_change_password: boolean;
  avatar_color: string | null;
  work_roles: string[];
  /** Who this employee may assign tasks to (set by the Boss). */
  assign_scope?: "none" | "selected" | "everyone";
  /** v2.17: switched on by the Boss */
  drive_enabled?: boolean;
  vault_enabled?: boolean;
  drive_quota_mb?: number;
  ads_enabled?: boolean;
  marketing_enabled?: boolean; // v2.39
  last_login_at: string | null;
  last_activity_at: string | null;
  created_at: string;
}

export interface LoginResponse {
  user: User;
  must_change_password: boolean;
}

export interface UserWithTempPassword {
  user: User;
  temporary_password: string;
}

export interface ActivityEntry {
  id: number;
  task_id: number | null;
  actor_id: number | null;
  action: string;
  entity_type: string;
  entity_id: number | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface EmployeeInput {
  full_name: string;
  username: string;
  email?: string | null;
  phone?: string | null;
  designation?: string | null;
  department_id?: number | null;
  temporary_password?: string | null;
  work_roles?: string[];
}

// ---------------------------------------------------------------- tasks (Phase 2)

export type TaskStatus =
  | "not_started"
  | "in_progress"
  | "on_hold"
  | "under_review"
  | "revision_required"
  | "completed"
  | "cancelled";

export type TaskPriority = "low" | "medium" | "high" | "critical";

export interface UserBrief {
  id: number;
  full_name: string;
  slug: string;
  designation: string | null;
  avatar_color: string | null;
  role: Role;
}

export interface Task {
  id: number;
  task_code: string;
  title: string;
  description: string | null;
  department: { id: number; name: string } | null;
  priority: TaskPriority;
  status: TaskStatus;
  start_date: string | null;
  due_date: string | null;
  expected_result: string | null;
  instructions: string | null;
  additional_notes: string | null;
  progress: number;
  progress_mode: "auto" | "manual";
  is_overdue: boolean;
  assignees: { user: UserBrief; access_role: string; assigned_at: string }[];
  created_by: UserBrief;
  /** The employee who assigned this task (null for Boss tasks and self-added tasks). */
  assigner?: UserBrief | null;
  created_at: string;
  updated_at: string;
  submitted_at: string | null;
  completed_at: string | null;
  /** v2.68: part of a recurring task */
  series_id?: number | null;
  series_label?: string | null;
  /** v2.75: an employee asked the Boss to cancel this task */
  cancel_requested_at?: string | null;
  cancel_requested_by?: string | null;
  cancel_reason?: string | null;
  series_status?: string | null;
  occurrence_no?: number | null;
  archived_at: string | null;
  milestones_total: number;
  milestones_completed: number;
}

/** v2.19: a person's own task label. */
export interface TaskLabel { id: number; name: string; color: string; owner_id: number; owner_name?: string; tasks?: number }

export interface TaskList {
  items: Task[];
  total: number;
  page: number;
  page_size: number;
  /** v2.19: my labels per task id, my starred task ids, and (Boss only) other people's labels */
  labels?: Record<string, TaskLabel[]>;
  starred?: number[];
  team_labels?: Record<string, TaskLabel[]>;
}

export interface TaskInput {
  title: string;
  description: string | null;
  assignee_ids: number[];
  department_id: number | null;
  priority: TaskPriority;
  start_date: string | null;
  due_date: string | null;
  expected_result: string | null;
  instructions: string | null;
  additional_notes: string | null;
  milestones?: MilestoneDraft[];
  /** "voice" when the task was spoken (recorded in the Activity Logs). */
  source?: "voice";
}

export interface TaskActivity {
  id: number;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
  actor: UserBrief | null;
}

export interface TaskCounts {
  total: number;
  pending: number;
  in_progress: number;
  completed: number;
  overdue: number;
  under_review: number;
  on_hold: number;
  revision_required: number;
  not_started: number;
  cancelled: number;
}

export interface EmployeeStats {
  user: UserBrief;
  is_active: boolean;
  last_activity_at: string | null;
  counts: TaskCounts;
  completion_percent: number;
}

export interface AdminDashboard {
  total_employees: number;
  counts: TaskCounts;
  awaiting_boss_response: number | null;
  team: EmployeeStats[];
}

export interface TaskSummary {
  id: number;
  task_code: string;
  title: string;
  priority: TaskPriority;
  status: TaskStatus;
  due_date: string | null;
  is_overdue: boolean;
}

export interface EmployeeDashboard {
  counts: TaskCounts;
  due_today: number;
  due_this_week: number;
  upcoming: TaskSummary[];
  overdue: TaskSummary[];
  today: string;
  recent_messages: RecentMessage[];
}

// ---------------------------------------------------------------- Phase 3

export type MilestoneStatus = "pending" | "in_progress" | "completed" | "skipped";

export interface Milestone {
  id: number;
  position: number;
  title: string;
  description: string | null;
  assignee: UserBrief | null;
  status: MilestoneStatus;
  target_date: string | null;
  completed_at: string | null;
  remarks: string | null;
  updated_at: string;
}

export interface MilestoneDraft {
  title: string;
  description?: string | null;
  assignee_id?: number | null;
  target_date?: string | null;
}

export interface TaskResult {
  actual_result: string | null;
  quantitative_result: string | null;
  achievement_summary: string | null;
  challenges_faced: string | null;
  final_remarks: string | null;
  updated_at: string | null;
  updated_by: UserBrief | null;
}

export type AttachmentCategory = "general" | "result" | "message";

export interface Attachment {
  id: number;
  task_id: number;
  category: AttachmentCategory;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  uploaded_by: UserBrief;
  created_at: string;
  download_url: string;
}

export interface CalendarItem {
  id: number;
  task_code: string;
  title: string;
  status: TaskStatus;
  priority: TaskPriority;
  start_date: string | null;
  due_date: string | null;
  is_overdue: boolean;
  assignees: string[];
}

export interface ActivityFeedItem {
  id: number;
  action: string;
  entity_type: string;
  entity_id: number | null;
  details: Record<string, unknown>;
  created_at: string;
  ip_address: string | null;
  actor: UserBrief | null;
  task: { id: number; task_code: string; title: string } | null;
}

export interface ActivityFeed {
  items: ActivityFeedItem[];
  total: number;
  page: number;
  page_size: number;
}

// ---------------------------------------------------------------- Phase 4

export type ApprovalDecision = "pending" | "approved" | "revision_requested" | "rejected";

export interface Approval {
  id: number;
  submitted_by: UserBrief;
  submitted_at: string;
  submission_note: string | null;
  decision: ApprovalDecision;
  reviewer: UserBrief | null;
  review_note: string | null;
  reviewed_at: string | null;
  review_stage?: "assigner" | "boss";
  assigner?: UserBrief | null;
  assigner_approved_at?: string | null;
  assigner_note?: string | null;
  boss_override?: boolean;
}

export interface PendingApproval {
  approval_id: number;
  task_id: number;
  task_code: string;
  title: string;
  priority: TaskPriority;
  due_date: string | null;
  is_overdue: boolean;
  progress: number;
  milestones_total: number;
  milestones_completed: number;
  has_result: boolean;
  attachments: number;
  submitted_by: UserBrief;
  submitted_at: string;
  submission_note: string | null;
  previous_submissions: number;
  review_stage?: "assigner" | "boss";
  assigner?: UserBrief | null;
  assigner_approved_at?: string | null;
  assigner_note?: string | null;
}

// ---------------------------------------------------------------- Phase 5

export interface Message {
  id: number;
  task_id: number;
  author: UserBrief;
  parent: { id: number; author_name: string; snippet: string | null } | null;
  body: string | null;
  created_at: string;
  edited_at: string | null;
  deleted_at: string | null;
  attachments: Attachment[];
  drive_files?: DriveShare[]; // v2.21
}

/** v2.21: a My Drive file shared in a chat message */
export interface DriveShare {
  id: number; name: string; content_type: string; size_bytes: number; available: boolean; playable: boolean; shared_by?: string | null;
}

export interface ReadState {
  user: UserBrief;
  last_read_comment_id: number | null;
  read_at: string;
}

export interface Thread {
  items: Message[];
  has_more: boolean;
  reads: ReadState[];
}

export interface SearchHit {
  id: number;
  author: UserBrief;
  snippet: string;
  created_at: string;
}

export interface Revision {
  action: "edit" | "delete";
  previous_body: string;
  changed_by: UserBrief;
  changed_at: string;
}

export interface ConversationSummary {
  task_id: number;
  task_code: string;
  title: string;
  status: TaskStatus;
  last_message_id: number;
  last_message_at: string;
  last_author: UserBrief;
  last_snippet: string | null;
  message_count: number;
  unread: number;
  awaiting_admin_reply: boolean;
  assignees: string[];
}

export interface RecentMessage {
  id: number;
  task_id: number;
  task_code: string;
  title: string;
  author: UserBrief;
  snippet: string | null;
  created_at: string;
}

// ---------------------------------------------------------------- Phase 6

export interface AppNotification {
  id: number;
  type: string;
  title: string;
  body: string | null;
  task_id: number | null;
  link: string | null;
  actor: UserBrief | null;
  is_read: boolean;
  created_at: string;
}

export interface NotificationPage {
  items: AppNotification[];
  total: number;
  unread: number;
  page: number;
  page_size: number;
}

export interface Announcement {
  id: number;
  title: string;
  body: string;
  is_pinned: boolean;
  published_at: string;
  expires_at: string | null;
  created_by: UserBrief;
  is_active: boolean;
}

// ---------------------------------------------------------------- Phase 7

export interface TaskBrief {
  id: number;
  task_code: string;
  title: string;
  status: TaskStatus;
  priority: TaskPriority;
  due_date: string | null;
  is_overdue: boolean;
  days_overdue: number;
  progress: number;
  assignees: string[];
  updated_at: string;
  completed_at: string | null;
}

export interface Workload {
  user: UserBrief;
  is_active: boolean;
  open: number;
  in_progress: number;
  pending: number;
  under_review: number;
  overdue: number;
  due_7_days: number;
  urgent: number;
  high_workload: boolean;
  last_activity_at: string | null;
}

export interface CommandCenter {
  today: string;
  stale_days: number;
  workloads: Workload[];
  high_workload: Workload[];
  overdue: TaskBrief[];
  due_today: TaskBrief[];
  due_7_days: TaskBrief[];
  stale: TaskBrief[];
  waiting_approval: PendingApproval[];
  awaiting_reply: ConversationSummary[];
  recently_completed: TaskBrief[];
}

export interface PerfStats {
  assigned: number;
  completed: number;
  on_time: number;
  on_time_percent: number | null;
  avg_completion_days: number | null;
  open_now: number;
  overdue_now: number;
}

export interface Report {
  start: string;
  end: string;
  generated_at: string;
  trend_granularity: "day" | "week";
  totals: PerfStats;
  employees: (PerfStats & { user_id: number; name: string; designation: string | null })[];
  departments: (PerfStats & { department_id: number | null; name: string })[];
  status_breakdown: { status: TaskStatus; count: number }[];
  overdue: TaskBrief[];
  trend: { period: string; assigned: number; completed: number }[];
  expected_vs_achieved: {
    id: number;
    task_code: string;
    title: string;
    assignees: string[];
    completed_on: string;
    on_time: boolean | null;
    expected_result: string | null;
    actual_result: string | null;
    quantitative_result: string | null;
  }[];
  workload: { user_id: number; name: string; open: number; critical: number; high: number; medium: number; low: number }[];
}
