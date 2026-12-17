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
        <MonitorSmartphone className="h-4 w-4 text-slate-400" aria-hidden /> Desktop alerts (Windows)
      </h2>
      <p className="mb-3 text-sm text-slate-600">
        A box in the bottom-right corner of your Windows screen with the call timer for new orders (designers) and
        missed-call alerts (Lallan Sir and the Boss). It stays on top of all programs until the call is logged.
      </p>
      <ol className="mb-3 list-decimal space-y-1 pl-5 text-sm text-slate-700">
        <li>
          Download and run the installer on this PC:{" "}
          <a className="font-medium text-navy-700 underline" href="/desktop/Install-CRM360-Alerts.cmd" download>
            <Download className="mr-0.5 inline h-3.5 w-3.5" aria-hidden />Install-CRM360-Alerts.cmd
          </a>
        </li>
        <li>Make a link code below and paste it when the program asks (once per PC).</li>
      </ol>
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
