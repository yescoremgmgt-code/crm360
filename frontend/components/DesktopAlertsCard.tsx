"use client";

/** v2.72 → v2.103: the CRM 360 Windows app (CRM360.exe) — download, and the PCs it is running on.
 * The app links itself when you log in inside it, so there is no link code any more. */
import { Download, MonitorSmartphone, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Card } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type Device = { id: number; name: string; created_at: string; last_seen_at: string | null };

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

export function DesktopAlertsCard() {
  const [list, setList] = useState<Device[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Device[]>("/me/desktop-devices").then(setList).catch((e) => setErr(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  async function unlink(d: Device) {
    if (!window.confirm(`Remove "${d.name}"? Its alerts stop until the app links itself again (next time you log in inside it).`)) return;
    try {
      await api(`/me/desktop-devices/${d.id}`, { method: "DELETE" });
      load();
    } catch (e) {
      setErr(errorMessage(e));
    }
  }

  return (
    <Card className="p-5">
      <h2 className="mb-1 flex items-center gap-2 text-base font-semibold text-slate-900">
        <MonitorSmartphone className="h-4 w-4 text-slate-400" aria-hidden /> CRM 360 Windows app
      </h2>
      <p className="mb-3 text-sm text-slate-600">
        The CRM as a Windows program. It starts with Windows and keeps running in the tray when its window is closed.
        New orders pop up on top of every program, with a sound and the 30-minute call timer, until the call is logged.
        Missed calls and final copies to approve pop up for Lallan Sir and the Boss.
      </p>
      <ol className="mb-3 list-decimal space-y-1 pl-5 text-sm text-slate-700">
        <li>
          Download the app on this PC:{" "}
          <a className="font-medium text-navy-700 underline" href="/api/desktop/app/CRM360.exe" download>
            <Download className="mr-0.5 inline h-3.5 w-3.5" aria-hidden />CRM360.exe
          </a>
        </li>
        <li>Open it. If Windows says &quot;Windows protected your PC&quot;, click <b>More info → Run anyway</b> (once).</li>
        <li>
          The app opens this browser and asks <b>&quot;Open CRM 360?&quot;</b> — click <b>Open</b> and the app is logged in as you
          (no password). That&apos;s all — the app links itself and updates itself.
        </li>
      </ol>
      <a href="/app-login" className="mb-3 inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3 py-2 text-sm font-medium text-white hover:bg-navy-800">
        Log in to the app (one click)
      </a>
      <p className="mb-3 text-xs text-slate-500">
        It replaces the old PowerShell alert box (removed automatically). Only the Boss, Satish Sir and Lallan Sir can quit it
        from the tray icon.
      </p>
      {err && <div className="mb-2"><Alert>{err}</Alert></div>}
      {!!list?.length && (
        <>
        <div className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">PCs linked to you</div>
        <ul className="divide-y divide-slate-100 text-sm">
          {list.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-2 py-2">
              <span>
                <span className="font-medium text-slate-800">{d.name}</span>
                <span className="ml-2 text-xs text-slate-500">
                  linked {when(d.created_at)} · {d.last_seen_at ? `last active ${when(d.last_seen_at)}` : "not used yet"}
                </span>
              </span>
              <button type="button" onClick={() => void unlink(d)} className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Remove ${d.name}`}>
                <Trash2 className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
        </>
      )}
    </Card>
  );
}
