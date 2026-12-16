"use client";

/** v2.68: "One time or recurring?" on the task form, and the recurring-task banner on a task page. */
import { Pause, Play, Repeat, Square } from "lucide-react";
import { useState } from "react";

import { Alert, Button, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { tasksService, type RepeatInput, type TaskSeries } from "@/services/tasks";

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export type RepeatState = {
  mode: "once" | RepeatInput["freq"];
  every_n: string;
  weekdays: number[];
  skip_weekdays: number[];
  month_day: string;
  end_mode: RepeatInput["end_mode"];
  end_count: string;
  end_date: string;
};

export const REPEAT_DEFAULT: RepeatState = {
  mode: "once", every_n: "2", weekdays: [], skip_weekdays: [6], month_day: String(new Date().getDate()),
  end_mode: "never", end_count: "30", end_date: "",
};

/** Turn the form state into what the server wants; returns an error message when something is missing. */
export function repeatPayload(r: RepeatState, start: string): RepeatInput | string | null {
  if (r.mode === "once") return null;
  const out: RepeatInput = { freq: r.mode, end_mode: r.end_mode, start_date: start || null };
  if (r.mode === "daily") {
    if (r.skip_weekdays.length === 7) return "A daily task can't skip every day.";
    out.skip_weekdays = r.skip_weekdays;
  } else if (r.mode === "weekly") {
    if (!r.weekdays.length) return "Choose the day(s) of the week.";
    out.weekdays = r.weekdays;
  } else if (r.mode === "monthly") {
    const d = Number(r.month_day);
    if (!(d >= 1 && d <= 31)) return "Choose the date of the month (1-31).";
    out.month_day = d;
  } else {
    const n = Number(r.every_n);
    if (!(n >= 2 && n <= 365)) return "'Every N days' needs a number from 2 to 365.";
    out.every_n = n;
  }
  if (r.end_mode === "count") {
    const c = Number(r.end_count);
    if (!(c >= 1 && c <= 1000)) return "'How many times' needs a number from 1 to 1000.";
    out.end_count = c;
  } else if (r.end_mode === "until") {
    if (!r.end_date) return "Choose the end date.";
    out.end_date = r.end_date;
  }
  return out;
}

function DayPicks({ picked, onToggle, tone }: { picked: number[]; onToggle: (d: number) => void; tone: "on" | "skip" }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {WEEKDAYS.map((d, i) => {
        const on = picked.includes(i);
        return (
          <button
            key={d}
            type="button"
            onClick={() => onToggle(i)}
            className={cx(
              "rounded-md border px-2.5 py-1 text-xs font-medium",
              on
                ? tone === "skip" ? "border-red-300 bg-red-50 text-red-700 line-through" : "border-navy-600 bg-navy-600 text-white"
                : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50",
            )}
          >
            {d}
          </button>
        );
      })}
    </div>
  );
}

const MODES: { value: RepeatState["mode"]; label: string }[] = [
  { value: "once", label: "One time" },
  { value: "daily", label: "Daily" },
  { value: "weekly", label: "Weekly" },
  { value: "monthly", label: "Monthly" },
  { value: "every_n", label: "Every N days" },
];

