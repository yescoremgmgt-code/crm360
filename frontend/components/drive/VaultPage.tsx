"use client";

import { Copy, Eye, EyeOff, KeyRound, Pencil, Plus, Search, Share2, Trash2, Wand2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { Alert, Badge, Button, Card, Field, Modal, PageHeader, SelectField, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { driveService, vaultService, type AccessRow, type VaultEntry, type VaultLogRow } from "@/services/driveVault";

const LOCK_AFTER_MS = 30_000; // a shown password hides itself again after 30 s

/** v2.17: Password Vault. Everyone: own logins + those shared with them. The Boss: everyone's, sharing, activity. */
export function VaultPage() {
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [ownerFilter, setOwnerFilter] = useState("");
  const [q, setQ] = useState("");
  const [items, setItems] = useState<VaultEntry[] | null>(null);
  const [isBoss, setIsBoss] = useState(false);
  const [people, setPeople] = useState<AccessRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [shown, setShown] = useState<Record<number, { password: string | null; notes: string | null }>>({});
  const [copied, setCopied] = useState<string | null>(null);
  const [edit, setEdit] = useState<VaultEntry | "new" | null>(null);
  const [sharing, setSharing] = useState<VaultEntry | null>(null);
  const [log, setLog] = useState<VaultLogRow[] | null>(null);
  const timers = useRef<Record<number, ReturnType<typeof setTimeout>>>({});

  const load = useCallback(() => {
    vaultService.list({ q: q.trim() || undefined, scope, owner_id: ownerFilter ? Number(ownerFilter) : null })
      .then((r) => { setItems(r.items); setIsBoss(r.is_boss); setError(null); })
      .catch((e) => setError(errorMessage(e)));
  }, [q, scope, ownerFilter]);
  useEffect(() => {
    const t = setTimeout(load, q ? 300 : 0);
    return () => clearTimeout(t);
  }, [load, q]);
  useEffect(() => {
    if (isBoss) driveService.people().then(setPeople).catch(() => undefined);
  }, [isBoss]);
  useEffect(() => () => Object.values(timers.current).forEach(clearTimeout), []);

  async function show(e: VaultEntry) {
    if (shown[e.id]) {
      setShown((p) => { const n = { ...p }; delete n[e.id]; return n; });
      return;
    }
    try {
      const r = await vaultService.reveal(e.id, "view");
      setShown((p) => ({ ...p, [e.id]: { password: r.password, notes: r.notes } }));
      clearTimeout(timers.current[e.id]);
      timers.current[e.id] = setTimeout(() => setShown((p) => { const n = { ...p }; delete n[e.id]; return n; }), LOCK_AFTER_MS);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function copy(e: VaultEntry, what: "username" | "password") {
    try {
      const text = what === "username" ? (e.username ?? "") : ((await vaultService.reveal(e.id, "copy")).password ?? "");
      await navigator.clipboard.writeText(text);
      setCopied(`${e.id}-${what}`);
      setTimeout(() => setCopied(null), 1500);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  if (error && !items) return <Alert>{error}</Alert>;
  if (!items) return <Spinner />;

  return (
    <>
      <PageHeader
        title="Password Vault"
        subtitle={isBoss ? "Every saved login, encrypted. You can see, share and recover all of them." : "Your saved logins and the ones shared with you. Encrypted on the server."}
        actions={
          <div className="flex gap-2">
            {isBoss && <Button variant="secondary" onClick={() => vaultService.log().then(setLog).catch((e) => setError(errorMessage(e)))}>Activity</Button>}
            <Button onClick={() => setEdit("new")}><Plus className="mr-1 h-4 w-4" aria-hidden /> Add login</Button>
          </div>
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        {isBoss && (
          <div className="flex rounded-lg ring-1 ring-slate-300">
            {(["mine", "all"] as const).map((s) => (
              <button key={s} type="button" onClick={() => setScope(s)}
                className={`px-3 py-2 text-sm ${scope === s ? "bg-navy-800 text-white" : "bg-white text-slate-700"} ${s === "mine" ? "rounded-l-lg" : "rounded-r-lg"}`}>
                {s === "mine" ? "My logins" : "Everyone's logins"}
              </button>
            ))}
          </div>
        )}
        {isBoss && scope === "all" && (
          <select value={ownerFilter} onChange={(e) => setOwnerFilter(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">All people</option>
            {people.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
          </select>
        )}
        <div className="relative min-w-[14rem] flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name or website"
            className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm" />
        </div>
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}

      {items.length === 0 ? (
        <Card className="p-10 text-center text-sm text-slate-500">
          <KeyRound className="mx-auto mb-2 h-6 w-6 text-slate-300" aria-hidden />
          No saved logins yet. Click <b>Add login</b>.
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {items.map((e) => {
            const s = shown[e.id];
            return (
              <Card key={e.id} className="p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-slate-900">{e.title}</p>
                    {e.website && (
                      <a href={/^https?:\/\//.test(e.website) ? e.website : `https://${e.website}`} target="_blank" rel="noreferrer noopener"
                        className="block truncate text-xs text-navy-700 hover:underline">{e.website}</a>
                    )}
                    <div className="mt-1 flex flex-wrap gap-1">
                      {!e.mine && <Badge tone="slate">{e.shared_with_me ? `Shared by Boss · ${e.owner.full_name}'s` : `${e.owner.full_name}'s`}</Badge>}
                      {e.shares && e.shares.length > 0 && <Badge tone="blue">Shared with {e.shares.length}</Badge>}
                    </div>
                  </div>
                  <div className="flex shrink-0 gap-0.5">
                    {isBoss && <Icon label="Share" onClick={() => setSharing(e)}><Share2 className="h-4 w-4" /></Icon>}
                    {e.can_edit && <Icon label="Edit" onClick={() => setEdit(e)}><Pencil className="h-4 w-4" /></Icon>}
                    {e.can_delete && (
                      <Icon label="Delete" danger onClick={() => {
                        if (confirm(`Delete the saved login "${e.title}"?`)) vaultService.remove(e.id).then(load).catch((err) => setError(errorMessage(err)));
                      }}><Trash2 className="h-4 w-4" /></Icon>
                    )}
                  </div>
                </div>
                <dl className="mt-3 space-y-1.5 text-sm">
                  <div className="flex items-center gap-2">
                    <dt className="w-20 shrink-0 text-slate-500">Username</dt>
                    <dd className="min-w-0 flex-1 truncate font-mono">{e.username || "—"}</dd>
                    {e.username && <Icon label="Copy username" onClick={() => void copy(e, "username")}><Copy className="h-4 w-4" /></Icon>}
                  </div>
                  <div className="flex items-center gap-2">
                    <dt className="w-20 shrink-0 text-slate-500">Password</dt>
                    <dd className="min-w-0 flex-1 truncate font-mono">{e.has_password ? (s ? s.password : "••••••••••") : "—"}</dd>
                    {e.has_password && (
                      <>
                        <Icon label={s ? "Hide" : "Show"} onClick={() => void show(e)}>{s ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}</Icon>
                        <Icon label="Copy password" onClick={() => void copy(e, "password")}><Copy className="h-4 w-4" /></Icon>
                      </>
                    )}
                  </div>
                  {copied?.startsWith(`${e.id}-`) && <p className="text-xs text-emerald-700">Copied.</p>}
                  {s?.notes && <p className="whitespace-pre-line rounded bg-slate-50 p-2 text-xs text-slate-700">{s.notes}</p>}
                  {e.has_notes && !s && <p className="text-xs text-slate-400">Has notes — click Show to see them.</p>}
                </dl>
              </Card>
            );
          })}
        </div>
      )}

      {edit && <EntryForm entry={edit === "new" ? null : edit} isBoss={isBoss} people={people} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); }} />}
      {sharing && <ShareModal entry={sharing} people={people} onClose={() => setSharing(null)} onChanged={(e) => { setSharing(e); load(); }} />}
      {log && (
        <Modal open title="Vault activity" onClose={() => setLog(null)}>
          <ul className="max-h-[60vh] divide-y divide-slate-100 overflow-y-auto text-sm">
            {log.length === 0 && <li className="py-3 text-slate-500">Nothing yet.</li>}
            {log.map((r) => (
              <li key={r.id} className="py-2">
                <b>{r.user_name ?? "?"}</b> {ACTIONS[r.action] ?? r.action} <b>{r.entry_title}</b>{r.detail ? ` (${r.detail})` : ""}
                <span className="block text-xs text-slate-500">{formatDateTime(r.created_at)}</span>
              </li>
            ))}
          </ul>
        </Modal>
      )}
    </>
  );
}

const ACTIONS: Record<string, string> = {
  view: "looked at the password of", copy: "copied the password of", create: "saved", edit: "changed", delete: "deleted",
  share: "shared", unshare: "stopped sharing",
};

function EntryForm({ entry, isBoss, people, onClose, onSaved }: {
  entry: VaultEntry | null; isBoss: boolean; people: AccessRow[]; onClose: () => void; onSaved: () => void;
}) {
  const [v, setV] = useState({ title: entry?.title ?? "", website: entry?.website ?? "", username: entry?.username ?? "", password: "", notes: "" });
  const [owner, setOwner] = useState("");
  const [loaded, setLoaded] = useState(!entry);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showPw, setShowPw] = useState(false);

  useEffect(() => {
    if (!entry) return;
    vaultService.reveal(entry.id, "view").then((r) => {
      setV((p) => ({ ...p, password: r.password ?? "", notes: r.notes ?? "" }));
      setLoaded(true);
    }).catch((e) => setError(errorMessage(e)));
  }, [entry]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const body = { title: v.title.trim(), website: v.website.trim() || null, username: v.username, password: v.password, notes: v.notes };
      if (entry) await vaultService.update(entry.id, body);
      else await vaultService.create({ ...body, owner_id: owner ? Number(owner) : null });
      onSaved();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <Modal open title={entry ? `Edit ${entry.title}` : "Add login"} onClose={onClose}
      footer={<>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button onClick={() => void save()} loading={busy} disabled={!loaded || v.title.trim().length < 2}>Save</Button>
      </>}>
      {!loaded ? <Spinner /> : (
        <div className="grid gap-3">
          <Field label="Name *" name="v-title" value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} maxLength={120} placeholder="e.g. GST portal, Meta Business, Bank" voice={false} />
          <Field label="Website" name="v-site" value={v.website} onChange={(e) => setV({ ...v, website: e.target.value })} maxLength={300} placeholder="e.g. gst.gov.in" voice={false} />
          <Field label="Username / email / phone" name="v-user" value={v.username} onChange={(e) => setV({ ...v, username: e.target.value })} maxLength={300} voice={false} autoComplete="off" />
          <div>
            <label className="mb-1.5 block text-sm font-medium text-slate-700">Password</label>
            <div className="flex gap-2">
              <input type={showPw ? "text" : "password"} value={v.password} onChange={(e) => setV({ ...v, password: e.target.value })} maxLength={500}
                autoComplete="new-password" className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm" />
              <Button variant="ghost" onClick={() => setShowPw(!showPw)} title={showPw ? "Hide" : "Show"}>{showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}</Button>
              <Button variant="secondary" title="Make a strong password" onClick={() => vaultService.generate(16).then((r) => { setV((p) => ({ ...p, password: r.password })); setShowPw(true); })}>
                <Wand2 className="h-4 w-4" />
              </Button>
            </div>
          </div>
          <TextAreaField label="Notes (security questions, PIN hints…)" name="v-notes" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} rows={3} maxLength={4000} />
          {!entry && isBoss && people.length > 0 && (
            <SelectField label="Save in whose vault" name="v-owner" value={owner} onChange={setOwner}
              options={[{ value: "", label: "Mine" }, ...people.filter((p) => !p.is_boss).map((p) => ({ value: String(p.id), label: p.full_name }))]} />
          )}
          {error && <Alert>{error}</Alert>}
        </div>
      )}
    </Modal>
  );
}

function ShareModal({ entry, people, onClose, onChanged }: { entry: VaultEntry; people: AccessRow[]; onClose: () => void; onChanged: (e: VaultEntry) => void }) {
  const [who, setWho] = useState("");
  const [canEdit, setCanEdit] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shared = new Set((entry.shares ?? []).map((s) => s.user_id));
  const options = people.filter((p) => p.id !== entry.owner.id && !p.is_boss && !shared.has(p.id));

  return (
    <Modal open title={`Share "${entry.title}"`} onClose={onClose}>
      <p className="mb-3 text-sm text-slate-600">
        {entry.owner.full_name}&apos;s login. People you share it with see it in their Password Vault (the vault is switched on for them if it isn&apos;t).
      </p>
      <ul className="mb-4 divide-y divide-slate-100 rounded-lg ring-1 ring-slate-200">
        {(entry.shares ?? []).length === 0 && <li className="p-3 text-sm text-slate-500">Not shared with anyone.</li>}
        {(entry.shares ?? []).map((s) => (
          <li key={s.user_id} className="flex items-center justify-between p-3 text-sm">
            <span>{s.full_name} <span className="text-slate-500">· {s.can_edit ? "can edit" : "view only"}</span></span>
            <button type="button" title="Stop sharing" className="text-red-600"
              onClick={() => vaultService.unshare(entry.id, s.user_id).then(onChanged).catch((e) => setError(errorMessage(e)))}>
              <X className="h-4 w-4" />
            </button>
          </li>
        ))}
      </ul>
      <div className="grid gap-2 sm:grid-cols-[1fr_auto_auto] sm:items-end">
        <SelectField label="Share with" name="share-who" value={who} onChange={setWho}
          options={[{ value: "", label: "Choose a person…" }, ...options.map((p) => ({ value: String(p.id), label: p.full_name }))]} />
        <label className="flex items-center gap-2 pb-2 text-sm text-slate-700">
          <input type="checkbox" checked={canEdit} onChange={(e) => setCanEdit(e.target.checked)} /> Can edit
        </label>
        <Button disabled={!who} onClick={() => vaultService.share(entry.id, Number(who), canEdit).then((e) => { setWho(""); onChanged(e); }).catch((e) => setError(errorMessage(e)))}>
          Share
        </Button>
      </div>
      {error && <div className="mt-2"><Alert>{error}</Alert></div>}
    </Modal>
  );
}

function Icon({ label, onClick, danger, children }: { label: string; onClick: () => void; danger?: boolean; children: ReactNode }) {
  return (
    <button type="button" title={label} aria-label={label} onClick={onClick}
      className={`rounded-md p-1.5 ${danger ? "text-red-600 hover:bg-red-50" : "text-slate-500 hover:bg-slate-100"}`}>
      {children}
    </button>
  );
}
