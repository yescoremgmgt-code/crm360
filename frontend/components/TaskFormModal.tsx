"use client";

import type { RefObject } from "react";
import { Check, Paperclip, Plus, Trash2, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import { VoiceBox } from "@/components/VoiceBox";
import { REPEAT_DEFAULT, RepeatSection, repeatPayload, type RepeatState } from "@/components/RepeatSection";
import { Alert, Avatar, Button, cx, Field, Modal, SelectField, TextAreaField } from "@/components/ui";
import { ACCEPT, formatSize, MAX_MB } from "@/components/AttachmentsSection";
import { useAuth } from "@/components/AuthProvider";
import { ApiError, errorMessage } from "@/lib/api";
import { PRIORITIES, PRIORITY_META } from "@/lib/taskMeta";
import { tasksService } from "@/services/tasks";
import { usersService } from "@/services/users";
import type { VoiceDraft } from "@/lib/voiceTask";
import type { Department, MilestoneDraft, Task, TaskInput, TaskPriority } from "@/types";

interface Props {
  /** Existing task to edit; omit to create a new one. */
  task?: Task | null;
  /** Pre-select these employees when creating (e.g. from an employee's page). */
  defaultAssigneeIds?: number[];
  /** Employee adding/editing a task for themselves: no assignee or department choice. */
  selfUserId?: number;
  /** Employee assigning a task to people the Boss allowed (plus themselves). Needs selfUserId. */
  assignMode?: boolean;
  /** Pre-filled from a spoken task (lib/voiceTask.ts). Shown as a draft to check before saving. */
  draft?: VoiceDraft;
  onClose: () => void;
  onSaved: (task: Task) => void;
}

/** Someone who can be put on the task. */
type Person = { id: number; full_name: string; designation: string | null; avatar_color: string | null; is_active: boolean };

type FormState = {
  title: string;
  description: string;
  assignee_ids: number[];
  department_id: string;
  priority: TaskPriority;
  start_date: string;
  due_date: string;
  expected_result: string;
  instructions: string;
  additional_notes: string;
};

function initial(task: Task | null | undefined, defaults: number[]): FormState {
  return {
    title: task?.title ?? "",
    description: task?.description ?? "",
    assignee_ids: task ? task.assignees.map((a) => a.user.id) : defaults,
    department_id: task?.department ? String(task.department.id) : "",
    priority: task?.priority ?? "medium",
    start_date: task?.start_date ?? new Date().toLocaleDateString("en-CA"),
    due_date: task?.due_date ?? "",
    expected_result: task?.expected_result ?? "",
    instructions: task?.instructions ?? "",
    additional_notes: task?.additional_notes ?? "",
  };
}

const orNull = (v: string) => (v.trim() ? v.trim() : null);

export function TaskFormModal({ task, defaultAssigneeIds = [], selfUserId, assignMode = false, draft, onClose, onSaved }: Props) {
  const selfMode = selfUserId !== undefined && !assignMode;
  const { user: me } = useAuth();
  const [form, setForm] = useState<FormState>(() => {
    const base = initial(task, selfMode ? [selfUserId as number] : assignMode ? [] : defaultAssigneeIds);
    if (!draft || task) return base;
    return {
      ...base,
      title: draft.title,
      description: draft.description,
      priority: draft.priority,
      due_date: draft.due_date ?? "",
      assignee_ids: selfMode ? base.assignee_ids : draft.assignee_ids,
    };
  });
  const [employees, setEmployees] = useState<Person[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<{ field?: string | null; message: string } | null>(null);
  const [milestones, setMilestones] = useState<{ title: string; assignee_id: string; target_date: string }[]>(
    () => (draft && !task ? draft.milestones.map((title) => ({ title, assignee_id: "", target_date: "" })) : []),
  );
  const [files, setFiles] = useState<File[]>([]);
  const [created, setCreated] = useState<Task | null>(null);
  const [progressNote, setProgressNote] = useState<string | null>(null);
  // v2.68: one time or recurring (new tasks only)
  const [repeat, setRepeat] = useState<RepeatState>(REPEAT_DEFAULT);
  const [seriesMade, setSeriesMade] = useState<string | null>(null);
  const canRepeatAnyone = !!me && (me.role === "admin" || (me.work_roles ?? []).includes("management"));
  const repeatBlocked =
    repeat.mode !== "once" && !canRepeatAnyone && me && (form.assignee_ids.length !== 1 || form.assignee_ids[0] !== me.id)
      ? "You can make a recurring task for yourself only. Ask Lallan Sir, Satish Sir or the Boss to set one for someone else."
      : null;

  useEffect(() => {
    if (selfMode) return; // employees don't pick people or departments
    if (assignMode) {
      // Only the people the Boss allowed, plus me, plus anyone already on the task.
      tasksService
        .assignable()
        .then((allowed) => {
          const list: Person[] = allowed.map((u) => ({ ...u, is_active: true }));
          if (me) list.unshift({ id: me.id, full_name: `${me.full_name} (me)`, designation: me.designation, avatar_color: me.avatar_color, is_active: true });
          for (const a of task?.assignees ?? []) {
            if (!list.some((p) => p.id === a.user.id)) list.push({ ...a.user, is_active: true });
          }
          setEmployees(list);
        })
        .catch((e) => setError({ message: errorMessage(e) }));
      return;
    }
    usersService
      .list({ role: "employee" })
      .then((list) => {
        // The Boss can also put himself on a task (his own to-do, or working alongside the team).
        const self: Person[] = me ? [{ id: me.id, full_name: `${me.full_name} (me)`, designation: "Boss", avatar_color: me.avatar_color, is_active: true }] : [];
        setEmployees([...self, ...list]);
      })
      .catch((e) => setError({ message: errorMessage(e) }));
    usersService.departments().then(setDepartments).catch(() => undefined);
  }, [selfMode, assignMode, me, task]);

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => setForm((f) => ({ ...f, [key]: value }));

  function toggleAssignee(id: number) {
    setForm((f) => ({
      ...f,
      assignee_ids: f.assignee_ids.includes(id) ? f.assignee_ids.filter((x) => x !== id) : [...f.assignee_ids, id],
    }));
  }

  const dateError =
    form.start_date && form.due_date && form.due_date < form.start_date ? "Due date is before the start date" : null;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (dateError && repeat.mode === "once") return;
    setSaving(true);
    setError(null);
    const payload: TaskInput = {
      title: form.title.trim(),
      description: orNull(form.description),
      assignee_ids: form.assignee_ids,
      department_id: form.department_id ? Number(form.department_id) : null,
      priority: form.priority,
      start_date: form.start_date || null,
      due_date: form.due_date || null,
      expected_result: orNull(form.expected_result),
      instructions: orNull(form.instructions),
      additional_notes: orNull(form.additional_notes),
    };
    if (!task && draft) payload.source = "voice";
    if (!task) {
      payload.milestones = milestones
        .filter((m) => m.title.trim())
        .map<MilestoneDraft>((m) => ({
          title: m.title.trim(),
          assignee_id: m.assignee_id && form.assignee_ids.includes(Number(m.assignee_id)) ? Number(m.assignee_id) : null,
          target_date: m.target_date || null,
        }));
    }
    try {
      if (task) {
        const changes: Partial<TaskInput> = { ...payload };
        if (selfMode) {
          // only the boss changes who it is for, or its department
          delete changes.assignee_ids;
          delete changes.department_id;
        }
        if (assignMode) delete changes.department_id;
        onSaved(await tasksService.update(task.id, changes));
        return;
      }
      let saved: Task;
      const rep = repeatPayload(repeat, form.start_date);
      if (typeof rep === "string") {
        setError({ message: rep });
        return;
      }
      if (rep) {
        const made = await tasksService.createRecurring({ ...payload, due_date: null, repeat: rep });
        if (!made.task_id) {
          // not due today: the first task comes on its day
          setSeriesMade(`Recurring task set: ${made.series.label}. The first task will be created on its day at 7:00 AM.`);
          return;
        }
        saved = await tasksService.get(made.task_id);
      } else {
        saved = await tasksService.create(payload);
      }
      const failed: string[] = [];
      for (const [i, file] of files.entries()) {
        setProgressNote(`Uploading ${i + 1} of ${files.length}: ${file.name}`);
        try {
          await tasksService.upload(saved.id, file);
        } catch (e) {
          failed.push(`${file.name}: ${errorMessage(e)}`);
        }
      }
      setProgressNote(null);
      if (failed.length) {
        setCreated(saved);
        setError({ message: `Task ${saved.task_code} was created, but some files were not uploaded — ${failed.join(" · ")}. You can add them on the task page.` });
        return;
      }
      onSaved(saved);
    } catch (err) {
      const field = err instanceof ApiError ? err.field ?? err.fields?.[0]?.field ?? null : null;
      setError({ field, message: errorMessage(err) });
    } finally {
      setSaving(false);
    }
  }

  const fieldError = (name: string) => (error?.field === name ? error.message : null);
  const activeEmployees = employees.filter((e) => e.is_active || form.assignee_ids.includes(e.id));

  return (
    <Modal
      open
      size="lg"
      title={task ? `Edit ${task.task_code}` : selfMode ? "Add my task" : assignMode ? "Assign a task" : "Create task"}
      onClose={onClose}
      footer={
        seriesMade ? (
          <Button onClick={onClose}>Done</Button>
        ) : created ? (
          <Button onClick={() => onSaved(created)}>Done</Button>
        ) : (
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="task-form"
            loading={saving}
            disabled={form.title.trim().length < 3 || form.assignee_ids.length === 0 || (!!dateError && repeat.mode === "once") || !!repeatBlocked}
          >
            {task ? "Save changes" : selfMode ? "Add task" : "Create & assign"}
          </Button>
        </>
        )
      }
    >
      <form id="task-form" onSubmit={onSubmit} className="space-y-5">
        {seriesMade && <Alert tone="green">{seriesMade}</Alert>}
        {error && !["title", "assignee_ids", "due_date"].includes(error.field ?? "") && <Alert>{error.message}</Alert>}
        {draft && !task && <VoiceDraftNotice draft={draft} employees={employees} picked={form.assignee_ids}
          onPick={(id) => setForm((f) => ({ ...f, assignee_ids: f.assignee_ids.includes(id) ? f.assignee_ids : [...f.assignee_ids, id] }))} />}

        <Field
          label="Task title"
          name="title"
          value={form.title}
          onChange={(e) => set("title", e.target.value)}
          placeholder="e.g. Launch Meta Ads Campaign"
          error={fieldError("title")}
          maxLength={200}
          required
          autoFocus
        />

        {selfMode ? (
          <p className="rounded-lg bg-navy-50 px-3 py-2 text-sm text-navy-800">
            This task will be assigned to you. The boss is notified and can see, edit or cancel it, and it still needs
            the boss&apos;s approval to be completed.
          </p>
        ) : (
        <div>
          <div className="mb-1.5 text-sm font-medium text-slate-700">
            Assign to <span className="font-normal text-slate-500">(one or more)</span>
          </div>
          {assignMode && (
            <p className="mb-2 rounded-lg bg-violet-50 px-3 py-2 text-xs text-violet-800">
              You can assign only to the people the Boss allowed. The Boss is notified. When the work is submitted, you
              approve it first, then the Boss gives the final approval.
            </p>
          )}
          <div className="grid gap-2 sm:grid-cols-2">
            {activeEmployees.map((emp) => {
              const selected = form.assignee_ids.includes(emp.id);
              return (
                <button
                  type="button"
                  key={emp.id}
                  onClick={() => toggleAssignee(emp.id)}
                  className={cx(
                    "flex items-center gap-3 rounded-lg border px-3 py-2 text-left transition-colors",
                    selected ? "border-navy-600 bg-navy-50" : "border-slate-200 hover:bg-slate-50",
                  )}
                  aria-pressed={selected}
                >
                  <Avatar name={emp.full_name} color={emp.avatar_color} size="sm" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-slate-900">{emp.full_name}</span>
                    <span className="block truncate text-xs text-slate-500">{emp.designation ?? "—"}</span>
                  </span>
                  {selected && <Check className="h-4 w-4 text-navy-700" aria-hidden />}
                </button>
              );
            })}
          </div>
          {fieldError("assignee_ids") && <p className="mt-1 text-xs text-red-600">{fieldError("assignee_ids")}</p>}
        </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            label="Priority"
            name="priority"
            value={form.priority}
            onChange={(v) => set("priority", v as TaskPriority)}
            options={PRIORITIES.map((p) => ({ value: p, label: PRIORITY_META[p].label }))}
          />
          {!selfMode && !assignMode && (
          <SelectField
            label="Department"
            name="department_id"
            value={form.department_id}
            onChange={(v) => set("department_id", v)}
            options={[
              { value: "", label: "Same as first assignee" },
              ...departments.map((d) => ({ value: String(d.id), label: d.name })),
            ]}
          />
          )}
          <Field label="Start date" name="start_date" type="date" value={form.start_date} onChange={(e) => set("start_date", e.target.value)} />
          <Field
            label="Due date"
            name="due_date"
            type="date"
            value={form.due_date}
            min={form.start_date || undefined}
            onChange={(e) => set("due_date", e.target.value)}
            error={dateError ?? fieldError("due_date")}
          />
        </div>

        {!task && <RepeatSection value={repeat} onChange={setRepeat} blockedNote={repeatBlocked} />}

        <TextAreaField label="Description" name="description" value={form.description} onChange={(e) => set("description", e.target.value)} rows={3} />
        <TextAreaField
          label="Expected result"
          name="expected_result"
          value={form.expected_result}
          onChange={(e) => set("expected_result", e.target.value)}
          placeholder="e.g. 200 qualified leads at under ₹150 per lead"
          rows={2}
        />
        <TextAreaField label="Instructions" name="instructions" value={form.instructions} onChange={(e) => set("instructions", e.target.value)} rows={3} />
        <TextAreaField label="Additional notes" name="additional_notes" value={form.additional_notes} onChange={(e) => set("additional_notes", e.target.value)} rows={2} />

        {task ? (
          <p className="text-xs text-slate-500">Milestones and attachments are managed on the task page.</p>
        ) : (
          <>
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-sm font-medium text-slate-700">
                  Task process / milestones <span className="font-normal text-slate-500">(optional)</span>
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => setMilestones((m) => [...m, { title: "", assignee_id: "", target_date: "" }])}
                  disabled={milestones.length >= 30}
                >
                  <Plus className="h-4 w-4" aria-hidden /> Add step
                </Button>
              </div>
              {milestones.length === 0 ? (
                <p className="text-xs text-slate-500">e.g. Research → Campaign Planning → Creative Development → Testing → Final Reporting</p>
              ) : (
                <ol className="space-y-2">
                  {milestones.map((m, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 p-2">
                      <span className="w-5 text-center text-xs font-medium text-slate-400">{i + 1}</span>
                      <VoiceBox
                        className="min-w-40 flex-1"
                        render={(ref, pad) => (
                          <input
                            ref={ref as RefObject<HTMLInputElement>}
                            aria-label={`Milestone ${i + 1} title`}
                            value={m.title}
                            onChange={(e) => setMilestones((all) => all.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))}
                            placeholder="Step name"
                            maxLength={200}
                            className={`w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm ${pad}`}
                          />
                        )}
                      />
                      {!selfMode && (
                      <select
                        aria-label={`Milestone ${i + 1} person`}
                        value={m.assignee_id}
                        onChange={(e) => setMilestones((all) => all.map((x, j) => (j === i ? { ...x, assignee_id: e.target.value } : x)))}
                        className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
                      >
                        <option value="">Person —</option>
                        {employees
                          .filter((e) => form.assignee_ids.includes(e.id))
                          .map((e) => (
                            <option key={e.id} value={e.id}>
                              {e.full_name}
                            </option>
                          ))}
                      </select>
                      )}
                      <input
                        type="date"
                        aria-label={`Milestone ${i + 1} target date`}
                        value={m.target_date}
                        onChange={(e) => setMilestones((all) => all.map((x, j) => (j === i ? { ...x, target_date: e.target.value } : x)))}
                        className="rounded-md border border-slate-300 px-2 py-1.5 text-sm"
                      />
                      <button
                        type="button"
                        onClick={() => setMilestones((all) => all.filter((_, j) => j !== i))}
                        className="rounded-md p-1 text-slate-400 hover:bg-red-50 hover:text-red-600"
                        aria-label={`Remove milestone ${i + 1}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </li>
                  ))}
                </ol>
              )}
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <span className="text-sm font-medium text-slate-700">
                  Attachments <span className="font-normal text-slate-500">(optional, up to {MAX_MB} MB each)</span>
                </span>
                <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100">
                  <Paperclip className="h-4 w-4" aria-hidden /> Choose files
                  <input
                    type="file"
                    multiple
                    accept={ACCEPT}
                    className="hidden"
                    onChange={(e) => {
                      const picked: File[] = Array.from(e.target.files ?? []);
                      setFiles((f) => [...f, ...picked]);
                      e.target.value = "";
                    }}
                  />
                </label>
              </div>
              {files.length > 0 && (
                <ul className="space-y-1">
                  {files.map((f, i) => (
                    <li key={`${f.name}-${i}`} className="flex items-center justify-between rounded-md bg-slate-50 px-2 py-1 text-sm">
                      <span className="truncate">
                        {f.name} <span className="text-xs text-slate-400">({formatSize(f.size)})</span>
                        {f.size > MAX_MB * 1024 * 1024 && <span className="ml-2 text-xs text-red-600">too large</span>}
                      </span>
                      <button type="button" onClick={() => setFiles((all) => all.filter((_, j) => j !== i))} aria-label={`Remove ${f.name}`} className="text-slate-400 hover:text-red-600">
                        <X className="h-4 w-4" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {progressNote && <p className="text-xs text-slate-500">{progressNote}</p>}
          </>
        )}
      </form>
    </Modal>
  );
}


/** What was understood from the voice note, and anything the person must still decide. */
function VoiceDraftNotice({ draft, employees, picked, onPick }: {
  draft: VoiceDraft;
  employees: Person[];
  picked: number[];
  onPick: (id: number) => void;
}) {
  const open = draft.ambiguous.filter((a) => !a.options.some((o) => picked.includes(o.id)));
  return (
    <div className="rounded-lg border border-violet-200 bg-violet-50 px-3 py-2.5 text-sm text-violet-900">
      <p className="font-medium">Filled in from your voice. Please check before saving.</p>
      {draft.understood.length > 0 && (
        <ul className="mt-1 flex flex-wrap gap-1.5">
          {draft.understood.map((u) => (
            <li key={u} className="rounded-full bg-white/70 px-2 py-0.5 text-xs ring-1 ring-violet-200">{u}</li>
          ))}
        </ul>
      )}
      {open.map((a) => (
        <div key={a.said} className="mt-2">
          <span className="text-xs">“{a.said}” matches more than one person. Who did you mean?</span>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {a.options.filter((o) => employees.some((e) => e.id === o.id) || employees.length === 0).map((o) => (
              <button key={o.id} type="button" onClick={() => onPick(o.id)}
                className="rounded-full border border-violet-300 bg-white px-2.5 py-1 text-xs font-medium text-violet-800 hover:bg-violet-100">
                {o.full_name}
              </button>
            ))}
          </div>
        </div>
      ))}
      {draft.unmatched.length > 0 && (
        <p className="mt-2 text-xs text-amber-800">
          Couldn&apos;t find {draft.unmatched.map((n) => `“${n}”`).join(", ")} among the people you can assign tasks to. Choose
          the person below, or ask the Boss for permission.
        </p>
      )}
    </div>
  );
}
