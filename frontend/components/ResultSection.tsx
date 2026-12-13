"use client";

import { Pencil } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Button, Card, Field, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { tasksService } from "@/services/tasks";
import type { Task, TaskResult } from "@/types";

const FIELDS: { key: keyof TaskResult; label: string; short?: boolean; placeholder: string }[] = [
  { key: "actual_result", label: "Actual result", placeholder: "What was actually achieved?" },
  { key: "quantitative_result", label: "Quantitative result", short: true, placeholder: "e.g. 212 leads at ₹138 per lead" },
  { key: "achievement_summary", label: "Achievement summary", placeholder: "Short summary of the outcome" },
  { key: "challenges_faced", label: "Challenges faced", placeholder: "What got in the way, and how it was handled" },
  { key: "final_remarks", label: "Final remarks", placeholder: "Anything the boss should know" },
];

type Form = Record<string, string>;

export function ResultSection({ task, isAdmin, onChanged }: { task: Task; isAdmin: boolean; onChanged: () => void }) {
  const [result, setResult] = useState<TaskResult | null>(null);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<Form>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    tasksService.result(task.id).then(setResult).catch((e) => setError(errorMessage(e)));
  }, [task.id]);

  const canEdit =
    !task.archived_at && (isAdmin || !["completed", "cancelled", "under_review"].includes(task.status));
  const empty = result && FIELDS.every((f) => !result[f.key]);

  function startEdit() {
    const f: Form = {};
    FIELDS.forEach(({ key }) => (f[key] = (result?.[key] as string | null) ?? ""));
    setForm(f);
    setEditing(true);
  }

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const body: Record<string, string | null> = {};
      FIELDS.forEach(({ key }) => (body[key] = form[key].trim() || null));
      setResult(await tasksService.saveResult(task.id, body));
      setEditing(false);
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card className="p-5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-900">Result achieved</h2>
        {canEdit && !editing && result && (
          <Button variant="secondary" onClick={startEdit}>
            <Pencil className="h-4 w-4" aria-hidden /> {empty ? "Add result" : "Edit"}
          </Button>
        )}
      </div>
      {error && (
        <div className="mt-3">
          <Alert>{error}</Alert>
        </div>
      )}

      {!result ? (
        <Spinner />
      ) : editing ? (
        <div className="mt-4 space-y-4">
          {task.expected_result && (
            <div className="rounded-lg bg-navy-50 px-3 py-2 text-sm text-navy-800">
              <span className="font-medium">Expected:</span> {task.expected_result}
            </div>
          )}
          {FIELDS.map((f) =>
            f.short ? (
              <Field key={f.key} label={f.label} name={f.key} value={form[f.key]} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} placeholder={f.placeholder} maxLength={255} />
            ) : (
              <TextAreaField key={f.key} label={f.label} name={f.key} value={form[f.key]} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} placeholder={f.placeholder} rows={3} maxLength={10000} />
            ),
          )}
          <p className="text-xs text-slate-500">Attach supporting documents in the Attachments section as “Result evidence”.</p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setEditing(false)}>
              Cancel
            </Button>
            <Button loading={saving} onClick={() => void save()}>
              Save result
            </Button>
          </div>
        </div>
      ) : empty ? (
        <p className="mt-2 text-sm text-slate-500">
          {canEdit && !isAdmin ? "Record what you achieved before submitting the task." : "No result recorded yet."}
        </p>
      ) : (
        <dl className="mt-3 space-y-3 text-sm">
          {FIELDS.filter((f) => result[f.key]).map((f) => (
            <div key={f.key}>
              <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">{f.label}</dt>
              <dd className="mt-0.5 whitespace-pre-wrap text-slate-800">{result[f.key] as string}</dd>
            </div>
          ))}
          {result.updated_at && (
            <p className="text-xs text-slate-400">
              Last updated {formatDateTime(result.updated_at)}
              {result.updated_by ? ` by ${result.updated_by.full_name}` : ""}
            </p>
          )}
        </dl>
      )}
    </Card>
  );
}
