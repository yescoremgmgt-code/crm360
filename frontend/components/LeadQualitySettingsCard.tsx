"use client";

import { Star } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Badge, Button, Card, Field } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { adSetsService, type QualitySettings } from "@/services/leadReports";

/** v2.106 Boss: by what time each day the lead quality report (Satish Sir) must be filled. */
export function LeadQualitySettingsCard() {
  const [s, setS] = useState<QualitySettings | null>(null);
  const [due, setDue] = useState("17:00");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ tone: "green" | "red"; text: string } | null>(null);

  useEffect(() => {
    adSetsService.qualitySettings().then((r) => { setS(r); setDue(r.due_time); }).catch((e) => setMsg({ tone: "red", text: errorMessage(e) }));
  }, []);

  async function save(body: { due_time?: string; enabled?: boolean }, key: string) {
    setBusy(key);
    setMsg(null);
    try {
      const r = await adSetsService.saveQualitySettings(body);
      setS(r);
      setDue(r.due_time);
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
          <Star className="h-4 w-4 text-slate-400" aria-hidden /> Daily lead quality report
        </h2>
        {s && <Badge tone={s.enabled ? "green" : "slate"}>{s.enabled ? "Reminders on" : "Reminders off"}</Badge>}
      </div>
      <p className="mb-3 text-sm text-slate-500">
        Each day {s?.people.length ? s.people.join(", ") : "the person with the “Daily lead quality report” tick"} rates the leads of each ad set from the
        previous lead report window. They get a reminder 30 minutes before this time; if it isn&apos;t in by then, you get an alert.
      </p>
      {msg && <div className="mb-3"><Alert tone={msg.tone}>{msg.text}</Alert></div>}
      {s && (
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Must be filled by (every day)" name="lq-due" type="time" value={due} onChange={(e) => setDue(e.target.value)} />
          <Button loading={busy === "due"} disabled={!!busy || !due || due === s.due_time} onClick={() => void save({ due_time: due }, "due")}>Save time</Button>
          <Button variant="secondary" loading={busy === "on"} disabled={!!busy} onClick={() => void save({ enabled: !s.enabled }, "on")}>
            {s.enabled ? "Turn reminders off" : "Turn reminders on"}
          </Button>
        </div>
      )}
      {s && !s.people.length && <p className="mt-2 text-xs text-amber-700">Nobody has the tick yet — set it in Employee Management.</p>}
    </Card>
  );
}
