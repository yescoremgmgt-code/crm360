const dateTimeFmt = new Intl.DateTimeFormat("en-IN", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dateTimeFmt.format(new Date(iso));
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "Never";
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "Just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} hr ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days} day${days === 1 ? "" : "s"} ago`;
  return formatDateTime(iso);
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

const ACTION_LABELS: Record<string, string> = {
  "auth.login": "Logged in",
  "auth.logout": "Logged out",
  "auth.login_failed": "Failed login attempt",
  "auth.sessions_revoked": "Signed out other devices",
  "department.created": "Created department",
  "department.updated": "Updated department",
  "system.backup": "Ran a backup",
  "claude.enabled": "Switched on the Claude connection",
  "claude.disabled": "Switched off the Claude connection",
  "claude.connected": "Connected Claude",
  "claude.disconnected": "Disconnected Claude",
  "claude.connect_denied": "Tried to connect Claude (refused: not the Boss)",
  "claude.task_created": "Created a task through Claude",
  "user.created": "Account created",
  "user.updated": "Profile details changed",
  "user.password_reset": "Password reset by admin",
  "user.password_changed": "Password changed",
  "user.activated": "Account activated",
  "user.deactivated": "Account deactivated",
  "task.created": "Created a task",
  "task.updated": "Edited task details",
  "task.assignees_changed": "Changed task assignees",
  "task.status_changed": "Changed a task status",
  "task.progress_updated": "Updated task progress",
  "task.archived": "Archived a task",
  "task.restored": "Restored a task",
  "message.sent": "Sent a message",
  "announcement.created": "Posted an announcement",
  "announcement.updated": "Edited an announcement",
  "announcement.deleted": "Removed an announcement",
  "task.overdue": "Task became overdue",
  "message.edited": "Edited a message",
  "message.deleted": "Deleted a message",
  "task.submitted": "Submitted a task for review",
  "task.approved": "Approved a task",
  "task.assigner_approved": "Approved a task they assigned (first approval)",
  "user.assign_permission_changed": "Changed who an employee can assign tasks to",
  "settings.voice_tasks": "Switched Speak a task on or off",
  "lead_report.submitted": "Submitted the daily lead report",
  "lead_report.updated": "Corrected a daily lead report",
  "lead_report.unlocked": "Unlocked a daily lead report for correction",
  "lead_report.screenshot": "Added a screenshot to a lead report",
  "lead_report.settings": "Changed lead report settings",
  "lead_report.imported": "Added past lead records (import)",
  "task.revision_requested": "Requested a revision",
  "task.rejected": "Rejected a submission",
  "task.progress_auto": "Switched task progress to milestones",
  "task.result_updated": "Updated a task result",
  "milestone.created": "Added a milestone",
  "milestone.updated": "Updated a milestone",
  "milestone.deleted": "Removed a milestone",
  "milestone.reordered": "Reordered milestones",
  "attachment.uploaded": "Uploaded a file",
  "attachment.deleted": "Removed a file",
};

export function actionLabel(action: string): string {
  return ACTION_LABELS[action] ?? action;
}
