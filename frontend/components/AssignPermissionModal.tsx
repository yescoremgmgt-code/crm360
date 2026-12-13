"use client";

import { useEffect, useMemo, useState } from "react";

import { Alert, Button, cx, Modal, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { assignPermissionsService, type AssignPermission, type AssignScope } from "@/services/assignPermissions";
import { usersService } from "@/services/users";
import type { Department, User } from "@/types";

const SCOPES: { key: AssignScope; label: string; help: string }[] = [
  { key: "none", label: "Nobody", help: "Can add tasks only for themselves (default)." },
  { key: "selected", label: "Selected people and departments", help: "Only the people and departments you tick. A department includes people who join it later." },
  { key: "everyone", label: "Everyone", help: "Any active employee. Use for senior people only." },
];

/** Boss decides who this employee may assign tasks to. One-way: it doesn't let others assign to them. */
export function AssignPermissionModal({ person, onClose, onSaved }: {
  person: { id: number; full_name: string };
  onClose: () => void;
  onSaved: (p: AssignPermission) => void;
}) {
  const [scope, setScope] = useState<AssignScope>("none");
  const [userIds, setUserIds] = useState<number[]>([]);
  const [deptIds, setDeptIds] = useState<number[]>([]);
  const [people, setPeople] = useState<User[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");

  useEffect(() => {
    Promise.all([assignPermissionsService.get(person.id), usersService.list({ role: "employee" }), usersService.departments()])
      .then(([p, users, depts]) => {
        setScope(p.scope);
        setUserIds(p.user_ids);
        setDeptIds(p.department_ids);
        setPeople(users.filter((u) => u.id !== person.id && u.is_active));
        setDepartments(depts);
        setLoaded(true);
      })
      .catch((e) => setError(errorMessage(e)));
  }, [person.id]);

  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    return t ? people.filter((u) => `${u.full_name} ${u.designation ?? ""} ${u.department?.name ?? ""}`.toLowerCase().includes(t)) : people;
  }, [people, q]);
  const covered = (u: User) => !!u.department && deptIds.includes(u.department.id);
  const toggle = (list: number[], id: number, set: (v: number[]) => void) =>
    set(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await assignPermissionsService.save(person.id, {
        scope,
        user_ids: scope === "selected" ? userIds : [],
        department_ids: scope === "selected" ? deptIds : [],
      }));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      size="lg"
      title={`Who can ${person.full_name} assign tasks to?`}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={busy} disabled={!loaded || (scope === "selected" && userIds.length === 0 && deptIds.length === 0)} onClick={() => void save()}>
            Save permission
          </Button>
        </>
      }
    >
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!loaded ? (
        !error && <Spinner />
      ) : (
        <div className="space-y-4">
          <div className="space-y-2" role="radiogroup" aria-label="Permission">
            {SCOPES.map((s) => (
              <label key={s.key} className={cx("flex cursor-pointer gap-3 rounded-lg border p-3", scope === s.key ? "border-navy-600 bg-navy-50" : "border-slate-200")}>
                <input type="radio" name="scope" className="mt-1" checked={scope === s.key} onChange={() => setScope(s.key)} />
                <span>
                  <span className="block text-sm font-medium text-slate-900">{s.label}</span>
                  <span className="block text-xs text-slate-500">{s.help}</span>
                </span>
              </label>
            ))}
          </div>

          {scope === "selected" && (
            <>
              <fieldset>
                <legend className="mb-1.5 text-sm font-medium text-slate-700">Whole departments</legend>
                <div className="flex flex-wrap gap-2">
                  {departments.map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      aria-pressed={deptIds.includes(d.id)}
                      onClick={() => toggle(deptIds, d.id, setDeptIds)}
                      className={cx("rounded-full border px-3 py-1 text-sm", deptIds.includes(d.id) ? "border-navy-600 bg-navy-600 text-white" : "border-slate-300 text-slate-700 hover:bg-slate-50")}
                    >
                      {d.name}
                    </button>
                  ))}
                  {departments.length === 0 && <span className="text-xs text-slate-500">No departments yet.</span>}
                </div>
              </fieldset>
              <fieldset>
                <legend className="mb-1.5 text-sm font-medium text-slate-700">Individual people</legend>
                <input
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder="Search name, designation or department"
                  aria-label="Search people"
                  className="mb-2 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
                <div className="grid max-h-64 gap-1 overflow-y-auto sm:grid-cols-2">
                  {shown.map((u) => (
                    <label key={u.id} className="flex items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-slate-50">
                      <input
                        type="checkbox"
                        className="h-4 w-4"
                        checked={userIds.includes(u.id) || covered(u)}
                        disabled={covered(u)}
                        onChange={() => toggle(userIds, u.id, setUserIds)}
                      />
                      <span className="min-w-0">
                        <span className="block truncate text-slate-900">{u.full_name}</span>
                        <span className="block truncate text-xs text-slate-500">
                          {[u.designation, u.department?.name].filter(Boolean).join(" · ") || "—"}
                          {covered(u) ? " · via department" : ""}
                        </span>
                      </span>
                    </label>
                  ))}
                </div>
              </fieldset>
            </>
          )}
          <p className="text-xs text-slate-500">
            This works one way: it doesn&apos;t let those people assign tasks to {person.full_name}. Nobody can assign tasks
            to the Boss. You are notified of every task they assign, their work needs their approval and then yours, and
            every change to this permission is kept in the Activity Logs.
          </p>
        </div>
      )}
    </Modal>
  );
}
