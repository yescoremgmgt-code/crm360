"use client";

import { AlertTriangle, CheckCircle2, RotateCcw, Send, XCircle } from "lucide-react";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { Alert, Avatar, Badge, Button, Card, cx, Modal, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime, timeAgo } from "@/lib/format";
import { tasksService } from "@/services/tasks";
import type { Approval, ApprovalDecision, Task } from "@/types";

export type Decision = "approved" | "revision_requested" | "rejected";

export const DECISION_META: Record<ApprovalDecision, { label: string; tone: "green" | "amber" | "red" | "navy" }> = {
  pending: { label: "Waiting for review", tone: "navy" },
  approved: { label: "Approved", tone: "green" },
  revision_requested: { label: "Revision requested", tone: "amber" },
  rejected: { label: "Rejected", tone: "red" },
};

// ----------------------------------------------------------------------------- submit (employee)

export function SubmitDialog({ task, onClose, onDone }: { task: Task; onClose: () => void; onDone: (t: Task) => void }) {
  const { user: me } = useAuth();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hasResult, setHasResult] = useState<boolean | null>(null);
  const [files, setFiles] = useState<number | null>(null);

  useEffect(() => {
    tasksService
      .result(task.id)
      .then((r) => setHasResult(!!(r.actual_result || r.quantitative_result || r.achievement_summary)))
      .catch(() => setHasResult(null));
    tasksService.attachments(task.id).then((a) => setFiles(a.length)).catch(() => setFiles(null));
  }, [task.id]);

  const openMilestones = task.milestones_total - task.milestones_completed;
  const warnings: string[] = [];
  if (openMilestones > 0) warnings.push(`${openMilestones} milestone${openMilestones === 1 ? " is" : "s are"} not marked completed`);
  if (hasResult === false) warnings.push("the Result Achieved section is empty");
  if (files === 0) warnings.push("no supporting files are attached");

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      onDone(await tasksService.submit(task.id, note.trim()));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={`Submit ${task.task_code} for review`}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} onClick={() => void submit()}>
            <Send className="h-4 w-4" aria-hidden /> Submit for review
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <p className="text-sm text-slate-600">
          {task.assigner && task.assigner.id !== me?.id
            ? `${task.assigner.full_name} approves it first, then the Boss gives the final approval. Either can ask for changes.`
            : "The boss will be notified and can approve the task or ask for changes."}{" "}
          While it is under review you cannot change its milestones or result.
        </p>
        {warnings.length > 0 && (
          <Alert tone="amber">
            <div className="flex gap-2">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <div>
                Before you submit, note that {warnings.join(", and ")}. You can still submit if that is intended.
              </div>
            </div>
          </Alert>
        )}
        <TextAreaField
          label="Message for the boss (optional)"
          name="submit_note"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="e.g. Campaign live, 212 leads generated. Testing report attached."
          rows={3}
          maxLength={5000}
        />
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- review (admin)

const DECISIONS: { value: Decision; label: string; help: string; icon: typeof CheckCircle2; variant: "primary" | "secondary" | "danger" }[] = [
  { value: "approved", label: "Approve", help: "Marks the task officially completed.", icon: CheckCircle2, variant: "primary" },
  { value: "revision_requested", label: "Request revision", help: "Sends it back with changes to make; the employee resubmits.", icon: RotateCcw, variant: "secondary" },
  { value: "rejected", label: "Reject", help: "Turns this submission down; the task goes back to In Progress.", icon: XCircle, variant: "danger" },
];

/** Two-step tasks: "assigner" = first approval by the employee who assigned it; "boss" = final approval;
 *  "boss_early" = the Boss deciding before the assigner has. */
export type ReviewStep = "assigner" | "boss" | "boss_early";

