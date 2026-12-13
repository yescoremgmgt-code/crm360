"use client";

import { UserPlus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { AssignPermissionModal } from "@/components/AssignPermissionModal";
import { Alert, Badge, Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { assignPermissionsService, type AssignOverviewRow } from "@/services/assignPermissions";

/** Settings: who can assign tasks to whom, on one screen. */
export function AssignPermissionsCard() {
  const [rows, setRows] = useState<AssignOverviewRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<AssignOverviewRow | null>(null);
  const [showAll, setShowAll] = useState(false);

  const load = useCallback(() => {
    assignPermissionsService.overview().then(setRows).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  const allowed = rows?.filter((r) => r.scope !== "none") ?? [];
  const list = showAll ? rows ?? [] : allowed;

  return (
    <Card className="p-5">
      <h2 className="mb-1 flex items-center gap-2 text-base font-semibold text-slate-900">
        <UserPlus className="h-4 w-4 text-slate-400" aria-hidden /> Task assignment permissions
      </h2>
      <p className="mb-3 text-sm text-slate-500">
        Who can assign tasks to other employees. Everyone else can only add tasks for themselves. You get a notification
        for every task they assign, and their work is approved by them first and then by you.
      </p>
      {error && <Alert>{error}</Alert>}
      {rows && (
        <>
          {list.length === 0 ? (
            <p className="rounded-lg bg-slate-50 px-3 py-4 text-center text-sm text-slate-500">
              Nobody can assign tasks to others yet. Click “Show all employees” to give someone permission.
            </p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {list.map((r) => (
                <li key={r.user_id} className="flex items-center justify-between gap-3 py-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 text-sm font-medium text-slate-900">
                      {r.full_name}
                      {!r.is_active && <Badge tone="slate">Deactivated</Badge>}
                    </div>
                    <div className="truncate text-xs text-slate-500">
                      {r.scope === "none" ? "Own tasks only" : `Can assign to: ${r.summary}`}
                    </div>
                  </div>
                  <Button variant="secondary" className="shrink-0 px-2.5 py-1.5" onClick={() => setEditing(r)}>
                    Change
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <button className="mt-3 text-sm font-medium text-navy-700 hover:underline" onClick={() => setShowAll((s) => !s)}>
            {showAll ? "Show only people with permission" : `Show all employees (${rows.length})`}
          </button>
        </>
      )}
      {editing && (
        <AssignPermissionModal
          person={{ id: editing.user_id, full_name: editing.full_name }}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            load();
          }}
        />
      )}
    </Card>
  );
}
