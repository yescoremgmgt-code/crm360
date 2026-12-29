"use client";

/** v2.72: link this PC to the Windows desktop alerts program (call timer / missed-call popups). */
import { Copy, Download, MonitorSmartphone, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Button, Card } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type Device = { id: number; name: string; created_at: string; last_seen_at: string | null };

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

export function DesktopAlertsCard() {
  const [list, setList] = useState<Device[] | null>(null);
  const [name, setName] = useState("");
  const [code, setCode] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(() => {
    api<Device[]>("/me/desktop-devices").then(setList).catch((e) => setErr(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  async function link() {
    setBusy(true);
    setErr(null);
    try {
      const r = await api<{ code: string }>("/me/desktop-devices", { method: "POST", body: { name: name.trim() || "My PC" } });
      setCode(r.code);
      setName("");
      load();
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function unlink(d: Device) {
    if (!window.confirm(`Remove "${d.name}"? Its desktop alerts stop at once.`)) return;
    try {
      await api(`/me/desktop-devices/${d.id}`, { method: "DELETE" });
      load();
    } catch (e) {
      setErr(errorMessage(e));
    }
  }

  async function copy() {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* select it by hand */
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
        <li>Log in to the CRM in the app window. That&apos;s all — the app links itself and updates itself.</li>
      </ol>
      <p className="mb-3 text-xs text-slate-500">
        It replaces the old PowerShell alert box (removed automatically). Only the Boss, Satish Sir and Lallan Sir can quit it
        from the tray icon. The link codes below are only for the old box.
      </p>
      {err && <div className="mb-2"><Alert>{err}</Alert></div>}
      {code ? (
        <div className="mb-3 rounded-lg border border-emerald-300 bg-emerald-50 p-3 text-sm">
          <div className="mb-1 font-medium text-emerald-900">Link code — paste it into the desktop program now. It is shown only once.</div>
          <div className="flex items-center gap-2">
            <code className="flex-1 select-all break-all rounded bg-white px-2 py-1 text-xs ring-1 ring-emerald-200">{code}</code>
            <Button variant="secondary" onClick={() => void copy()}><Copy className="mr-1 h-4 w-4" aria-hidden />{copied ? "Copied" : "Copy"}</Button>
          </div>
          <button type="button" className="mt-2 text-xs text-emerald-800 underline" onClick={() => setCode(null)}>Done</button>
        </div>
      ) : (
        <div className="mb-3 flex flex-wrap gap-2">
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="PC name, e.g. Design desk 2"
            className="min-w-[200px] flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <Button loading={busy} onClick={() => void link()}>Make link code</Button>
        </div>
      )}
      {!!list?.length && (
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
      )}
    </Card>
  );
}