export function ReviewDialog({
  taskId,
  taskCode,
  decision,
  step,
  onClose,
  onDone,
}: {
  taskId: number;
  taskCode: string;
  decision: Decision;
  step?: ReviewStep;
  onClose: () => void;
  onDone: (t: Task) => void;
}) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const base = DECISIONS.find((d) => d.value === decision)!;
  const meta =
    decision === "approved" && step === "assigner"
      ? { ...base, label: "Approve", help: "Your approval sends it to the Boss for the final approval. It is completed only after the Boss approves." }
      : decision === "approved" && step === "boss_early"
        ? { ...base, help: "Final approval without waiting for the first approval. This is recorded in the task history." }
        : decision === "approved" && step === "boss"
          ? { ...base, help: "Final approval. Marks the task officially completed." }
          : base;
  const needsNote = decision !== "approved";

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      onDone(await tasksService.review(taskId, decision, note.trim()));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={`${meta.label} — ${taskCode}`}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button variant={meta.variant === "secondary" ? "primary" : meta.variant} loading={busy} disabled={needsNote && !note.trim()} onClick={() => void confirm()}>
            {meta.label}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <p className="text-sm text-slate-600">{meta.help}</p>
        <TextAreaField
          label={needsNote ? "What needs to change? (required)" : "Comment (optional)"}
          name="review_note"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={needsNote ? "e.g. Please add CTR and cost-per-lead figures to the report." : "e.g. Good work, thank you."}
          rows={4}
          maxLength={5000}
          autoFocus
        />
      </div>
    </Modal>
  );
}

export function ReviewButtons({ onPick, compact, approveLabel }: { onPick: (d: Decision) => void; compact?: boolean; approveLabel?: string }) {
  return (
    <div className="flex flex-wrap gap-2">
      {DECISIONS.map(({ value, label, icon: Icon, variant }) => (
        <Button key={value} variant={variant} onClick={() => onPick(value)} className={compact ? "px-2.5 py-1.5" : undefined}>
          <Icon className="h-4 w-4" aria-hidden /> {value === "approved" && approveLabel ? approveLabel : label}
        </Button>
      ))}
    </div>
  );
}

// ----------------------------------------------------------------------------- history

export function ApprovalHistory({ items }: { items: Approval[] }) {
  if (items.length === 0) return null;
  return (
    <Card className="p-5">
      <h2 className="text-sm font-semibold text-slate-900">Review history</h2>
      <ol className="mt-3 space-y-4">
        {items.map((a) => (
          <li key={a.id} className="rounded-lg border border-slate-200 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm">
                <Avatar name={a.submitted_by.full_name} color={a.submitted_by.avatar_color} size="sm" />
                <span>
                  <span className="font-medium text-slate-900">{a.submitted_by.full_name}</span>{" "}
                  <span className="text-slate-500">submitted {timeAgo(a.submitted_at)}</span>
                </span>
              </div>
              <Badge tone={DECISION_META[a.decision].tone}>{DECISION_META[a.decision].label}</Badge>
            </div>
            {a.submission_note && <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700">“{a.submission_note}”</p>}
            {a.assigner && (
              <div className="mt-3 rounded-md bg-violet-50 px-3 py-2 text-sm">
                <div className="text-xs text-slate-500">
                  Step 1 · {a.assigner.full_name}
                  {a.assigner_approved_at ? ` · approved ${formatDateTime(a.assigner_approved_at)}` : a.decision === "pending" ? " · waiting" : ""}
                </div>
                {a.assigner_note && <p className="mt-0.5 whitespace-pre-wrap text-slate-800">{a.assigner_note}</p>}
                {a.boss_override && <p className="mt-0.5 text-slate-600">The Boss approved before this step.</p>}
              </div>
            )}
            {a.reviewed_at && (
              <div className={cx("mt-3 rounded-md px-3 py-2 text-sm", a.decision === "approved" ? "bg-emerald-50" : a.decision === "rejected" ? "bg-red-50" : "bg-amber-50")}>
                <div className="text-xs text-slate-500">
                  {a.reviewer?.full_name ?? "Admin"} · {formatDateTime(a.reviewed_at)}
                </div>
                {a.review_note ? <p className="mt-0.5 whitespace-pre-wrap text-slate-800">{a.review_note}</p> : <p className="mt-0.5 text-slate-500">No comment.</p>}
              </div>
            )}
          </li>
        ))}
      </ol>
    </Card>
  );
}
