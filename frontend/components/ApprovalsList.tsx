"use client";

import { CheckCircle2, FileText, ListChecks, Paperclip, Repeat } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { ReviewButtons, ReviewDialog, type Decision } from "@/components/Review";
import { OverdueBadge, PriorityBadge, ProgressBar } from "@/components/TaskBits";
import { Alert, Avatar, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { formatDateTime, timeAgo } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { tasksService } from "@/services/tasks";
import type { PendingApproval } from "@/types";

function Check({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <span className={cx("inline-flex items-center gap-1 text-xs", ok ? "text-emerald-700" : "text-amber-700")}>
      {children}
    </span>
  );
}

/** Boss: every submission. Employee: submissions waiting for their first approval (tasks they assigned). */
export function ApprovalsList({ base }: { base: "/admin/tasks" | "/employee/tasks" }) {
  const isBoss = base === "/admin/tasks";
  const { data, loading, error, reload } = useAsync(() => tasksService.pendingApprovals());
  const [reviewing, setReviewing] = useState<{ item: PendingApproval; decision: Decision } | null>(null);
  const [done, setDone] = useState<string | null>(null);

  return (
    <>
      <PageHeader
        title={isBoss ? "Pending Approvals" : "To approve"}
        subtitle={
          isBoss
            ? "Tasks submitted by the team and waiting for your decision — oldest first"
            : "Work submitted on tasks you assigned. Your approval sends it to the Boss for the final approval."
        }
      />
      {error && <Alert>{error}</Alert>}
      {done && (
        <div className="mb-4">
          <Alert tone="green">{done}</Alert>
        </div>
      )}

      {loading && !data ? (
        <Spinner />
      ) : data && data.length === 0 ? (
        <Card className="flex flex-col items-center px-6 py-14 text-center">
          <CheckCircle2 className="h-10 w-10 text-emerald-400" aria-hidden />
          <h2 className="mt-3 text-base font-semibold text-slate-900">All caught up</h2>
          <p className="mt-1 text-sm text-slate-500">No tasks are waiting for approval.</p>
        </Card>
      ) : (
        <div className="space-y-4">
          {data?.map((p) => (
            <Card key={p.approval_id} className="p-5">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-slate-500">{p.task_code}</span>
                    <PriorityBadge priority={p.priority} />
                    {p.is_overdue && <OverdueBadge />}
                    {p.assigner && (
                      <span className={cx("rounded px-1.5 py-0.5 text-xs font-medium", p.review_stage === "assigner" ? "bg-violet-50 text-violet-700" : "bg-emerald-50 text-emerald-700")}>
                        {p.review_stage === "assigner"
                          ? isBoss
                            ? `Step 1 of 2 · waiting for ${p.assigner.full_name}`
                            : "Step 1 of 2 · your approval"
                          : `Step 2 of 2 · ${p.assigner.full_name} approved`}
                      </span>
                    )}
                    {p.previous_submissions > 0 && (
                      <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">
                        <Repeat className="h-3 w-3" aria-hidden /> Resubmission #{p.previous_submissions + 1}
                      </span>
                    )}
                  </div>
                  <Link href={`${base}/${p.task_id}`} className="mt-1 block text-base font-semibold text-slate-900 hover:text-navy-700 hover:underline">
                    {p.title}
                  </Link>
                  <div className="mt-2 flex items-center gap-2 text-sm text-slate-600">
                    <Avatar name={p.submitted_by.full_name} color={p.submitted_by.avatar_color} size="sm" />
                    <span>
                      <strong className="font-medium text-slate-900">{p.submitted_by.full_name}</strong> submitted{" "}
                      <span title={formatDateTime(p.submitted_at)}>{timeAgo(p.submitted_at)}</span>
                      {p.due_date && <> · due {formatDate(p.due_date)}</>}
                    </span>
                  </div>
                  {p.submission_note && <p className="mt-2 whitespace-pre-wrap rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-700">“{p.submission_note}”</p>}
                  <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1">
                    <div className="w-40">
                      <ProgressBar value={p.progress} />
                    </div>
                    {p.milestones_total > 0 && (
                      <Check ok={p.milestones_completed === p.milestones_total}>
                        <ListChecks className="h-3.5 w-3.5" aria-hidden /> {p.milestones_completed}/{p.milestones_total} milestones
                      </Check>
                    )}
                    <Check ok={p.has_result}>
                      <FileText className="h-3.5 w-3.5" aria-hidden /> {p.has_result ? "Result recorded" : "No result recorded"}
                    </Check>
                    <Check ok={p.attachments > 0}>
                      <Paperclip className="h-3.5 w-3.5" aria-hidden /> {p.attachments} file{p.attachments === 1 ? "" : "s"}
                    </Check>
                  </div>
                </div>
                <div className="flex shrink-0 flex-col gap-2 lg:items-end">
                  <ReviewButtons
                    compact
                    approveLabel={!isBoss ? "Approve → send to Boss" : p.assigner && p.review_stage === "assigner" ? "Approve now (skip step 1)" : undefined}
                    onPick={(decision) => setReviewing({ item: p, decision })}
                  />
                  <Link href={`${base}/${p.task_id}`} className="text-sm font-medium text-navy-700 hover:underline">
                    Open full task →
                  </Link>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {reviewing && (
        <ReviewDialog
          taskId={reviewing.item.task_id}
          taskCode={reviewing.item.task_code}
          decision={reviewing.decision}
          step={reviewing.item.assigner ? (!isBoss ? "assigner" : reviewing.item.review_stage === "assigner" ? "boss_early" : "boss") : undefined}
          onClose={() => setReviewing(null)}
          onDone={(t) => {
            const verb =
              reviewing.decision === "approved"
                ? isBoss ? "approved" : "approved and sent to the Boss for the final approval"
                : reviewing.decision === "rejected" ? "rejected" : "sent back for revision";
            setDone(`${t.task_code} ${verb}. ${reviewing.item.submitted_by.full_name} has been notified.`);
            setReviewing(null);
            void reload();
          }}
        />
      )}
    </>
  );
}

