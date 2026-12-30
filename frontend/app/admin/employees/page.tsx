"use client";

import type { RefObject } from "react";
import { Check, Copy, KeyRound, Pencil, Plus, Power, Search, UserPlus } from "lucide-react";
import Link from "next/link";
import { useMemo, useState, type FormEvent } from "react";

import { AssignPermissionModal } from "@/components/AssignPermissionModal";
import { VoiceBox } from "@/components/VoiceBox";
import { Alert, Avatar, Badge, Button, Card, Field, Modal, PageHeader, SelectField, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { ApiError, errorMessage } from "@/lib/api";
import { formatDateTime, timeAgo } from "@/lib/format";
import { usersService } from "@/services/users";
import type { Department, EmployeeInput, User } from "@/types";

type FormState = {
  full_name: string;
  username: string;
  email: string;
  phone: string;
  designation: string;
  department_id: string;
  temporary_password: string;
  work_roles: string[];
};

/** Work roles for the Sales Order workflow (same keys as the server). */
const WORK_ROLES: [string, string][] = [
  ["salesperson", "Salesperson"],
  ["management", "Management approver"],
  ["design_escalation", "Design escalation approver"],
  ["designer", "Designer"],
  ["designer_incharge", "Designer In-charge (reassigns design jobs, designers' attendance)"], // v2.52
  ["plate_designer", "Plate designer (makes plate proofs, Plates board, sends plate e-mail)"], // v2.97
  ["plate", "Plate processing (approves final copies, like Lallan Sir)"],
  ["analytics", "Analytics (sees the order Analytics page)"], // v2.83
  ["printing", "Printing"],
  ["paper", "Paper arrangement"],
  ["lamination", "Lamination"],
  ["creasing_diecut", "Creasing & die cutting"],
  ["pocklet_clipping", "Pocklet & clipping"],
  ["packaging_incharge", "Packaging In-charge"],
  ["dispatch", "Dispatch"],
  ["accounts", "Accounts (verifies payment proofs)"],
  ["bank_statements", "Uploads bank statements"],
];

const EMPTY_FORM: FormState = {
  full_name: "",
  username: "",
  email: "",
  phone: "",
  designation: "",
  department_id: "",
  temporary_password: "",
  work_roles: [],
};

function suggestUsername(fullName: string) {
  return fullName.trim().toLowerCase().replace(/[^a-z0-9]+/g, ".").replace(/^\.+|\.+$/g, "").slice(0, 50);
}

export default function EmployeesPage() {
  const users = useAsync(() => usersService.list());
  const departments = useAsync(() => usersService.departments());
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<User | "new" | null>(null);
  const [credential, setCredential] = useState<{ user: User; password: string; reason: string } | null>(null);
  const [confirm, setConfirm] = useState<{ user: User; kind: "reset" | "toggle" } | null>(null);
  const [assigning, setAssigning] = useState<User | null>(null);
  const [busy, setBusy] = useState(false);
  const [pageError, setPageError] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = users.data ?? [];
    if (!q) return list;
    return list.filter((u) =>
      [u.full_name, u.username, u.designation ?? "", u.department?.name ?? ""].some((v) => v.toLowerCase().includes(q)),
    );
  }, [users.data, query]);

  function replaceUser(updated: User) {
    users.setData((prev) => (prev ?? []).map((u) => (u.id === updated.id ? updated : u)));
  }

  async function runConfirm() {
    if (!confirm) return;
    setBusy(true);
    setPageError(null);
    try {
      if (confirm.kind === "reset") {
        const res = await usersService.resetPassword(confirm.user.id);
        replaceUser(res.user);
        setCredential({ user: res.user, password: res.temporary_password, reason: "Password reset" });
      } else {
        replaceUser(await usersService.setActive(confirm.user.id, !confirm.user.is_active));
      }
      setConfirm(null);
    } catch (err) {
      setPageError(errorMessage(err));
      setConfirm(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Employee Management"
        subtitle="Create accounts, update details, reset passwords and control access"
        actions={
          <Button onClick={() => setEditing("new")}>
            <Plus className="h-4 w-4" aria-hidden /> Add employee
          </Button>
        }
      />

      {pageError && (
        <div className="mb-4">
          <Alert>{pageError}</Alert>
        </div>
      )}

      <Card>
        <div className="border-b border-slate-200 p-3">
          <VoiceBox
            className="max-w-sm"
            render={(ref, pad) => (
              <>
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
                <input
                  ref={ref as RefObject<HTMLInputElement>}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search name, username, designation…"
                  className={`w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-navy-500 focus:outline-none focus:ring-2 focus:ring-navy-100 ${pad}`}
                />
              </>
            )}
          />
        </div>

        {users.loading ? (
          <Spinner />
        ) : users.error ? (
          <div className="p-4">
            <Alert>{users.error}</Alert>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-medium uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3">Employee</th>
                  <th className="px-4 py-3">Username</th>
                  <th className="px-4 py-3">Department</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Last login</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filtered.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50/60">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <Avatar name={u.full_name} color={u.avatar_color} size="sm" />
                        <div>
                          {u.role === "employee" ? (
                            <Link href={`/admin/team/${u.slug}`} className="font-medium text-slate-900 hover:underline">
                              {u.full_name}
                            </Link>
                          ) : (
                            <span className="font-medium text-slate-900">{u.full_name}</span>
                          )}
                          <div className="text-xs text-slate-500">{u.designation ?? "—"}</div>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-700">{u.username}</td>
                    <td className="px-4 py-3 text-slate-600">{u.department?.name ?? "—"}</td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {u.role === "admin" && <Badge tone="navy">Admin</Badge>}
                        {u.is_active ? <Badge tone="green">Active</Badge> : <Badge tone="red">Inactive</Badge>}
                        {u.must_change_password && <Badge tone="amber">Temp password</Badge>}
                        {u.assign_scope && u.assign_scope !== "none" && (
                          <Badge tone="navy">{u.assign_scope === "everyone" ? "Assigns to everyone" : "Assigns tasks"}</Badge>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-600" title={formatDateTime(u.last_login_at)}>
                      {timeAgo(u.last_login_at)}
                    </td>
                    <td className="px-4 py-3">
                      {u.role === "employee" && (
                        <div className="flex justify-end gap-1">
                          <IconButton label="Edit details" onClick={() => setEditing(u)} icon={Pencil} />
                          <IconButton label="Who can they assign tasks to?" onClick={() => setAssigning(u)} icon={UserPlus} />
                          <IconButton label="Reset password" onClick={() => setConfirm({ user: u, kind: "reset" })} icon={KeyRound} />
                          <IconButton
                            label={u.is_active ? "Deactivate" : "Activate"}
                            onClick={() => setConfirm({ user: u, kind: "toggle" })}
                            icon={Power}
                            danger={u.is_active}
                          />
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
                {filtered.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                      No matching accounts.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {editing && (
        <EmployeeForm
          user={editing === "new" ? null : editing}
          departments={departments.data ?? []}
          onClose={() => setEditing(null)}
          onCreated={(user, password) => {
            users.setData((prev) => [...(prev ?? []), user]);
            setEditing(null);
            setCredential({ user, password, reason: "Account created" });
          }}
          onUpdated={(user) => {
            replaceUser(user);
            setEditing(null);
          }}
        />
      )}

      {assigning && (
        <AssignPermissionModal
          person={assigning}
          onClose={() => setAssigning(null)}
          onSaved={(p) => {
            replaceUser({ ...assigning, assign_scope: p.scope });
            setAssigning(null);
          }}
        />
      )}

      <Modal
        open={!!confirm}
        title={confirm?.kind === "reset" ? "Reset password?" : confirm?.user.is_active ? "Deactivate account?" : "Activate account?"}
        onClose={() => setConfirm(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirm(null)}>
              Cancel
            </Button>
            <Button
              variant={confirm?.kind === "toggle" && confirm.user.is_active ? "danger" : "primary"}
              loading={busy}
              onClick={() => void runConfirm()}
            >
              Confirm
            </Button>
          </>
        }
      >
        {confirm?.kind === "reset" ? (
          <p className="text-sm text-slate-600">
            A new temporary password will be generated for <strong>{confirm.user.full_name}</strong>. They will be
            signed out everywhere and must set a new password at their next login.
          </p>
        ) : confirm ? (
          <p className="text-sm text-slate-600">
            {confirm.user.is_active
              ? `${confirm.user.full_name} will be signed out immediately and will not be able to log in. Their tasks and history are kept.`
              : `${confirm.user.full_name} will be able to log in again.`}
          </p>
        ) : null}
      </Modal>

      <CredentialModal credential={credential} onClose={() => setCredential(null)} />
    </>
  );
}

function IconButton({
  label,
  onClick,
  icon: Icon,
  danger = false,
}: {
  label: string;
  onClick: () => void;
  icon: typeof Pencil;
  danger?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      title={label}
      aria-label={label}
      className={`rounded-md p-1.5 ${danger ? "text-red-500 hover:bg-red-50" : "text-slate-500 hover:bg-slate-100 hover:text-slate-700"}`}
    >
      <Icon className="h-4 w-4" />
    </button>
  );
}

function EmployeeForm({
  user,
  departments,
  onClose,
  onCreated,
  onUpdated,
}: {
  user: User | null;
  departments: Department[];
  onClose: () => void;
  onCreated: (user: User, password: string) => void;
  onUpdated: (user: User) => void;
}) {
  const [form, setForm] = useState<FormState>(
    user
      ? {
          full_name: user.full_name,
          username: user.username,
          email: user.email ?? "",
          phone: user.phone ?? "",
          designation: user.designation ?? "",
          department_id: user.department ? String(user.department.id) : "",
          temporary_password: "",
          work_roles: user.work_roles ?? [],
        }
      : EMPTY_FORM,
  );
  const [usernameTouched, setUsernameTouched] = useState(!!user);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<{ field?: string | null; message: string } | null>(null);

  function toggleRole(role: string, on: boolean) {
    setForm((f) => ({ ...f, work_roles: on ? [...f.work_roles, role] : f.work_roles.filter((r) => r !== role) }));
  }

  function set<K extends Exclude<keyof FormState, "work_roles">>(key: K, value: string) {
    setForm((f) => {
      const next = { ...f, [key]: value };
      if (key === "full_name" && !usernameTouched) next.username = suggestUsername(value);
      return next;
    });
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    const payload: EmployeeInput = {
      full_name: form.full_name.trim(),
      username: form.username.trim().toLowerCase(),
      email: form.email.trim() || null,
      phone: form.phone.trim() || null,
      designation: form.designation.trim() || null,
      department_id: form.department_id ? Number(form.department_id) : null,
      work_roles: form.work_roles,
    };
    try {
      if (user) {
        onUpdated(await usersService.update(user.id, payload));
      } else {
        const res = await usersService.create({ ...payload, temporary_password: form.temporary_password || null });
        onCreated(res.user, res.temporary_password);
      }
    } catch (err) {
      const field = err instanceof ApiError ? err.field ?? err.fields?.[0]?.field : null;
      setError({ field, message: errorMessage(err) });
    } finally {
      setSaving(false);
    }
  }

  const fieldError = (name: string) => (error?.field === name ? error.message : null);

  return (
    <Modal
      open
      title={user ? `Edit ${user.full_name}` : "Add employee"}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="employee-form" loading={saving} disabled={!form.full_name || !form.username}>
            {user ? "Save changes" : "Create account"}
          </Button>
        </>
      }
    >
      <form id="employee-form" onSubmit={onSubmit} className="space-y-4">
        {error && !["full_name", "username", "email", "temporary_password"].includes(error.field ?? "") && (
          <Alert>{error.message}</Alert>
        )}
        <Field label="Full name" name="full_name" value={form.full_name} onChange={(e) => set("full_name", e.target.value)} error={fieldError("full_name")} required />
        <Field
          label="Username"
          name="username"
          value={form.username}
          onChange={(e) => {
            setUsernameTouched(true);
            set("username", e.target.value);
          }}
          hint="Lowercase letters, numbers, dot, dash or underscore. Used to log in."
          error={fieldError("username")}
          autoCapitalize="none"
          spellCheck={false}
          required
        />
        <Field label="Designation" name="designation" value={form.designation} onChange={(e) => set("designation", e.target.value)} />
        <SelectField
          label="Department"
          name="department_id"
          value={form.department_id}
          onChange={(v) => set("department_id", v)}
          options={[{ value: "", label: "— None —" }, ...departments.map((d) => ({ value: String(d.id), label: d.name }))]}
        />
        <fieldset className="rounded-lg border border-slate-200 p-3">
          <legend className="px-1 text-sm font-medium text-slate-700">Work roles in Sales Orders</legend>
          <p className="mb-2 text-xs text-slate-500">What this person does from sales order to dispatch. Tick all that apply.</p>
          <div className="grid gap-x-4 gap-y-1.5 sm:grid-cols-2">
            {WORK_ROLES.map(([key, label]) => (
              <label key={key} className="flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-slate-300"
                  checked={form.work_roles.includes(key)}
                  onChange={(e) => toggleRole(key, e.target.checked)}
                />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset className="rounded-lg border border-slate-200 p-3">
          <legend className="px-1 text-sm font-medium text-slate-700">Daily reports</legend>
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 rounded border-slate-300"
              checked={form.work_roles.includes("lead_reporter")}
              onChange={(e) => toggleRole("lead_reporter", e.target.checked)}
            />
            <span>
              Fills the <b>daily lead report</b> (leads and ad spend per platform)
              <span className="block text-xs text-slate-500">Adds &quot;Lead Report&quot; to their menu, with a reminder before the due time.</span>
            </span>
          </label>
          {/* v2.106 */}
          <label className="mt-2 flex items-start gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 rounded border-slate-300"
              checked={form.work_roles.includes("ad_sets_manager")}
              onChange={(e) => toggleRole("ad_sets_manager", e.target.checked)}
            />
            <span>
              <b>Creates and edits ad sets</b> (daily budget, targeting, reel links)
              <span className="block text-xs text-slate-500">Adds &quot;Ad sets&quot; to their menu.</span>
            </span>
          </label>
          <label className="mt-2 flex items-start gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 rounded border-slate-300"
              checked={form.work_roles.includes("lead_quality")}
              onChange={(e) => toggleRole("lead_quality", e.target.checked)}
            />
            <span>
              Fills the <b>daily lead quality report</b> (leads analysed and quality per ad set)
              <span className="block text-xs text-slate-500">Adds &quot;Lead quality&quot; to their menu, with a reminder before the time you set in Settings.</span>
            </span>
          </label>
        </fieldset>
        <fieldset className="rounded-lg border border-slate-200 p-3">
          <legend className="px-1 text-sm font-medium text-slate-700">Video editing</legend>
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 rounded border-slate-300"
              checked={form.work_roles.includes("video_editor")}
              onChange={(e) => toggleRole("video_editor", e.target.checked)}
            />
            <span>
              <b>Video Editor</b>
              <span className="block text-xs text-slate-500">Adds &quot;Video Jobs&quot; to their menu: jobs by client, big file uploads, and verification by the person who gave the job.</span>
            </span>
          </label>
        </fieldset>
        <fieldset className="rounded-lg border border-slate-200 p-3">
          <legend className="px-1 text-sm font-medium text-slate-700">Digital design (marketing)</legend>
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 rounded border-slate-300"
              checked={form.work_roles.includes("graphic_designer")}
              onChange={(e) => toggleRole("graphic_designer", e.target.checked)}
            />
            <span>
              <b>Digital Designer</b>
              <span className="block text-xs text-slate-500">Adds &quot;Graphic Jobs&quot; to their menu: one job per design, approval by the assignee and then the client, and posting from Marketing. Doesn&apos;t get sales order jobs — leave &quot;Designer&quot; unticked for that.</span>
            </span>
          </label>
        </fieldset>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Email (optional)" name="email" type="email" value={form.email} onChange={(e) => set("email", e.target.value)} error={fieldError("email")} />
          <Field label="Phone (optional)" name="phone" value={form.phone} onChange={(e) => set("phone", e.target.value)} />
        </div>
        {!user && (
          <Field
            label="Temporary password (optional)"
            name="temporary_password"
            type="text"
            value={form.temporary_password}
            onChange={(e) => set("temporary_password", e.target.value)}
            hint="Leave blank to generate a strong one. The employee must change it at first login."
            error={fieldError("temporary_password")}
            autoComplete="off"
          />
        )}
      </form>
    </Modal>
  );
}

function CredentialModal({
  credential,
  onClose,
}: {
  credential: { user: User; password: string; reason: string } | null;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);
  if (!credential) return null;
  const text = `Yes Print CRM 360 login\nUsername: ${credential.user.username}\nTemporary password: ${credential.password}`;

  return (
    <Modal
      open
      title={`${credential.reason} — ${credential.user.full_name}`}
      onClose={() => {
        setCopied(false);
        onClose();
      }}
      footer={<Button onClick={onClose}>Done</Button>}
    >
      <Alert tone="amber">
        This temporary password is shown <strong>only once</strong>. Share it privately; the employee must change it at first login.
      </Alert>
      <div className="mt-4 space-y-2 rounded-lg bg-slate-50 p-4 font-mono text-sm">
        <div>
          <span className="text-slate-500">Username: </span>
          {credential.user.username}
        </div>
        <div>
          <span className="text-slate-500">Password: </span>
          <span className="font-semibold">{credential.password}</span>
        </div>
      </div>
      <Button
        variant="secondary"
        className="mt-3"
        onClick={() => {
          void navigator.clipboard?.writeText(text).then(() => setCopied(true));
        }}
      >
        {copied ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
        {copied ? "Copied" : "Copy login details"}
      </Button>
    </Modal>
  );
}
