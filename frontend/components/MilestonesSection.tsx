"use client";

import { ArrowDown, ArrowUp, Check, Circle, CircleDot, MinusCircle, Pencil, Plus, StickyNote, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Avatar, Button, Card, cx, Field, Modal, SelectField, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { tasksService } from "@/services/tasks";
import type { Milestone, MilestoneStatus, Task } from "@/types";

const STATUS: Record<MilestoneStatus, { label: string; icon: typeof Circle; cls: string }> = {
  pending: { label: "Pending", icon: Circle, cls: "text-slate-400" },
  in_progress: { label: "In progress", icon: CircleDot, cls: "text-sky-600" },
  completed: { label: "Completed", icon: Check, cls: "text-emerald-600" },
  skipped: { label: "Skipped", icon: MinusCircle, cls: "text-slate-400" },
};

interface Props {
  task: Task;
  isAdmin: boolean;
  /** May add, edit, reorder and delete milestones (the boss, or the employee who added this task). */
  canManage?: boolean;
  /** Called after any change so the task's progress bar can refresh. */
  onChanged: () => void;
}

type Draft = { title: string; description: string; assignee_id: string; target_date: string };

export function MilestonesSection({ task, isAdmin, canManage = isAdmin, onChanged }: Props) {
  const [items, setItems] = useState<Milestone[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [editing, setEditing] = useState<Milestone | "new" | null>(null);
  const [remarksFor, setRemarksFor] = useState<Milestone | null>(null);
  const [remarks, setRemarks] = useState("");

  const locked =
    !!task.archived_at ||
    (!isAdmin && ["completed", "cancelled", "under_review"].includes(task.status));
  const isAssignee = !isAdmin; // employees only reach this page for their own tasks

  const load = useCallback(() => {
    tasksService.milestones(task.id).then(setItems).catch((e) => setError(errorMessage(e)));
  }, [task.id]);

  useEffect(load, [load]);

  async function run(id: number | null, fn: () => Promise<Milestone[]>) {
    setBusyId(id);
    setError(null);
    try {
      setItems(await fn());
      onChanged();
      return true;
    } catch (e) {
      setError(errorMessage(e));
      return false;
    } finally {
      setBusyId(null);
    }
  }

  function setStatus(m: Milestone, status: MilestoneStatus) {
    void run(m.id, () => tasksService.updateMilestone(task.id, m.id, { status }));
  }

  function move(index: number, delta: number) {
    if (!items) return;
    const ids = items.map((m) => m.id);
    const [moved] = ids.splice(index, 1);
    ids.splice(index + delta, 0, moved);
    void run(null, () => tasksService.reorderMilestones(task.id, ids));
  }

  const done = items?.filter((m) => m.status === "completed").length ?? 0;
  const counted = items?.filter((m) => m.status !== "skipped").length ?? 0;

  return (
    <Card className="p-5">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Task process / milestones</h2>
          {items && items.length > 0 && (
            <p className="text-xs text-slate-500">
              {done} of {counted} complete
            </p>
          )}
        </div>
        {canManage && !locked && (
          <Button variant="secondary" onClick={() => setEditing("new")}>
            <Plus className="h-4 w-4" aria-hidden /> Add milestone
          </Button>
        )}
      </div>

      {error && (
        <div className="mt-3">
          <Alert>{error}</Alert>
        </div>
      )}

      {!items ? (
        <Spinner />
      ) : items.length === 0 ? (
        <p className="mt-3 text-sm text-slate-500">
          No milestones yet.{canManage ? " Add steps such as Research → Planning → Execution → Reporting." : ""}
        </p>
      ) : (
        <ol className="relative mt-4 space-y-0">
          {items.map((m, i) => {
            const S = STATUS[m.status];
            const Icon = S.icon;
            return (
              <li key={m.id} className="relative flex gap-3 pb-5 last:pb-0">
                {i < items.length - 1 && <span className="absolute left-[11px] top-7 h-[calc(100%-1.25rem)] w-px bg-slate-200" aria-hidden />}
                <span
                  className={cx(
                    "relative z-10 mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2 bg-white",
                    m.status === "completed" ? "border-emerald-500 bg-emerald-50" : m.status === "in_progress" ? "border-sky-500" : "border-slate-300",
                  )}
                >
                  <Icon className={cx("h-3.5 w-3.5", S.cls)} aria-hidden />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className={cx("text-sm font-medium", m.status === "completed" ? "text-slate-500 line-through" : m.status === "skipped" ? "text-slate-400" : "text-slate-900")}>
                        {m.title}
                      </p>
                      <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                        <span className={S.cls}>{S.label}</span>
                        {m.assignee && (
                          <span className="inline-flex items-center gap-1">
                            <Avatar name={m.assignee.full_name} color={m.assignee.avatar_color} size="sm" /> {m.assignee.full_name}
                          </span>
                        )}
                        {m.target_date && <span>Target {formatDate(m.target_date)}</span>}
                        {m.completed_at && <span>Done {formatDateTime(m.completed_at)}</span>}
                      </div>
                    </div>
                    {!locked && (
                      <div className="flex shrink-0 items-center gap-1">
                        {(isAdmin || isAssignee) && (
                          <select
                            aria-label={`Status of ${m.title}`}
                            value={m.status}
                            disabled={busyId === m.id}
                            onChange={(e) => setStatus(m, e.target.value as MilestoneStatus)}
                            className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-700"
                          >
                            {(Object.keys(STATUS) as MilestoneStatus[]).map((s) => (
                              <option key={s} value={s}>
                                {STATUS[s].label}
                              </option>
                            ))}
                          </select>
                        )}
                        <IconBtn
                          label="Add remarks"
                          onClick={() => {
                            setRemarks(m.remarks ?? "");
                            setRemarksFor(m);
                          }}
                          icon={StickyNote}
                        />
                        {canManage && !locked && (
                          <>
                            <IconBtn label="Move up" onClick={() => move(i, -1)} icon={ArrowUp} disabled={i === 0} />
                            <IconBtn label="Move down" onClick={() => move(i, 1)} icon={ArrowDown} disabled={i === items.length - 1} />
                            <IconBtn label="Edit milestone" onClick={() => setEditing(m)} icon={Pencil} />
                            <IconBtn
                              label="Delete milestone"
                              danger
                              onClick={() => {
                                if (window.confirm(`Delete milestone “${m.title}”? It stays in the activity history.`))
                                  void run(m.id, () => tasksService.deleteMilestone(task.id, m.id));
                              }}
                              icon={Trash2}
                            />
                          </>
                        )}
                      </div>
                    )}
                  </div>
                  {m.description && <p className="mt-1 whitespace-pre-wrap text-sm text-slate-600">{m.description}</p>}
                  {m.remarks && (
                    <p className="mt-1 rounded bg-slate-50 px-2 py-1 text-xs text-slate-600">
                      <span className="font-medium text-slate-700">Remarks:</span> {m.remarks}
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}

      {editing && (
        <MilestoneForm
          task={task}
          milestone={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSave={async (draft) => {
            const body = {
              title: draft.title.trim(),
              description: draft.description.trim() || null,
              assignee_id: draft.assignee_id ? Number(draft.assignee_id) : null,
              target_date: draft.target_date || null,
            };
            const ok = await run(null, () =>
              editing === "new"
                ? tasksService.addMilestone(task.id, body)
                : tasksService.updateMilestone(task.id, editing.id, body),
            );
            if (ok) setEditing(null);
          }}
        />
      )}

      <Modal
        open={!!remarksFor}
        title={remarksFor ? `Remarks — ${remarksFor.title}` : ""}
        onClose={() => setRemarksFor(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setRemarksFor(null)}>
              Cancel
            </Button>
            <Button
              loading={busyId === remarksFor?.id}
              onClick={async () => {
                if (!remarksFor) return;
                const ok = await run(remarksFor.id, () =>
                  tasksService.updateMilestone(task.id, remarksFor.id, { remarks: remarks.trim() || null }),
                );
                if (ok) setRemarksFor(null);
              }}
            >
              Save remarks
            </Button>
          </>
        }
      >
        <TextAreaField label="Remarks" name="milestone_remarks" value={remarks} onChange={(e) => setRemarks(e.target.value)} rows={4} maxLength={10000} />
      </Modal>
    </Card>
  );
}

function IconBtn({ label, onClick, icon: Icon, danger, disabled }: { label: string; onClick: () => void; icon: typeof Circle; danger?: boolean; disabled?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={label}
      aria-label={label}
      className={cx("rounded-md p-1 disabled:opacity-30", danger ? "text-red-500 hover:bg-red-50" : "text-slate-500 hover:bg-slate-100")}
    >
      <Icon className="h-4 w-4" />
    </button>
  );
}

function MilestoneForm({
  task,
  milestone,
  onClose,
  onSave,
}: {
  task: Task;
  milestone: Milestone | null;
  onClose: () => void;
  onSave: (d: Draft) => Promise<void>;
}) {
  const [draft, setDraft] = useState<Draft>({
    title: milestone?.title ?? "",
    description: milestone?.description ?? "",
    assignee_id: milestone?.assignee ? String(milestone.assignee.id) : "",
    target_date: milestone?.target_date ?? "",
  });
  const [saving, setSaving] = useState(false);
  return (
    <Modal
      open
      title={milestone ? "Edit milestone" : "Add milestone"}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={saving}
            disabled={!draft.title.trim()}
            onClick={async () => {
              setSaving(true);
              await onSave(draft);
              setSaving(false);
            }}
          >
            Save
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="Title" name="ms_title" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} maxLength={200} autoFocus />
        <TextAreaField label="Description (optional)" name="ms_desc" value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} rows={2} />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            label="Responsible person"
            name="ms_assignee"
            value={draft.assignee_id}
            onChange={(v) => setDraft({ ...draft, assignee_id: v })}
            options={[{ value: "", label: "— Not set —" }, ...task.assignees.map((a) => ({ value: String(a.user.id), label: a.user.full_name }))]}
          />
          <Field label="Target date" name="ms_date" type="date" value={draft.target_date} onChange={(e) => setDraft({ ...draft, target_date: e.target.value })} />
        </div>
      </div>
    </Modal>
  );
}