export function RepeatSection({ value, onChange, blockedNote }: {
  value: RepeatState;
  onChange: (v: RepeatState) => void;
  /** Shown when this person may only repeat tasks for themselves and others are picked. */
  blockedNote?: string | null;
}) {
  const set = <K extends keyof RepeatState>(k: K, v: RepeatState[K]) => onChange({ ...value, [k]: v });
  const toggle = (k: "weekdays" | "skip_weekdays", d: number) =>
    set(k, value[k].includes(d) ? value[k].filter((x) => x !== d) : [...value[k], d].sort());
  const input = "w-20 rounded-md border border-slate-300 px-2 py-1 text-sm";
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
      <div className="mb-2 flex items-center gap-2 text-sm font-medium text-slate-700">
        <Repeat className="h-4 w-4 text-navy-500" aria-hidden /> Repeat
      </div>
      <div className="flex flex-wrap gap-1.5">
        {MODES.map((m) => (
          <button
            key={m.value}
            type="button"
            onClick={() => set("mode", m.value)}
            className={cx(
              "rounded-full border px-3 py-1 text-xs font-medium",
              value.mode === m.value ? "border-navy-600 bg-navy-600 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50",
            )}
          >
            {m.label}
          </button>
        ))}
      </div>

      {value.mode !== "once" && (
        <div className="mt-3 space-y-3 text-sm">
          {value.mode === "daily" && (
            <div>
              <p className="mb-1 text-xs text-slate-600">Every day, except these days (tap to skip / un-skip):</p>
              <DayPicks picked={value.skip_weekdays} onToggle={(d) => toggle("skip_weekdays", d)} tone="skip" />
            </div>
          )}
          {value.mode === "weekly" && (
            <div>
              <p className="mb-1 text-xs text-slate-600">On these days:</p>
              <DayPicks picked={value.weekdays} onToggle={(d) => toggle("weekdays", d)} tone="on" />
            </div>
          )}
          {value.mode === "monthly" && (
            <label className="flex items-center gap-2 text-slate-700">
              On date <input type="number" min={1} max={31} className={input} value={value.month_day} onChange={(e) => set("month_day", e.target.value)} />
              of every month <span className="text-xs text-slate-500">(31 = last day in short months)</span>
            </label>
          )}
          {value.mode === "every_n" && (
            <label className="flex items-center gap-2 text-slate-700">
              Every <input type="number" min={2} max={365} className={input} value={value.every_n} onChange={(e) => set("every_n", e.target.value)} /> days
            </label>
          )}

          <div className="flex flex-wrap items-center gap-3 text-slate-700">
            <span className="text-xs font-medium text-slate-600">Ends:</span>
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={value.end_mode === "never"} onChange={() => set("end_mode", "never")} /> Never (until stopped)
            </label>
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={value.end_mode === "count"} onChange={() => set("end_mode", "count")} /> After
              <input type="number" min={1} max={1000} className={input} value={value.end_count} disabled={value.end_mode !== "count"}
                onChange={(e) => set("end_count", e.target.value)} /> times
            </label>
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={value.end_mode === "until"} onChange={() => set("end_mode", "until")} /> On
              <input type="date" className="rounded-md border border-slate-300 px-2 py-1 text-sm" value={value.end_date} disabled={value.end_mode !== "until"}
                onChange={(e) => set("end_date", e.target.value)} />
            </label>
          </div>
          <p className="text-xs text-slate-500">
            A fresh task is created on each day at 7:00 AM (today&apos;s straight away), due the same day. The next one comes even if
            the last one isn&apos;t finished. The start date above is when it begins; the due date is ignored.
          </p>
          {blockedNote && <Alert tone="amber">{blockedNote}</Alert>}
        </div>
      )}
    </div>
  );
}

/** On a task page: "Recurring: Daily (not Sun) · #12" with pause / resume / stop for those allowed. */
export function SeriesBanner({ seriesId, label, status, occurrence }: { seriesId: number; label: string; status: string; occurrence?: number | null }) {
  const [s, setS] = useState<Pick<TaskSeries, "status" | "can_manage"> & { loaded: boolean }>({ status: status as TaskSeries["status"], can_manage: false, loaded: false });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function load() {
    try {
      const all = await tasksService.recurring();
      const mine = all.find((x) => x.id === seriesId);
      setS({ status: mine?.status ?? s.status, can_manage: !!mine?.can_manage, loaded: true });
    } catch {
      setS((x) => ({ ...x, loaded: true }));
    }
  }

  async function act(action: "pause" | "resume" | "stop") {
    if (action === "stop" && !window.confirm("Stop this recurring task for good? Tasks already created stay.")) return;
    setBusy(true);
    setErr(null);
    try {
      const out = await tasksService.recurringAction(seriesId, action);
      setS({ status: out.status, can_manage: out.can_manage, loaded: true });
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const statusText = { active: "", paused: " · paused", stopped: " · stopped", finished: " · finished" }[s.status] ?? "";
  return (
    <div className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-sm text-indigo-900">
      <div className="flex flex-wrap items-center gap-2">
        <Repeat className="h-4 w-4" aria-hidden />
        <span>
          Recurring task: <b>{label}</b>{occurrence ? ` · #${occurrence}` : ""}{statusText}
        </span>
        <span className="ml-auto flex gap-1.5">
          {!s.loaded ? (
            <Button className="!px-2.5 !py-1 text-xs" variant="secondary" onClick={load}>Manage</Button>
          ) : s.can_manage ? (
            <>
              {s.status === "active" && <Button className="!px-2.5 !py-1 text-xs" variant="secondary" loading={busy} onClick={() => act("pause")}><Pause className="h-3.5 w-3.5" /> Pause</Button>}
              {s.status === "paused" && <Button className="!px-2.5 !py-1 text-xs" variant="secondary" loading={busy} onClick={() => act("resume")}><Play className="h-3.5 w-3.5" /> Resume</Button>}
              <Button className="!px-2.5 !py-1 text-xs" variant="danger" loading={busy} onClick={() => act("stop")}><Square className="h-3.5 w-3.5" /> Stop</Button>
            </>
          ) : (
            <span className="text-xs text-indigo-700">Only the person who set it, Boss, Lallan Sir or Satish Sir can change it.</span>
          )}
        </span>
      </div>
      {err && <p className="mt-1 text-xs text-red-700">{err}</p>}
    </div>
  );
}
