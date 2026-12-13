"use client";

import { Check, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Alert, Button, Modal, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { tasksService } from "@/services/tasks";
import type { TaskLabel } from "@/types";

/** v2.19: personal task labels. */
export const LABEL_COLORS: Record<string, string> = {
  blue: "bg-blue-100 text-blue-800 ring-blue-200",
  green: "bg-emerald-100 text-emerald-800 ring-emerald-200",
  amber: "bg-amber-100 text-amber-800 ring-amber-200",
  red: "bg-red-100 text-red-800 ring-red-200",
  purple: "bg-purple-100 text-purple-800 ring-purple-200",
  pink: "bg-pink-100 text-pink-800 ring-pink-200",
  teal: "bg-teal-100 text-teal-800 ring-teal-200",
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
};
const DOT: Record<string, string> = {
  blue: "bg-blue-500", green: "bg-emerald-500", amber: "bg-amber-500", red: "bg-red-500",
  purple: "bg-purple-500", pink: "bg-pink-500", teal: "bg-teal-500", slate: "bg-slate-500",
};

export function LabelChip({ label, owner, active, onClick }: { label: TaskLabel; owner?: boolean; active?: boolean; onClick?: () => void }) {
  const cls = cx("inline-flex max-w-[12rem] items-center gap-1 truncate rounded-full px-2 py-0.5 text-[11px] font-medium ring-1",
    LABEL_COLORS[label.color] ?? LABEL_COLORS.blue, active && "ring-2 ring-navy-600", onClick && "cursor-pointer hover:opacity-80");
  const text = owner && label.owner_name ? `${label.owner_name.split(" ")[0]}: ${label.name}` : label.name;
  return onClick ? (
    <button type="button" onClick={onClick} className={cls} title={text}>{text}</button>
  ) : (
    <span className={cls} title={text}>{text}</span>
  );
}

function ColorPick({ value, onChange }: { value: string; onChange: (c: string) => void }) {
  return (
    <div className="flex gap-1.5">
      {Object.keys(DOT).map((c) => (
        <button key={c} type="button" onClick={() => onChange(c)} aria-label={c}
          className={cx("h-6 w-6 rounded-full", DOT[c], value === c ? "ring-2 ring-offset-1 ring-slate-800" : "opacity-70 hover:opacity-100")} />
      ))}
    </div>
  );
}

/** Make, rename, recolour and delete your own labels. */
export function LabelManager({ labels, onClose, onChanged }: { labels: TaskLabel[]; onClose: () => void; onChanged: () => void }) {
  const [name, setName] = useState("");
  const [color, setColor] = useState("blue");
  const [edit, setEdit] = useState<{ id: number; name: string; color: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onChanged();
      return true;
    } catch (e) {
      setError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open title="My labels" onClose={onClose}>
      <div className="space-y-4">
        <p className="text-sm text-slate-600">
          Labels are your own folders for tasks, like a client name, &quot;Calls to make&quot; or &quot;Waiting on printer&quot;.
          Only you and the Boss see them, and they don&apos;t change the task.
        </p>
        {error && <Alert>{error}</Alert>}
        <div className="space-y-2 rounded-lg bg-slate-50 p-3">
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={40} placeholder="New label name"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" aria-label="New label name" />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <ColorPick value={color} onChange={setColor} />
            <Button loading={busy} disabled={!name.trim()}
              onClick={async () => { if (await run(() => tasksService.createLabel(name.trim(), color))) setName(""); }}>
              <Plus className="h-4 w-4" aria-hidden /> Add label
            </Button>
          </div>
        </div>
        {labels.length === 0 ? <p className="text-sm text-slate-500">No labels yet.</p> : (
          <ul className="divide-y divide-slate-100">
            {labels.map((l) => (
              <li key={l.id} className="py-2">
                {edit?.id === l.id ? (
                  <div className="space-y-2">
                    <input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} maxLength={40}
                      className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm" aria-label="Label name" />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <ColorPick value={edit.color} onChange={(c) => setEdit({ ...edit, color: c })} />
                      <div className="flex gap-2">
                        <Button variant="secondary" onClick={() => setEdit(null)}>Cancel</Button>
                        <Button loading={busy} onClick={async () => { if (await run(() => tasksService.updateLabel(l.id, edit.name.trim(), edit.color))) setEdit(null); }}>
                          <Check className="h-4 w-4" aria-hidden /> Save
                        </Button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="flex items-center gap-2">
                    <LabelChip label={l} />
                    <span className="text-xs text-slate-500">{l.tasks ?? 0} task{l.tasks === 1 ? "" : "s"}</span>
                    <button type="button" className="ml-auto rounded p-1 text-slate-500 hover:bg-slate-100" aria-label={`Edit ${l.name}`}
                      onClick={() => setEdit({ id: l.id, name: l.name, color: l.color })}><Pencil className="h-4 w-4" /></button>
                    <button type="button" className="rounded p-1 text-red-500 hover:bg-red-50" aria-label={`Delete ${l.name}`}
                      onClick={() => { if (window.confirm(`Delete the label "${l.name}"? The tasks stay; only the label goes.`)) void run(() => tasksService.deleteLabel(l.id)); }}>
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Modal>
  );
}

/** Tick which of your labels go on one task. */
export function LabelPicker({ taskTitle, taskId, labels, selected, onClose, onSaved, onManage }: {
  taskTitle: string; taskId: number; labels: TaskLabel[]; selected: number[]; onClose: () => void; onSaved: () => void; onManage: () => void;
}) {
  const [pick, setPick] = useState<number[]>(selected);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toggle = (id: number) => setPick((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await tasksService.setMyLabels(taskId, pick);
      onSaved();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open title="Labels for this task" onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={() => void save()}>Save</Button></>}>
      <p className="mb-3 truncate text-sm text-slate-600">{taskTitle}</p>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {labels.length === 0 ? (
        <p className="text-sm text-slate-500">You have no labels yet.</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {labels.map((l) => (
            <button key={l.id} type="button" onClick={() => toggle(l.id)}
              className={cx("inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm ring-1", LABEL_COLORS[l.color] ?? LABEL_COLORS.blue,
                pick.includes(l.id) ? "ring-2 ring-slate-800" : "opacity-60 hover:opacity-100")}>
              {pick.includes(l.id) && <Check className="h-3.5 w-3.5" aria-hidden />} {l.name}
            </button>
          ))}
        </div>
      )}
      <button type="button" onClick={onManage} className="mt-3 text-sm text-navy-700 underline">Make or edit labels</button>
    </Modal>
  );
}
