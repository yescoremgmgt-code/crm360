"use client";

import { TrendingUp } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Badge, Button, Card, Field } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { leadReportsService, type LeadSettings } from "@/services/leadReports";
import { usersService } from "@/services/users";
import type { User } from "@/types";

/** Boss: due time and on/off for the daily lead report. Who fills it = the "Daily lead report" work role. */
export function LeadReportSettingsCard() {
  const [s, setS] = useState<LeadSettings | null>(null);
  const [due, setDue] = useState("11:00");
  const [start, setStart] = useState("");
  const [cut, setCut] = useState("10:00");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ tone: "green" | "red"; text: string } | null>(null);
  const [people, setPeople] = useState<User[]>([]);

  useEffect(() => {
    usersService.list({ role: "employee" }).then((us) => setPeople(us.filter((u) => u.is_active))).catch(() => undefined);
  }, []);

  async function toggleReporter(u: User, on: boolean) {
    setBusy(`u${u.id}`);
    setMsg(null);
    try {
      const roles = on ? [...new Set([...(u.work_roles ?? []), "lead_reporter"])] : (u.work_roles ?? []).filter((r) => r !== "lead_reporter");
      const saved = await usersService.update(u.id, { work_roles: roles });
      setPeople((ps) => ps.map((p) => (p.id === u.id ? { ...p, work_roles: saved.work_roles } : p)));
      const r = await leadReportsService.settings();
      setS(r);
      setMsg({ tone: "green", text: on ? `${u.full_name} now fills the lead report. They've been notified; it appears in their menu when they reopen the app.` : `${u.full_name} no longer fills the lead report.` });
    } catch (e) {
      setMsg({ tone: "red", text: errorMessage(e) });
    } finally {
      setBusy("");
    }
  }

  useEffect(() => {
    leadReportsService.settings().then((r) => { setS(r); setDue(r.due_time); setStart(r.tracking_start); setCut(r.cutoff_time); }).catch((e) => setMsg({ tone: "red", text: errorMessage(e) }));
  }, []);

  async function save(body: { due_time?: string; cutoff_time?: string; enabled?: boolean; tracking_start?: string }, key: string) {
    setBusy(key);
    setMsg(null);
    try {
      const r = await leadReportsService.saveSettings(body);
      setS(r);
      setDue(r.due_time);
      setStart(r.tracking_start);
      setCut(r.cutoff_time);
      setMsg({ tone: "green", text: "Saved." });
    } catch (e) {
      setMsg({ tone: "red", text: errorMessage(e) });
    } finally {
      setBusy("");
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-1 flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <TrendingUp className="h-4 w-4 text-slate-400" aria-hidden /> Daily lead report
        </h2>
        {s && <Badge tone={s.enabled ? "green" : "slate"}>{s.enabled ? "Reminders on" : "Reminders off"}</Badge>}
      </div>
      <p className="mb-3 text-sm text-slate-500">
        Each report covers 24 hours, for example {s ? `${s.cutoff_time} on 5 Nov to ${s.cutoff_time} on 6 Nov` : "10:00 to 10:00"}, and is due by the due time once the window ends. The reporter gets a reminder 30 minutes before. If it isn&apos;t in by
        the due time, you get an alert.
      </p>
      {msg && <div className="mb-3"><Alert tone={msg.tone}>{msg.text}</Alert></div>}
      {s && (
        <>
          <fieldset className="mb-4">
            <legend className="mb-1.5 text-sm font-medium text-slate-700">
              Who fills it {s.reporters.length === 0 && <span className="font-normal text-red-700">(nobody yet: tick Hitesh)</span>}
            </legend>
            <div className="grid max-h-56 gap-1 overflow-y-auto sm:grid-cols-2">
              {people.map((u) => (
                <label key={u.id} className="flex items-center gap-2 rounded px-2 py-1 text-sm text-slate-700 hover:bg-slate-50">
                  <input
                    type="checkbox"
                    className="h-4 w-4"
                    disabled={busy === `u${u.id}`}
                    checked={(u.work_roles ?? []).includes("lead_reporter")}
                    onChange={(e) => void toggleReporter(u, e.target.checked)}
                  />
                  <span className="truncate">{u.full_name}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <div className="flex flex-wrap items-end gap-2">
            <div className="w-40"><Field label="24-hour window starts at" name="lead-cut" type="time" value={cut} onChange={(e) => setCut(e.target.value)} /></div>
            <div className="w-36"><Field label="Due by" name="lead-due" type="time" value={due} onChange={(e) => setDue(e.target.value)} /></div>
            <Button loading={busy === "due"} disabled={due === s.due_time && cut === s.cutoff_time} onClick={() => void save({ due_time: due, cutoff_time: cut }, "due")}>Save times</Button>
            <Button variant="secondary" loading={busy === "on"} onClick={() => void save({ enabled: !s.enabled }, "on")}>
              {s.enabled ? "Turn reminders off" : "Turn reminders on"}
            </Button>
          </div>
          <div className="mt-4 flex flex-wrap items-end gap-2">
            <div className="w-44"><Field label="Daily reporting started on" name="lead-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></div>
            <Button variant="secondary" loading={busy === "start"} disabled={!start || start === s.tracking_start} onClick={() => void save({ tracking_start: start }, "start")}>Save date</Button>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Days before this are past records that Hitesh can add later. They&apos;re never counted as late or missing.
          </p>
        </>
      )}
    </Card>
  );
}
