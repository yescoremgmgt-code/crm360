"use client";

/** v2.75: an employee asks the Boss to cancel a task; only the Boss approves or rejects. */
import { Ban } from "lucide-react";
import { useState } from "react";

import { Alert, Button } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { tasksService } from "@/services/tasks";
import type { Task } from "@/types";

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

export function CancelRequestBox({ task, isAdmin, canAsk, onDone }: {
  task: Task; isAdmin: boolean; canAsk: boolean; onDone: (t: Task) => void;
}) {
  const [asking, setAsking] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function run(fn: () => Promise<Task>) {
    setBusy(true);
    setErr(null);
    try {
      onDone(await fn());
      setAsking(false);
      setText("");
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (task.cancel_requested_at && task.status !== "cancelled") {
    return (
      <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900">
        <div className="flex items-center gap-2 font-semibold"><Ban className="h-4 w-4" aria-hidden /> Cancellation requested</div>
        <p className="mt-1">
          {task.cancel_requested_by ?? "The employee"} asked on {when(task.cancel_requested_at)}: <i>{task.cancel_reason}</i>
        </p>
        {isAdmin ? (
          <div className="mt-2 space-y-2">
            <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} maxLength={1000}
              placeholder="Reply (optional)" className="w-full rounded-md border border-red-200 bg-white p-2 text-sm" />
            <div className="flex gap-2">
              <Button variant="danger" loading={busy} onClick={() => void run(() => tasksService.cancelDecision(task.id, true, text))}>Approve cancel</Button>
              <Button variant="secondary" disabled={busy} onClick={() => void run(() => tasksService.cancelDecision(task.id, false, text))}>Reject — continue the task</Button>
            </div>
          </div>
        ) : (
          <p className="mt-1 text-xs">Waiting for the Boss. Keep working on it until he decides.</p>
        )}
        {err && <div className="mt-2"><Alert>{err}</Alert></div>}
      </div>
    );
  }
  if (!canAsk) return null;
  return (
    <div className="mb-4">
      {!asking ? (
        <button type="button" onClick={() => setAsking(true)} className="inline-flex items-center gap-1.5 text-sm text-red-700 hover:underline">
          <Ban className="h-4 w-4" aria-hidden /> Request cancellation
        </button>
      ) : (
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="mb-1 text-sm font-medium text-slate-800">Why should this task be cancelled?</p>
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} maxLength={1000} autoFocus
            className="w-full rounded-md border border-slate-300 p-2 text-sm" placeholder="e.g. The client cancelled the order" />
          <p className="mb-2 text-xs text-slate-500">The Boss approves or rejects it. Until then the task stays open.</p>
          <div className="flex gap-2">
            <Button variant="danger" loading={busy} disabled={text.trim().length < 5}
              onClick={() => void run(() => tasksService.cancelRequest(task.id, text.trim()))}>Send to the Boss</Button>
            <Button variant="secondary" disabled={busy} onClick={() => { setAsking(false); setErr(null); }}>Back</Button>
          </div>
          {err && <div className="mt-2"><Alert>{err}</Alert></div>}
        </div>
      )}
    </div>
  );
}
