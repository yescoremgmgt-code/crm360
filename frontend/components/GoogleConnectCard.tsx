"use client";

/** v2.76: Settings -> Email & Drive — connect the company Google account (Gmail + Drive), Boss only. */
import { CheckCircle2, Copy, Mail } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Button, Card } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type Status = { client_id: string; has_secret: boolean; connected: boolean; email: string | null; connected_at: string | null; redirect_uri: string };

export function GoogleConnectCard() {
  const [st, setSt] = useState<Status | null>(null);
  const [cid, setCid] = useState("");
  const [secret, setSecret] = useState("");
  const [testTo, setTestTo] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Status>("/google/status").then((s) => { setSt(s); setCid(s.client_id); }).catch((e) => setErr(errorMessage(e)));
  }, []);
  useEffect(() => {
    load();
    const q = new URLSearchParams(window.location.search).get("google");
    if (q === "connected") setMsg("Company Google account connected.");
    if (q === "error") setErr("Google sign-in didn't finish. Check the steps and click Connect again.");
  }, [load]);

  async function run(kind: string, fn: () => Promise<unknown>, ok?: string) {
    setBusy(kind);
    setErr(null);
    setMsg(null);
    try {
      await fn();
      if (ok) setMsg(ok);
      load();
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <div id="email-drive">
    <Card className="p-5">
      <h2 className="mb-1 flex items-center gap-2 text-base font-semibold text-slate-900">
        <Mail className="h-4 w-4 text-slate-400" aria-hidden /> Email &amp; Drive (company Google account)
      </h2>
      <p className="mb-3 text-sm text-slate-600">
        Used to e-mail plate jobs (CDR files) to printers from the company Gmail; files over 25 MB go to the company
        Google Drive as a link. Free.
      </p>
      {msg && <div className="mb-2"><Alert tone="green">{msg}</Alert></div>}
      {err && <div className="mb-2"><Alert>{err}</Alert></div>}
      {st?.connected ? (
        <div className="space-y-3">
          <p className="flex items-center gap-2 text-sm text-emerald-700">
            <CheckCircle2 className="h-4 w-4" aria-hidden /> Connected as <b>{st.email ?? "the company account"}</b>
          </p>
          <div className="flex flex-wrap gap-2">
            <input value={testTo} onChange={(e) => setTestTo(e.target.value)} placeholder="Send a test e-mail to…"
              className="min-w-[220px] flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <Button variant="secondary" loading={busy === "test"} disabled={!testTo.includes("@")}
              onClick={() => void run("test", () => api("/google/test", { method: "POST", body: { to: testTo } }), `Test e-mail sent to ${testTo}.`)}>
              Send test
            </Button>
            <Button variant="secondary" loading={busy === "off"}
              onClick={() => { if (window.confirm("Disconnect the company Google account? Plate e-mails will stop until it is connected again.")) void run("off", () => api("/google/disconnect", { method: "POST" }), "Disconnected."); }}>
              Disconnect
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-3 text-sm">
          <details className="rounded-lg border border-slate-200 p-3">
            <summary className="cursor-pointer font-medium text-slate-800">One-time setup (about 15 minutes) — steps</summary>
            <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-slate-700">
              <li>Log in to <b>console.cloud.google.com</b> with the <b>company Gmail</b>. Create a project, e.g. &quot;Yes Print CRM&quot;.</li>
              <li>APIs &amp; Services → Library: turn on <b>Gmail API</b> and <b>Google Drive API</b>.</li>
              <li>APIs &amp; Services → OAuth consent screen: User type <b>External</b>, app name &quot;Yes Print CRM&quot;, your e-mail;
                add the company Gmail under <b>Test users</b>; then click <b>Publish app</b> (In production) so the connection doesn&apos;t expire after 7 days.</li>
              <li>APIs &amp; Services → Credentials → Create credentials → <b>OAuth client ID</b> → type <b>Web application</b>.
                Under <b>Authorised redirect URIs</b> add exactly:
                <span className="mt-1 flex items-center gap-2">
                  <code className="select-all break-all rounded bg-slate-100 px-2 py-1 text-xs">{st?.redirect_uri ?? "…"}</code>
                  <button type="button" className="text-slate-500 hover:text-slate-800" aria-label="Copy"
                    onClick={() => void navigator.clipboard?.writeText(st?.redirect_uri ?? "")}><Copy className="h-4 w-4" /></button>
                </span>
              </li>
              <li>Copy the <b>Client ID</b> and <b>Client secret</b> into the boxes below, Save, then click <b>Connect</b>.</li>
              <li>Google shows &quot;Google hasn&apos;t verified this app&quot; — it&apos;s your own app: click <b>Advanced → Go to Yes Print CRM</b>, then <b>Allow</b>.</li>
            </ol>
          </details>
          <input value={cid} onChange={(e) => setCid(e.target.value)} placeholder="Client ID (…apps.googleusercontent.com)"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <input value={secret} onChange={(e) => setSecret(e.target.value)} type="password" autoComplete="off"
            placeholder={st?.has_secret ? "Client secret (saved — type only to change)" : "Client secret"}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" loading={busy === "save"}
              onClick={() => void run("save", () => api("/google/client", { method: "PUT", body: { client_id: cid.trim(), client_secret: secret.trim() || null } }).then(() => setSecret("")), "Saved. Now click Connect.")}>
              Save
            </Button>
            <Button loading={busy === "go"} disabled={!st?.has_secret || !st?.client_id}
              onClick={() => void run("go", async () => { const r = await api<{ url: string }>("/google/connect", { method: "POST" }); window.location.href = r.url; })}>
              Connect company Google account
            </Button>
          </div>
        </div>
      )}
    </Card>
    </div>
  );
}
