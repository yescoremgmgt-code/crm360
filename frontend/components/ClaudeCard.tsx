"use client";

import { Check, Copy, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Badge, Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { claudeService, type ClaudeStatus } from "@/services/settings";

/** Boss-only: connect Claude so tasks can be created by just telling Claude. */
export function ClaudeCard() {
  const [s, setS] = useState<ClaudeStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    claudeService.status().then(setS).catch((e) => setError(errorMessage(e)));
  }, []);

  async function run(fn: () => Promise<ClaudeStatus>) {
    setBusy(true);
    setError(null);
    try {
      setS(await fn());
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    if (!s) return;
    try {
      await navigator.clipboard.writeText(s.connector_url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* clipboard blocked: the address is visible to copy by hand */
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="flex gap-3">
          <Sparkles className="mt-0.5 h-5 w-5 shrink-0 text-navy-700" aria-hidden />
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Claude connection {s && (s.enabled ? <Badge tone="green">On</Badge> : <Badge>Off</Badge>)}
            </h2>
            <p className="text-sm text-slate-500">
              Create tasks by telling Claude, e.g. “Give Hitesh a high-priority task to launch the pharma leads campaign
              by Friday”. Only this Boss account can connect or use it.
            </p>
          </div>
        </div>
        {s && (
          <Button variant={s.enabled ? "secondary" : "primary"} loading={busy} onClick={() => run(() => claudeService.setEnabled(!s.enabled))}>
            {s.enabled ? "Switch off" : "Switch on"}
          </Button>
        )}
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!s ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : (
        <>
          {s.enabled && (
            <ol className="mb-4 list-decimal space-y-1.5 pl-5 text-sm text-slate-700">
              <li>
                In Claude (claude.ai, signed in to <b>your</b> Claude account), open{" "}
                <b>Settings → Connectors → Add custom connector</b>.
              </li>
              <li>
                Name it <b>Yes Print CRM 360</b> and paste this address:
                <div className="mt-1.5 flex items-center gap-2">
                  <code className="min-w-0 flex-1 truncate rounded-md bg-slate-100 px-2 py-1.5 text-xs text-slate-800">
                    {s.connector_url}
                  </code>
                  <Button variant="ghost" onClick={copy} aria-label="Copy connector address">
                    {copied ? <Check className="h-4 w-4 text-emerald-600" /> : <Copy className="h-4 w-4" />}
                  </Button>
                </div>
              </li>
              <li>
                Click <b>Connect</b>. Yes Print CRM 360 opens: log in as the Boss and click <b>Allow</b>.
              </li>
            </ol>
          )}
          {s.enabled && !s.connector_url.startsWith("https://") && (
            <div className="mb-3">
              <Alert tone="amber">
                Claude needs the https address. Add <code>PUBLIC_BASE_URL=https://yescore.dpdns.org</code> to backend\.env
                and restart, or open Settings through your https address.
              </Alert>
            </div>
          )}
          <h3 className="mb-1.5 text-sm font-semibold text-slate-900">Connected</h3>
          {s.connections.length === 0 ? (
            <p className="text-sm text-slate-500">Nothing connected.</p>
          ) : (
            <>
              <ul className="mb-3 divide-y divide-slate-100 text-sm">
                {s.connections.map((c) => (
                  <li key={c.id} className="flex flex-wrap justify-between gap-2 py-2">
                    <span className="font-medium text-slate-900">
                      {c.app} <span className="font-normal text-slate-500">as {c.user}</span>
                    </span>
                    <span className="text-xs text-slate-500">
                      connected {formatDateTime(c.connected_at)}
                      {c.last_used_at ? ` · last used ${formatDateTime(c.last_used_at)}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
              <Button variant="secondary" loading={busy} onClick={() => run(claudeService.disconnect)}>
                Disconnect all
              </Button>
            </>
          )}
        </>
      )}
    </Card>
  );
}
