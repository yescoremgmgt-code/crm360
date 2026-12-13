"use client";

import { Laptop, LogOut } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { settingsService, type SessionInfo } from "@/services/settings";

/** Where am I signed in? — lets any user sign out lost or old devices. */
export function SessionsCard() {
  const [rows, setRows] = useState<SessionInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | "all" | null>(null);

  const load = useCallback(() => {
    settingsService.sessions().then(setRows).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  async function revoke(id: number | "all") {
    setBusy(id);
    setError(null);
    try {
      if (id === "all") await settingsService.revokeOthers();
      else await settingsService.revokeSession(id);
      load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  const others = rows?.filter((r) => !r.current).length ?? 0;

  return (
    <Card className="p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Signed-in devices</h2>
          <p className="text-sm text-slate-500">Sign out any device you don&apos;t recognise.</p>
        </div>
        {others > 0 && (
          <Button variant="secondary" loading={busy === "all"} onClick={() => revoke("all")}>
            <LogOut className="h-4 w-4" aria-hidden /> Sign out all others
          </Button>
        )}
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!rows ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {rows.map((s) => (
            <li key={s.id} className="flex items-center gap-3 py-3">
              <Laptop className="h-5 w-5 shrink-0 text-slate-400" aria-hidden />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-slate-900">
                  {s.device}
                  {s.current && <Badge tone="green">This device</Badge>}
                </div>
                <div className="text-xs text-slate-500">
                  {s.ip_address ?? "Unknown IP"} · signed in {formatDateTime(s.created_at)} · last active{" "}
                  {formatDateTime(s.last_seen_at ?? s.created_at)}
                </div>
              </div>
              {!s.current && (
                <Button variant="ghost" loading={busy === s.id} onClick={() => revoke(s.id)}>
                  Sign out
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
