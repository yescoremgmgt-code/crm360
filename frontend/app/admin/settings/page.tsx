"use client";

import { Building2, Database, HardDriveDownload, KeyRound, Pencil, Plus, RefreshCw, Server } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AppearanceCard } from "@/components/AppearanceCard";
import { AssignPermissionsCard } from "@/components/AssignPermissionsCard";
import { LeadQualitySettingsCard } from "@/components/LeadQualitySettingsCard";
import { LeadReportSettingsCard } from "@/components/LeadReportSettingsCard";
import { BillingSettingsCard } from "@/components/bills/BillingSettingsCard";
import { VoiceTasksCard } from "@/components/VoiceTasksCard";
import { formatSize } from "@/components/AttachmentsSection";
import { useAuth } from "@/components/AuthProvider";
import { ClaudeCard } from "@/components/ClaudeCard";
import { OrderTargetsCard } from "@/components/OrderTargetsCard";
import { OrderWarningsCard } from "@/components/OrderWarningsCard";
import { DesktopAlertsCard } from "@/components/DesktopAlertsCard";
import { GoogleConnectCard } from "@/components/GoogleConnectCard";
import { PushCard } from "@/components/PushCard";
import { SessionsCard } from "@/components/SessionsCard";
import { Alert, Avatar, Badge, Button, Card, Field, Modal, PageHeader, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { settingsService, type DepartmentRow, type SystemStatus } from "@/services/settings";

export default function SettingsPage() {
  const { user } = useAuth();

  return (
    <>
      <PageHeader title="Settings" subtitle="Your account, departments, system health and backups" />
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="space-y-5">
          {user && (
            <Card className="p-5">
              <h2 className="mb-4 text-base font-semibold text-slate-900">My account</h2>
              <div className="flex items-center gap-4">
                <Avatar name={user.full_name} color={user.avatar_color} size="lg" />
                <div className="min-w-0 flex-1">
                  <div className="font-semibold text-slate-900">{user.full_name}</div>
                  <div className="text-sm text-slate-500">
                    @{user.username} · {user.designation ?? "Admin"}
                  </div>
                  <div className="text-xs text-slate-500">Last login {formatDateTime(user.last_login_at)}</div>
                </div>
              </div>
              <Link
                href="/change-password"
                className="mt-4 inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                <KeyRound className="h-4 w-4" aria-hidden /> Change password
              </Link>
            </Card>
          )}
          <PushCard />
          <DesktopAlertsCard />
          <GoogleConnectCard />
          <AppearanceCard />
          <SessionsCard />
        </div>
        <div className="space-y-5">
          <AssignPermissionsCard />
          <VoiceTasksCard />
          <LeadReportSettingsCard />
          <LeadQualitySettingsCard />
          <ClaudeCard />
          <OrderWarningsCard />
          <OrderTargetsCard />
          <BillingSettingsCard />
          <SystemCard />
          <DepartmentsCard />
        </div>
      </div>
    </>
  );
}

// ----------------------------------------------------------------------------- system + backups

function SystemCard() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [backingUp, setBackingUp] = useState(false);

  const load = useCallback(() => {
    settingsService.status().then(setStatus).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  async function backup() {
    setBackingUp(true);
    setError(null);
    setNotice(null);
    try {
      const b = await settingsService.backup();
      setNotice(`Backup ${b.name} saved (${formatSize(b.database_bytes + b.files_bytes)}).`);
      load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBackingUp(false);
    }
  }

  const ageHours = status?.last_backup_at
    ? (Date.now() - new Date(status.last_backup_at).getTime()) / 3_600_000
    : null;

  return (
    <Card className="p-5">
      <div className="mb-4 flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <Server className="h-4 w-4 text-slate-400" aria-hidden /> System
        </h2>
        <Button variant="ghost" onClick={load} aria-label="Refresh system status">
          <RefreshCw className="h-4 w-4" aria-hidden />
        </Button>
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {notice && <div className="mb-3"><Alert tone="green">{notice}</Alert></div>}
      {!status ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : (
        <>
          {!status.secure_cookies && status.environment === "production" && (
            <div className="mb-3">
              <Alert tone="amber">Secure cookies are off. Set COOKIE_SECURE=true when serving over HTTPS.</Alert>
            </div>
          )}
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 text-sm">
            <Stat label="Version" value={`v${status.version} · ${status.environment}`} />
            <Stat label="Server" value={status.server?.host ?? "—"} />
            <Stat label="Time zone" value={status.timezone} />
            <Stat label="Database" value={`PostgreSQL ${status.postgres_version ?? "?"}`} />
            <Stat label="Database size" value={status.database_bytes != null ? formatSize(status.database_bytes) : "—"} />
            <Stat label="Uploaded files" value={`${status.storage_files} · ${formatSize(status.storage_bytes)}`} />
            <Stat label="Online now" value={`${status.online_users} people · ${status.live_connections} tabs`} />
            <Stat label="People" value={String(status.counts.users)} />
            <Stat label="Tasks" value={String(status.counts.tasks)} />
            <Stat label="Messages" value={String(status.counts.messages)} />
            <Stat label="Attachments" value={String(status.counts.files)} />
          </dl>

          <div className="mt-5 border-t border-slate-100 pt-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <Database className="h-4 w-4 text-slate-400" aria-hidden /> Backups
                </h3>
                <p className="text-xs text-slate-500">
                  Last backup: {status.last_backup_at ? formatDateTime(status.last_backup_at) : "never"}
                  {ageHours != null && ageHours > 36 && <span className="text-amber-700"> — over a day old</span>}
                </p>
              </div>
              <Button onClick={backup} loading={backingUp} disabled={!status.pg_dump_found}>
                <HardDriveDownload className="h-4 w-4" aria-hidden /> Back up now
              </Button>
            </div>
            {!status.pg_dump_found && (
              <div className="mb-3">
                <Alert tone="amber">pg_dump was not found on this computer, so backups can&apos;t run.</Alert>
              </div>
            )}
            {status.backups.length === 0 ? (
              <p className="text-sm text-slate-500">No backups yet.</p>
            ) : (
              <ul className="divide-y divide-slate-100 text-sm">
                {status.backups.map((b) => (
                  <li key={b.name} className="flex items-center justify-between gap-3 py-2">
                    <span className="font-mono text-xs text-slate-700">{b.name}</span>
                    <span className="text-xs text-slate-500">
                      {formatDateTime(b.created_at)} · {b.kind === "update" ? "before update · database " + formatSize(b.database_bytes) : `${formatSize(b.database_bytes + b.files_bytes)} new${b.files_total_bytes ? ` (files ${formatSize(b.files_total_bytes)})` : ""}`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {status.disk && (
              <p className="mt-3 text-xs text-slate-600">
                Disk: {formatSize(status.disk.disk_used)} used of {formatSize(status.disk.disk_total)} ·{" "}
                <span className={status.disk.disk_free / status.disk.disk_total < 0.15 ? "font-semibold text-red-600" : ""}>
                  {formatSize(status.disk.disk_free)} free
                </span>{" "}
                · uploaded files {formatSize(status.storage_bytes)} · backups {formatSize(status.disk.backups_bytes)}
              </p>
            )}
            <p className="mt-2 text-xs text-slate-500">
              Every night at 9:30 PM: the database plus the uploaded files as they were that day. Files that haven&apos;t
              changed are not stored again, so 14 days of history take little extra space. Updates make a database-only
              backup first (5 kept). Restore on the server with{" "}
              <span className="font-mono">deploy/vps/restore-backup.sh</span>.
            </p>
          </div>
        </>
      )}
    </Card>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="font-medium text-slate-900">{value}</dd>
    </div>
  );
}

// ----------------------------------------------------------------------------- departments

function DepartmentsCard() {
  const [rows, setRows] = useState<DepartmentRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<DepartmentRow | "new" | null>(null);

  const load = useCallback(() => {
    settingsService.departments().then(setRows).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  return (
    <Card className="p-5">
      <div className="mb-4 flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <Building2 className="h-4 w-4 text-slate-400" aria-hidden /> Departments
        </h2>
        <Button variant="secondary" onClick={() => setEditing("new")}>
          <Plus className="h-4 w-4" aria-hidden /> Add
        </Button>
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!rows ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-slate-500">No departments yet.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {rows.map((d) => (
            <li key={d.id} className="flex items-center gap-3 py-2.5">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 text-sm font-medium text-slate-900">
                  {d.name} <Badge>{d.code}</Badge>
                </div>
                {d.description && <div className="truncate text-xs text-slate-500">{d.description}</div>}
              </div>
              <span className="text-xs text-slate-500">
                {d.people} {d.people === 1 ? "person" : "people"}
              </span>
              <Button variant="ghost" onClick={() => setEditing(d)} aria-label={`Edit ${d.name}`}>
                <Pencil className="h-4 w-4" aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <DepartmentModal
          dept={editing === "new" ? null : editing}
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

function DepartmentModal({
  dept,
  onClose,
  onSaved,
}: {
  dept: DepartmentRow | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(dept?.name ?? "");
  const [code, setCode] = useState(dept?.code ?? "");
  const [description, setDescription] = useState(dept?.description ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (name.trim().length < 2) return setError("Name must be at least 2 characters.");
    setSaving(true);
    setError(null);
    const input = { name: name.trim(), code: code.trim() || null, description: description.trim() || null };
    try {
      if (dept) await settingsService.updateDepartment(dept.id, input);
      else await settingsService.createDepartment(input);
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  }

  return (
    <Modal
      open
      title={dept ? "Edit department" : "New department"}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="dept-form" loading={saving}>
            Save
          </Button>
        </>
      }
    >
      <form id="dept-form" onSubmit={submit} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Name" name="dept-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required />
        <Field
          label="Short code"
          name="dept-code"
          value={code}
          onChange={(e) => setCode(e.target.value.toUpperCase())}
          maxLength={32}
          disabled={!!dept}
          hint={dept ? "The code can't be changed once created." : "Optional — made from the name if left empty."}
        />
        <TextAreaField
          label="Description"
          name="dept-description"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          maxLength={1000}
        />
      </form>
    </Modal>
  );
}
