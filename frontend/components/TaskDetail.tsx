"use client";

import { SeriesBanner } from "@/components/RepeatSection";
import { CancelRequestBox } from "@/components/CancelRequestBox";
import { Archive, ArrowLeft, CalendarDays, Gauge, Pencil, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { AttachmentsSection } from "@/components/AttachmentsSection";
import { Conversation } from "@/components/Conversation";
import { MilestonesSection } from "@/components/MilestonesSection";
import { ResultSection } from "@/components/ResultSection";
import { ApprovalHistory, ReviewButtons, ReviewDialog, SubmitDialog, type Decision } from "@/components/Review";
import { OverdueBadge, PriorityBadge, ProgressBar, StatusBadge } from "@/components/TaskBits";
import { useAuth } from "@/components/AuthProvider";
import { TaskFormModal } from "@/components/TaskFormModal";
import { Alert, Avatar, Button, Card, Modal, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  ADMIN_TARGETS,
  describeActivity,
  dueLabel,
  EMPLOYEE_NEXT,
  formatDate,
  isDone,
  STATUS_META,
} from "@/lib/taskMeta";
import { tasksService } from "@/services/tasks";
import type { Approval, Task, TaskActivity, TaskStatus } from "@/types";

function Section({ title, children, phase }: { title: string; children?: ReactNode; phase?: number }) {
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
        {phase && <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500">Phase {phase}</span>}
      </div>
      <div className="mt-2 text-sm text-slate-700">{children}</div>
    </Card>
  );
}

function TextBlock({ text, empty }: { text: string | null; empty: string }) {
  if (!text) return <p className="text-slate-400">{empty}</p>;
  return <p className="whitespace-pre-wrap leading-relaxed">{text}</p>;
}

export function TaskDetail({ taskId, role }: { taskId: number; role: "admin" | "employee" }) {
  const isAdmin = role === "admin";
  const { user } = useAuth();
  const [task, setTask] = useState<Task | null>(null);
  const [activity, setActivity] = useState<TaskActivity[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [statusTarget, setStatusTarget] = useState<TaskStatus | null>(null);
  const [progressOpen, setProgressOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [reviewing, setReviewing] = useState<Decision | null>(null);
  const [progressValue, setProgressValue] = useState(0);

  const loadActivity = useCallback(() => {
    tasksService.activity(taskId).then(setActivity).catch(() => undefined);
    tasksService.approvals(taskId).then(setApprovals).catch(() => undefined);
  }, [taskId]);

  useEffect(() => {
    setLoading(true);
    tasksService
      .get(taskId)
      .then((t) => {
        setTask(t);
        setError(null);
      })
      .catch((e) => setError(errorMessage(e)))
      .finally(() => setLoading(false));
    loadActivity();
  }, [taskId, loadActivity]);

  // Links like /employee/tasks/5#conversation open straight at the chat.
  useEffect(() => {
    if (!loading && typeof window !== "undefined" && window.location.hash === "#conversation") {
      setTimeout(() => document.getElementById("conversation")?.scrollIntoView({ behavior: "smooth" }), 300);
    }
  }, [loading]);

  function applyUpdate(t: Task) {
    setTask(t);
    loadActivity();
  }

  /** Refresh the task (progress, updated time) and its activity after a section changed. */
  const refreshTask = useCallback(() => {
    tasksService.get(taskId).then(setTask).catch(() => undefined);
    loadActivity();
  }, [taskId, loadActivity]);

  async function run(fn: () => Promise<Task>) {
    setBusy(true);
    setActionError(null);
    try {
      applyUpdate(await fn());
      setStatusTarget(null);
      setProgressOpen(false);
      setNote("");
    } catch (e) {
      setActionError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <Spinner />;
  if (error || !task) {
    return (
      <>
        <Alert>{error ?? "Task not found."}</Alert>
        <Link href={isAdmin ? "/admin/tasks" : "/employee/tasks"} className="mt-4 inline-block text-sm text-navy-700 underline">
          Back to tasks
        </Link>
      </>
    );
  }

  const done = isDone(task.status);
  const archived = !!task.archived_at;
  const underReview = task.status === "under_review";
  // An employee who added this task themselves may edit it until it is submitted or closed.
  const isOwner = !isAdmin && !!user && task.created_by?.id === user.id && task.created_by.role === "employee";
  const ownerCanEdit = isOwner && !archived && !["under_review", "completed", "cancelled"].includes(task.status);
  // Tasks an employee assigned to others: they edit, cancel, follow, and give the first approval.
  const isAssigner = !isAdmin && !!user && task.assigner?.id === user.id;
  // v2.75: only Lallan Sir / Satish Sir (Management) cancel tasks they gave directly; others ask the Boss
  const isManager = !!user && (user.work_roles ?? []).includes("management");
  const iAmAssignee = !!user && task.assignees.some((a) => a.user.id === user.id);
  const canSubmit = !isAdmin && iAmAssignee && !archived && (task.status === "in_progress" || task.status === "revision_required");
  const lastDecision = approvals.find((a) => a.decision !== "pending");
  const pendingSubmission = approvals.find((a) => a.decision === "pending");
  const waitingForAssigner = pendingSubmission?.review_stage === "assigner";
  const assignerName = pendingSubmission?.assigner?.full_name ?? task.assigner?.full_name ?? "the assigner";
  const iReviewNow = underReview && !archived && (isAdmin || (isAssigner && waitingForAssigner && pendingSubmission?.assigner?.id === user?.id));
  const nextStatuses: TaskStatus[] = archived || underReview
    ? []
    : isAdmin
      ? ADMIN_TARGETS.filter((s) => s !== task.status)
      : [
          ...(iAmAssignee ? EMPLOYEE_NEXT[task.status] ?? [] : []),
          ...(isAssigner && !done && isManager ? (["cancelled"] as TaskStatus[]) : []),
        ];
  const followsMilestones = task.milestones_total > 0 && task.progress_mode === "auto";
  const canUpdateProgress =
    !archived && !done && (isAdmin || (task.status !== "under_review" && !followsMilestones));
  const due = dueLabel(task.due_date, done);

  return (
    <>
      <Link
        href={isAdmin ? "/admin/tasks" : "/employee/tasks"}
        className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-700"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden /> {isAdmin ? "All Tasks" : "My Tasks"}
      </Link>

      {archived && (
        <div className="mb-4">
          <Alert tone="amber">This task is archived. It is hidden from lists and cannot be changed until restored.</Alert>
        </div>
      )}
      {actionError && (
        <div className="mb-4">
          <Alert>{actionError}</Alert>
        </div>
      )}
      <CancelRequestBox task={task} isAdmin={isAdmin} canAsk={!isAdmin && !archived && !done && !underReview
        && !task.cancel_requested_at && (iAmAssignee || task.created_by?.id === user?.id) && !(isAssigner && isManager)}
        onDone={applyUpdate} />
      {task.series_id && task.series_label && (
        <div className="mb-4">
          <SeriesBanner seriesId={task.series_id} label={task.series_label} status={task.series_status ?? "active"} occurrence={task.occurrence_no} />
        </div>
      )}

      {/* Header */}
      <Card className="p-5 sm:p-6">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <div className="font-mono text-xs text-slate-500">{task.task_code}</div>
            <h1 className="mt-1 text-xl font-semibold tracking-tight text-slate-900 sm:text-2xl">{task.title}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <StatusBadge status={task.status} />
              <PriorityBadge priority={task.priority} />
              {task.is_overdue && <OverdueBadge />}
              {task.assigner && (
                <span className="inline-flex items-center rounded-full bg-violet-50 px-2 py-0.5 text-xs font-medium text-violet-700 ring-1 ring-inset ring-violet-200">
                  {isAssigner ? "Assigned by you" : `Assigned by ${task.assigner.full_name}`}
                </span>
              )}
              {task.created_by?.role === "employee" && !task.assigner && (
                <span className="inline-flex items-center rounded-full bg-sky-50 px-2 py-0.5 text-xs font-medium text-sky-700 ring-1 ring-inset ring-sky-200">
                  {isOwner ? "Added by you" : `Self-added by ${task.created_by.full_name}`}
                </span>
              )}
              {due && !task.is_overdue && <span className="text-xs text-slate-500">{due}</span>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {(isAdmin ? !archived : ownerCanEdit) && (
              <Button variant="secondary" onClick={() => setEditing(true)}>
                <Pencil className="h-4 w-4" aria-hidden /> Edit
              </Button>
            )}
            {isAdmin &&
              (archived ? (
                <Button variant="secondary" loading={busy} onClick={() => void run(() => tasksService.restore(task.id))}>
                  <RotateCcw className="h-4 w-4" aria-hidden /> Restore
                </Button>
              ) : (
                <Button variant="ghost" loading={busy} onClick={() => void run(() => tasksService.archive(task.id))}>
                  <Archive className="h-4 w-4" aria-hidden /> Archive
                </Button>
              ))}
          </div>
        </div>

        {nextStatuses.length > 0 && (
          <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
            <span className="text-sm text-slate-500">Move to:</span>
            {nextStatuses.map((s) => (
              <Button key={s} variant={s === "completed" ? "primary" : "secondary"} onClick={() => setStatusTarget(s)}>
                {STATUS_META[s].label}
              </Button>
            ))}
          </div>
        )}
        {canSubmit && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-navy-50 px-4 py-3">
            <p className="text-sm text-navy-800">
              {task.assigner && task.assigner.id !== user?.id
                ? `Finished? Submit it. ${task.assigner.full_name} approves it first, then the Boss gives the final approval.`
                : "Finished? Submit it so the boss can review and approve it."}
            </p>
            <Button onClick={() => setSubmitting(true)}>Submit for review</Button>
          </div>
        )}
        {iReviewNow && (
          <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3">
            {pendingSubmission?.assigner && (
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-amber-800">
                {waitingForAssigner
                  ? isAdmin
                    ? `Step 1 of 2 — waiting for ${assignerName}'s approval`
                    : "Step 1 of 2 — your approval, then the Boss's"
                  : `Step 2 of 2 — ${assignerName} approved${pendingSubmission.assigner_approved_at ? ` on ${formatDateTime(pendingSubmission.assigner_approved_at)}` : ""}`}
              </p>
            )}
            {!waitingForAssigner && pendingSubmission?.assigner_note && (
              <p className="mb-1 text-sm text-amber-900/80">{assignerName}: “{pendingSubmission.assigner_note}”</p>
            )}
            <p className="text-sm text-amber-900">
              <strong>{isAdmin && waitingForAssigner ? `Waiting for ${assignerName}. You can still decide now.` : "Waiting for your review."}</strong>
              {pendingSubmission && (
                <>
                  {" "}
                  Submitted by {pendingSubmission.submitted_by.full_name} on {formatDateTime(pendingSubmission.submitted_at)}.
                </>
              )}
            </p>
            {pendingSubmission?.submission_note && (
              <p className="mt-1 whitespace-pre-wrap text-sm text-amber-900/80">“{pendingSubmission.submission_note}”</p>
            )}
            <div className="mt-3">
              <ReviewButtons
                onPick={setReviewing}
                approveLabel={isAdmin && waitingForAssigner ? `Approve now (skip ${assignerName})` : !isAdmin ? "Approve → send to Boss" : undefined}
              />
            </div>
          </div>
        )}
        {underReview && !isAdmin && !iReviewNow && (
          <p className="mt-4 rounded-lg bg-navy-50 px-4 py-3 text-sm text-navy-800">
            {waitingForAssigner
              ? `Submitted — waiting for ${assignerName}'s approval, then the Boss's final approval.`
              : pendingSubmission?.assigner
                ? `${assignerName} approved it. Waiting for the Boss's final approval.`
                : "Submitted for review — waiting for the boss. You will be notified of the decision."}
          </p>
        )}
        {!isAdmin && lastDecision && (task.status === "revision_required" || (task.status === "in_progress" && lastDecision.decision === "rejected")) && (
          <div className="mt-4">
            <Alert tone={lastDecision.decision === "rejected" ? "red" : "amber"}>
              <strong>{lastDecision.decision === "rejected" ? "Submission rejected" : "Revision requested"}</strong>
              {lastDecision.reviewer ? ` by ${lastDecision.reviewer.full_name}` : ""}: {lastDecision.review_note}
            </Alert>
          </div>
        )}
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Section title="Description">
            <TextBlock text={task.description} empty="No description." />
          </Section>
          <Section title="Expected result">
            <TextBlock text={task.expected_result} empty="No expected result set." />
          </Section>
          <Section title="Instructions">
            <TextBlock text={task.instructions} empty="No instructions." />
          </Section>
          {task.additional_notes && (
            <Section title="Additional notes">
              <TextBlock text={task.additional_notes} empty="" />
            </Section>
          )}
          <MilestonesSection
            key={`ms-${task.status}`}
            task={task}
            isAdmin={isAdmin}
            canManage={isAdmin || ownerCanEdit}
            onChanged={refreshTask}
          />
          <ResultSection task={task} isAdmin={isAdmin} onChanged={refreshTask} />
          <AttachmentsSection task={task} isAdmin={isAdmin} onChanged={refreshTask} />
          <ApprovalHistory items={approvals} />
          <Conversation task={task} isAdmin={isAdmin} />
        </div>

        <div className="space-y-6">
          <Section title="Progress">
            <ProgressBar value={task.progress} />
            <p className="mt-2 text-xs text-slate-500">
              {task.progress_mode === "manual"
                ? task.milestones_total > 0
                  ? "Manual override (milestones are not used)"
                  : "Set manually"
                : task.milestones_total > 0
                  ? `${task.milestones_completed} of ${task.milestones_total} milestones complete`
                  : "No milestones yet — can be set manually"}
            </p>
            {isAdmin && !archived && task.progress_mode === "manual" && task.milestones_total > 0 && (
              <Button
                variant="ghost"
                className="mt-2 w-full"
                loading={busy}
                onClick={() => void run(() => tasksService.switchToMilestoneProgress(task.id))}
              >
                Use milestones again
              </Button>
            )}
            {canUpdateProgress && (
              <Button
                variant="secondary"
                className="mt-3 w-full"
                onClick={() => {
                  setProgressValue(task.progress);
                  setProgressOpen(true);
                }}
              >
                <Gauge className="h-4 w-4" aria-hidden /> {isAdmin && followsMilestones ? "Override progress" : "Update progress"}
              </Button>
            )}
          </Section>

          <Section title="Assigned to">
            <ul className="space-y-3">
              {task.assignees.map((a) => (
                <li key={a.user.id} className="flex items-center gap-3">
                  <Avatar name={a.user.full_name} color={a.user.avatar_color} size="sm" />
                  <div className="min-w-0">
                    {isAdmin ? (
                      <Link href={`/admin/team/${a.user.slug}`} className="block truncate font-medium text-slate-900 hover:underline">
                        {a.user.full_name}
                      </Link>
                    ) : (
                      <span className="block truncate font-medium text-slate-900">{a.user.full_name}</span>
                    )}
                    <span className="block truncate text-xs text-slate-500">{a.user.designation ?? "—"}</span>
                  </div>
                </li>
              ))}
            </ul>
          </Section>

          <Section title="Timeline">
            <dl className="space-y-2">
              <Row label="Start date" value={formatDate(task.start_date)} />
              <Row label="Due date" value={formatDate(task.due_date)} danger={task.is_overdue} />
              <Row label="Completed" value={task.completed_at ? formatDateTime(task.completed_at) : "—"} />
            </dl>
          </Section>

          <Section title="Details">
            <dl className="space-y-2">
              <Row label="Department" value={task.department?.name ?? "—"} />
              <Row label="Created by" value={task.created_by.full_name} />
              <Row label="Created" value={formatDateTime(task.created_at)} />
              <Row label="Last updated" value={formatDateTime(task.updated_at)} />
            </dl>
          </Section>

          <Section title="Activity">
            {activity.length === 0 ? (
              <p className="text-slate-400">No activity yet.</p>
            ) : (
              <ol className="relative space-y-4 border-l border-slate-200 pl-4">
                {[...activity].reverse().map((a) => (
                  <li key={a.id} className="relative">
                    <span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-navy-400" aria-hidden />
                    <p className="text-sm">
                      <span className="font-medium text-slate-900">{a.actor?.full_name ?? "System"}</span>{" "}
                      <span className="text-slate-600">{describeActivity(a.action, a.details)}</span>
                    </p>
                    {typeof a.details.note === "string" && a.details.note && (
                      <p className="mt-0.5 rounded bg-slate-50 px-2 py-1 text-xs italic text-slate-600">“{a.details.note}”</p>
                    )}
                    <time className="text-xs text-slate-400">{formatDateTime(a.created_at)}</time>
                  </li>
                ))}
              </ol>
            )}
          </Section>
        </div>
      </div>

      {submitting && (
        <SubmitDialog
          task={task}
          onClose={() => setSubmitting(false)}
          onDone={(t) => {
            setSubmitting(false);
            applyUpdate(t);
          }}
        />
      )}
      {reviewing && (
        <ReviewDialog
          taskId={task.id}
          taskCode={task.task_code}
          decision={reviewing}
          step={pendingSubmission?.assigner ? (isAdmin ? (waitingForAssigner ? "boss_early" : "boss") : "assigner") : undefined}
          onClose={() => setReviewing(null)}
          onDone={(t) => {
            setReviewing(null);
            applyUpdate(t);
          }}
        />
      )}

      {editing && (
        <TaskFormModal
          task={task}
          selfUserId={isAdmin ? undefined : user?.id}
          assignMode={isAssigner}
          onClose={() => setEditing(false)}
          onSaved={(t) => {
            setEditing(false);
            applyUpdate(t);
          }}
        />
      )}

      <Modal
        open={!!statusTarget}
        title={statusTarget ? `Move to ${STATUS_META[statusTarget].label}?` : ""}
        onClose={() => setStatusTarget(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setStatusTarget(null)}>
              Cancel
            </Button>
            <Button
              loading={busy}
              variant={statusTarget === "cancelled" ? "danger" : "primary"}
              onClick={() => statusTarget && void run(() => tasksService.setStatus(task.id, statusTarget, note))}
            >
              Confirm
            </Button>
          </>
        }
      >
        <TextAreaField
          label="Remark (optional)"
          name="status_note"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={isAdmin ? "Reason or instructions for the team" : "What changed? e.g. Waiting for client creatives"}
          maxLength={2000}
        />
      </Modal>

      <Modal
        open={progressOpen}
        title="Update progress"
        onClose={() => setProgressOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setProgressOpen(false)}>
              Cancel
            </Button>
            <Button loading={busy} onClick={() => void run(() => tasksService.setProgress(task.id, progressValue, note))}>
              Save {progressValue}%
            </Button>
          </>
        }
      >
        <div className="flex items-center gap-4">
          <input
            type="range"
            min={0}
            max={100}
            step={5}
            value={progressValue}
            onChange={(e) => setProgressValue(Number(e.target.value))}
            className="flex-1 accent-navy-700"
            aria-label="Progress percent"
          />
          <span className="w-12 text-right text-lg font-semibold tabular-nums text-slate-900">{progressValue}%</span>
        </div>
        <TextAreaField
          className="mt-4"
          label="Progress remark (optional)"
          name="progress_note"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="e.g. Campaign set up, testing tomorrow"
          maxLength={2000}
        />
        <p className="mt-2 flex items-center gap-1 text-xs text-slate-500">
          <CalendarDays className="h-3.5 w-3.5" aria-hidden /> Recorded in the task’s activity history.
        </p>
      </Modal>
    </>
  );
}

function Row({ label, value, danger }: { label: string; value: string; danger?: boolean }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-slate-500">{label}</dt>
      <dd className={danger ? "font-medium text-red-600" : "text-right text-slate-900"}>{value}</dd>
    </div>
  );
}
