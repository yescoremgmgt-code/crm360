"use client";

import {
  ArrowLeft, Check, CheckCheck, FolderOpen, Lock, Paperclip, Pencil, Pin, Plus, Reply, Search, Send, Settings2, Trash2, Users, X,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { formatSize } from "@/components/AttachmentsSection";
import { useAuth } from "@/components/AuthProvider";
import { DrivePicker, type PickedDriveFile } from "@/components/ChatDriveFiles";
import { Alert, Avatar, Button, Field, Modal, PageHeader, Spinner, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime, timeAgo } from "@/lib/format";
import { useRealtime } from "@/lib/realtime";
import {
  GROUP_COLORS, PRIORITY_INFO, groupsService,
  type GroupMessage, type GroupPriority, type GroupSummary, type GroupThread,
} from "@/services/groups";
import { usersService } from "@/services/users";
import type { User } from "@/types";

type Role = "admin" | "employee";

function PriorityPill({ p }: { p: GroupPriority }) {
  return <span className={cx("rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase", PRIORITY_INFO[p].tone)}>{PRIORITY_INFO[p].label}</span>;
}

// ----------------------------------------------------------------------------- list

export function GroupsList({ role }: { role: Role }) {
  const [groups, setGroups] = useState<GroupSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<GroupSummary | "new" | null>(null);
  const isBoss = role === "admin";
  const base = isBoss ? "/admin/groups" : "/employee/groups";

  const load = useCallback(() => {
    groupsService.list().then(setGroups).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);
  useRealtime((ev) => {
    if (ev.type === "group.message" || ev.type === "group.changed" || ev.type === "group.read") load();
  }, [load]);

  return (
    <>
      <PageHeader
        title="Groups"
        subtitle={isBoss ? "Group chats you create. You choose who is in each group and how loudly it notifies." : "Group chats the Boss added you to"}
        actions={isBoss ? <Button onClick={() => setEditing("new")}><Plus className="mr-1 h-4 w-4" />New group</Button> : undefined}
      />
      {error && <Alert>{error}</Alert>}
      {!groups ? <Spinner /> : groups.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
          {isBoss ? "No groups yet. Create the first one." : "You're not in any group yet."}
        </div>
      ) : (
        <div className="divide-y divide-slate-100 overflow-hidden rounded-xl border border-slate-200 bg-white">
          {groups.map((g) => (
            <Link key={g.id} href={`${base}/${g.id}`} className={cx("flex items-center gap-3 px-4 py-3 hover:bg-slate-50", g.closed && "opacity-60")}>
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-white" style={{ backgroundColor: GROUP_COLORS[g.color] ?? GROUP_COLORS.navy }}>
                <Users className="h-5 w-5" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  {g.priority === "high" && !g.closed && <Pin className="h-3.5 w-3.5 text-red-600" aria-label="Pinned" />}
                  <span className="truncate font-medium text-slate-900">{g.name}</span>
                  <PriorityPill p={g.priority} />
                  {g.confidential && <Lock className="h-3.5 w-3.5 text-amber-600" aria-label="Confidential" />}
                  {g.closed && <span className="text-xs text-slate-500">Closed</span>}
                </div>
                <div className="truncate text-sm text-slate-500">{g.last_message ?? `${g.members.length} members`}</div>
              </div>
              <div className="flex flex-col items-end gap-1">
                <span className="text-xs text-slate-400">{timeAgo(g.last_at)}</span>
                {g.unread > 0 && (
                  <span className={cx("min-w-5 rounded-full px-1.5 py-0.5 text-center text-[10px] font-semibold text-white", g.priority === "high" ? "bg-red-600" : "bg-sky-500")}>
                    {g.unread > 99 ? "99+" : g.unread}
                  </span>
                )}
              </div>
            </Link>
          ))}
        </div>
      )}
      {editing && <GroupEditor group={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
    </>
  );
}

// ----------------------------------------------------------------------------- Boss: create / edit

export function GroupEditor({ group, onClose, onSaved }: { group: GroupSummary | null; onClose: () => void; onSaved: (id: number) => void }) {
  const [name, setName] = useState(group?.name ?? "");
  const [description, setDescription] = useState(group?.description ?? "");
  const [color, setColor] = useState(group?.color ?? "navy");
  const [priority, setPriority] = useState<GroupPriority>(group?.priority ?? "normal");
  const [confidential, setConfidential] = useState(group?.confidential ?? false);
  const [members, setMembers] = useState<Set<number>>(new Set(group?.members.map((m) => m.id) ?? []));
  const [people, setPeople] = useState<User[] | null>(null);
  const [q, setQ] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { user } = useAuth();

  useEffect(() => {
    usersService.list({ role: "employee" }).then((us) => setPeople(us.filter((u) => u.is_active))).catch((e) => setError(errorMessage(e)));
  }, []);

  const shown = useMemo(() => (people ?? []).filter((p) => !q.trim() || p.full_name.toLowerCase().includes(q.trim().toLowerCase())), [people, q]);
  const toggle = (id: number) => setMembers((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  const save = async () => {
    setSaving(true); setError(null);
    try {
      const input = { name, description: description || null, color, priority, confidential,
        member_ids: [...members].filter((id) => id !== user?.id) };
      const r = group ? await groupsService.update(group.id, input) : await groupsService.create(input);
      onSaved(r.id);
    } catch (e) { setError(errorMessage(e)); } finally { setSaving(false); }
  };

  const close = async () => {
    if (!group || !window.confirm(`Close "${group.name}"? Nobody will be able to write in it any more. Messages stay readable.`)) return;
    setSaving(true);
    try { await groupsService.close(group.id); onSaved(group.id); } catch (e) { setError(errorMessage(e)); setSaving(false); }
  };

  return (
    <Modal open title={group ? "Edit group" : "New group"} onClose={onClose} size="lg"
      footer={
        <div className="flex w-full items-center justify-between gap-2">
          <div>{group && !group.closed && <Button variant="ghost" onClick={close} disabled={saving} className="text-red-600">Close group</Button>}</div>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={onClose}>Cancel</Button>
            <Button onClick={save} loading={saving} disabled={name.trim().length < 2}>{group ? "Save" : "Create group"}</Button>
          </div>
        </div>
      }>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Group name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} voice={false} />
        <Field label="Description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={300} voice={false} />
        <div>
          <div className="mb-1.5 text-sm font-medium text-slate-700">Colour</div>
          <div className="flex gap-2">
            {Object.entries(GROUP_COLORS).map(([k, v]) => (
              <button key={k} type="button" onClick={() => setColor(k)} aria-label={k}
                className={cx("h-7 w-7 rounded-full ring-offset-2", color === k && "ring-2 ring-slate-900")} style={{ backgroundColor: v }} />
            ))}
          </div>
        </div>
        <div>
          <div className="mb-1.5 text-sm font-medium text-slate-700">Priority — applies to everyone in the group</div>
          <div className="grid gap-2 sm:grid-cols-2">
            {(Object.keys(PRIORITY_INFO) as GroupPriority[]).map((p) => (
              <button key={p} type="button" onClick={() => setPriority(p)}
                className={cx("rounded-lg border p-3 text-left text-sm", priority === p ? "border-navy-900 bg-navy-50" : "border-slate-200 hover:bg-slate-50")}>
                <div className="font-medium text-slate-900">{PRIORITY_INFO[p].label}</div>
                <div className="mt-0.5 text-xs text-slate-500">{PRIORITY_INFO[p].help}</div>
              </button>
            ))}
          </div>
          <p className="mt-1.5 text-xs text-slate-500">@mentions always notify the person mentioned, whatever the priority.</p>
        </div>
        <label className="flex items-start gap-2 rounded-lg border border-slate-200 p-3 text-sm">
          <input type="checkbox" checked={confidential} onChange={(e) => setConfidential(e.target.checked)} className="mt-0.5" />
          <span>
            <span className="font-medium text-slate-900">Confidential</span>
            <span className="block text-xs text-slate-500">Phone and bell notifications only say &quot;New message&quot; — never the text. Every file opened or downloaded is recorded in the activity log.</span>
          </span>
        </label>
        <div>
          <div className="mb-1.5 flex items-center justify-between text-sm font-medium text-slate-700">
            <span>Members ({members.size} chosen; you are always in)</span>
          </div>
          <div className="relative mb-2">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search the team"
              className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm" />
          </div>
          {!people ? <Spinner /> : (
            <div className="max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-200">
              {shown.map((p) => (
                <label key={p.id} className="flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-slate-50">
                  <input type="checkbox" checked={members.has(p.id)} onChange={() => toggle(p.id)} />
                  <Avatar name={p.full_name} size="sm" />
                  <span className="flex-1">{p.full_name}</span>
                </label>
              ))}
              {shown.length === 0 && <div className="p-3 text-sm text-slate-500">Nobody matches.</div>}
            </div>
          )}
          <p className="mt-1.5 text-xs text-slate-500">Nobody can leave a group by themselves — only you can remove them.</p>
        </div>
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- one group

function FileChip({ f }: { f: GroupMessage["files"][number] }) {
  const isImg = f.content_type.startsWith("image/");
  return (
    <div className="mt-1.5 overflow-hidden rounded-lg border border-slate-200 bg-white text-sm">
      {isImg && f.inline && (
        <a href={f.url} target="_blank" rel="noreferrer">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={f.url} alt={f.name} className="max-h-60 w-full object-contain bg-slate-50" />
        </a>
      )}
      <div className="flex items-center gap-2 px-2.5 py-1.5">
        {f.from_drive ? <FolderOpen className="h-4 w-4 text-slate-400" /> : <Paperclip className="h-4 w-4 text-slate-400" />}
        {f.inline ? (
          <a href={f.url} target="_blank" rel="noreferrer" className="min-w-0 flex-1 truncate text-navy-700 hover:underline">{f.name}</a>
        ) : <span className="min-w-0 flex-1 truncate">{f.name}</span>}
        <span className="text-xs text-slate-400">{formatSize(f.size_bytes)}</span>
        <a href={`${f.url}?download=1`} className="text-xs font-medium text-navy-700 hover:underline">Download</a>
      </div>
    </div>
  );
}

export function GroupChat({ id, role }: { id: number; role: Role }) {
  const { user } = useAuth();
  const [data, setData] = useState<GroupThread | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [body, setBody] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [drive, setDrive] = useState<PickedDriveFile[]>([]);
  const [pickDrive, setPickDrive] = useState(false);
  const [replyTo, setReplyTo] = useState<GroupMessage | null>(null);
  const [editingMsg, setEditingMsg] = useState<GroupMessage | null>(null);
  const [sending, setSending] = useState(false);
  const [search, setSearch] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [managing, setManaging] = useState(false);
  const [mentionQ, setMentionQ] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const boxRef = useRef<HTMLTextAreaElement>(null);
  const base = role === "admin" ? "/admin/groups" : "/employee/groups";

  const load = useCallback((q?: string) => {
    groupsService.thread(id, q ? { q } : {}).then((t) => { setData(t); setError(null); }).catch((e) => setError(errorMessage(e)));
  }, [id]);
  useEffect(() => load(), [load]);

  // mark as read whenever the newest message changes
  const lastId = data?.messages.length ? data.messages[data.messages.length - 1].id : 0;
  const isMember = !!data?.group.member;
  useEffect(() => {
    if (lastId && isMember && !search) void groupsService.read(id, lastId).catch(() => undefined);
    if (!search) endRef.current?.scrollIntoView({ block: "end" });
  }, [id, lastId, isMember, search]);

  useRealtime((ev) => {
    if (!("group_id" in ev) || ev.group_id !== id) return;
    if (ev.type === "group.message") {
      setData((d) => {
        if (!d) return d;
        const i = d.messages.findIndex((m) => m.id === ev.message.id);
        const msgs = [...d.messages];
        if (i >= 0) msgs[i] = ev.message; else if (!search) msgs.push(ev.message);
        return { ...d, messages: msgs };
      });
    } else if (ev.type === "group.read") {
      setData((d) => d && { ...d, reads: d.reads.map((r) => (r.user_id === ev.user_id ? { ...r, last_read_id: ev.last_read_id } : r)) });
    } else if (ev.type === "group.changed") load(search || undefined);
  }, [id, load, search]);

  const loadOlder = async () => {
    if (!data?.messages.length) return;
    try {
      const t = await groupsService.thread(id, { before_id: data.messages[0].id, q: search || undefined });
      setData((d) => d && { ...d, messages: [...t.messages, ...d.messages], has_more: t.has_more });
    } catch (e) { setError(errorMessage(e)); }
  };

  const send = async () => {
    if (sending) return;
    setSending(true); setError(null);
    try {
      if (editingMsg) {
        await groupsService.edit(id, editingMsg.id, body);
        setEditingMsg(null);
      } else {
        await groupsService.post(id, body, { parentId: replyTo?.id, files, driveIds: drive.map((d) => d.id) });
      }
      setBody(""); setFiles([]); setDrive([]); setReplyTo(null);
    } catch (e) { setError(errorMessage(e)); } finally { setSending(false); }
  };

  const del = async (m: GroupMessage) => {
    if (!window.confirm("Delete this message for everyone?")) return;
    try { await groupsService.remove(id, m.id); } catch (e) { setError(errorMessage(e)); }
  };

  const onType = (v: string) => {
    setBody(v);
    const at = /(^|\s)@([\w.]*)$/.exec(v);
    setMentionQ(at ? at[2].toLowerCase() : null);
  };
  const mentionOptions = useMemo(() => {
    if (mentionQ === null || !data) return [];
    return data.group.members.filter((m) => m.id !== user?.id && m.name.toLowerCase().includes(mentionQ)).slice(0, 6);
  }, [mentionQ, data, user?.id]);
  const pickMention = (name: string) => {
    setBody((b) => b.replace(/@([\w.]*)$/, `@${name.split(" ")[0]} `));
    setMentionQ(null);
    boxRef.current?.focus();
  };

  if (error && !data) return <Alert>{error}</Alert>;
  if (!data) return <Spinner />;
  const g = data.group;
  const byId = new Map(data.messages.map((m) => [m.id, m]));
  const canWrite = g.member && !g.closed;
  const others = data.reads.filter((r) => r.user_id !== user?.id);

  return (
    <div className="flex h-[calc(100vh-7rem)] flex-col">
      <div className="mb-3 flex items-center gap-3">
        <Link href={base} className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Back"><ArrowLeft className="h-5 w-5" /></Link>
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-white" style={{ backgroundColor: GROUP_COLORS[g.color] ?? GROUP_COLORS.navy }}>
          <Users className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h1 className="truncate text-lg font-semibold text-slate-900">{g.name}</h1>
            <PriorityPill p={g.priority} />
            {g.confidential && <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-800"><Lock className="h-3 w-3" />Confidential</span>}
          </div>
          <div className="truncate text-xs text-slate-500" title={g.members.map((m) => m.name).join(", ")}>
            {g.members.map((m) => m.name.split(" ")[0]).join(", ")}
          </div>
        </div>
        <button onClick={() => { setSearchOpen((s) => !s); if (searchOpen) { setSearch(""); load(); } }} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100" aria-label="Search"><Search className="h-5 w-5" /></button>
        {g.can_manage && <button onClick={() => setManaging(true)} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100" aria-label="Group settings"><Settings2 className="h-5 w-5" /></button>}
      </div>
      {searchOpen && (
        <form className="mb-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); load(search.trim() || undefined); }}>
          <input autoFocus value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search messages in this group"
            className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <Button type="submit" variant="secondary">Search</Button>
        </form>
      )}
      {g.description && <p className="mb-2 text-sm text-slate-500">{g.description}</p>}
      {error && <div className="mb-2"><Alert>{error}</Alert></div>}

      <div className="flex-1 space-y-2 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-3">
        {data.has_more && <div className="text-center"><button onClick={loadOlder} className="text-xs font-medium text-navy-700 hover:underline">Load older messages</button></div>}
        {data.messages.length === 0 && <div className="py-10 text-center text-sm text-slate-500">{search ? "No messages match." : "No messages yet. Say hello!"}</div>}
        {data.messages.map((m) => {
          if (m.system) return <div key={m.id} className="text-center text-xs text-slate-500">{m.body} · {timeAgo(m.created_at)}</div>;
          const mine = m.author?.id === user?.id;
          const parent = m.parent_id ? byId.get(m.parent_id) : null;
          const seenBy = mine ? others.filter((r) => r.last_read_id >= m.id) : [];
          return (
            <div key={m.id} className={cx("group flex gap-2", mine && "flex-row-reverse")}>
              {!mine && <Avatar name={m.author?.full_name ?? "?"} size="sm" />}
              <div className={cx("max-w-[80%] rounded-2xl px-3 py-2 text-sm shadow-sm", mine ? "bg-navy-900 text-white" : "bg-white text-slate-800")}>
                {!mine && <div className="mb-0.5 text-xs font-semibold text-navy-700">{m.author?.full_name}</div>}
                {parent && (
                  <div className={cx("mb-1 border-l-2 pl-2 text-xs", mine ? "border-white/40 text-white/70" : "border-slate-300 text-slate-500")}>
                    {parent.author?.full_name.split(" ")[0]}: {parent.deleted ? "Message deleted" : parent.body.slice(0, 100)}
                  </div>
                )}
                {m.deleted ? <span className="italic opacity-70">Message deleted</span> : <div className="whitespace-pre-wrap break-words">{m.body}</div>}
                {m.files.map((f) => <FileChip key={f.id} f={f} />)}
                <div className={cx("mt-1 flex items-center gap-1 text-[10px]", mine ? "justify-end text-white/60" : "text-slate-400")}>
                  <span title={formatDateTime(m.created_at)}>{timeAgo(m.created_at)}</span>
                  {m.edited_at && !m.deleted && <span>· edited</span>}
                  {mine && !m.deleted && (seenBy.length === others.length && others.length > 0
                    ? <CheckCheck className="h-3 w-3" aria-label="Seen by all" />
                    : <Check className="h-3 w-3" aria-label="Sent" />)}
                </div>
                {mine && seenBy.length > 0 && seenBy.length < others.length && (
                  <div className="text-[10px] text-white/60">Seen by {seenBy.map((r) => r.name.split(" ")[0]).join(", ")}</div>
                )}
              </div>
              {!m.deleted && canWrite && (
                <div className="flex items-center gap-0.5 opacity-0 transition-opacity group-hover:opacity-100">
                  <button onClick={() => { setReplyTo(m); setEditingMsg(null); boxRef.current?.focus(); }} className="rounded p-1 text-slate-400 hover:bg-slate-200" aria-label="Reply"><Reply className="h-3.5 w-3.5" /></button>
                  {mine && <button onClick={() => { setEditingMsg(m); setReplyTo(null); setBody(m.body); boxRef.current?.focus(); }} className="rounded p-1 text-slate-400 hover:bg-slate-200" aria-label="Edit"><Pencil className="h-3.5 w-3.5" /></button>}
                  {(mine || role === "admin") && <button onClick={() => del(m)} className="rounded p-1 text-slate-400 hover:bg-slate-200" aria-label="Delete"><Trash2 className="h-3.5 w-3.5" /></button>}
                </div>
              )}
            </div>
          );
        })}
        <div ref={endRef} />
      </div>

      {!canWrite ? (
        <div className="mt-2 rounded-lg bg-slate-100 p-3 text-center text-sm text-slate-500">
          {g.closed ? "This group is closed." : "You can read this group but you're not a member."}
        </div>
      ) : (
        <div className="relative mt-2 rounded-xl border border-slate-200 bg-white p-2">
          {(replyTo || editingMsg) && (
            <div className="mb-1.5 flex items-center gap-2 rounded-lg bg-slate-50 px-2 py-1 text-xs text-slate-600">
              <span className="flex-1 truncate">{editingMsg ? "Editing your message" : `Replying to ${replyTo?.author?.full_name.split(" ")[0]}: ${replyTo?.body.slice(0, 80)}`}</span>
              <button onClick={() => { setReplyTo(null); if (editingMsg) { setEditingMsg(null); setBody(""); } }} aria-label="Cancel"><X className="h-3.5 w-3.5" /></button>
            </div>
          )}
          {(files.length > 0 || drive.length > 0) && (
            <div className="mb-1.5 flex flex-wrap gap-1.5">
              {files.map((f, i) => (
                <span key={`f${i}`} className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-xs">
                  <Paperclip className="h-3 w-3" />{f.name}
                  <button onClick={() => setFiles((x) => x.filter((_, j) => j !== i))} aria-label="Remove"><X className="h-3 w-3" /></button>
                </span>
              ))}
              {drive.map((f) => (
                <span key={`d${f.id}`} className="inline-flex items-center gap-1 rounded bg-sky-50 px-2 py-0.5 text-xs">
                  <FolderOpen className="h-3 w-3" />{f.name}
                  <button onClick={() => setDrive((x) => x.filter((y) => y.id !== f.id))} aria-label="Remove"><X className="h-3 w-3" /></button>
                </span>
              ))}
            </div>
          )}
          {mentionOptions.length > 0 && (
            <div className="absolute bottom-full left-2 mb-1 w-56 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-lg">
              {mentionOptions.map((m) => (
                <button key={m.id} onClick={() => pickMention(m.name)} className="block w-full px-3 py-1.5 text-left text-sm hover:bg-slate-50">@{m.name}</button>
              ))}
            </div>
          )}
          <div className="flex items-end gap-1.5">
            {!editingMsg && (
              <>
                <button onClick={() => fileRef.current?.click()} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100" aria-label="Attach files"><Paperclip className="h-5 w-5" /></button>
                {user?.drive_enabled || role === "admin" ? (
                  <button onClick={() => setPickDrive(true)} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100" aria-label="Share from My Drive"><FolderOpen className="h-5 w-5" /></button>
                ) : null}
                <input ref={fileRef} type="file" multiple hidden onChange={(e) => { setFiles((x) => [...x, ...Array.from<File>(e.target.files ?? [])].slice(0, 10)); e.target.value = ""; }} />
              </>
            )}
            <textarea
              ref={boxRef} value={body} rows={1} onChange={(e) => onType(e.target.value)} maxLength={4000}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (mentionOptions.length) pickMention(mentionOptions[0].name); else void send();
                }
              }}
              placeholder="Write a message… (type @ to mention someone)"
              className="max-h-40 min-h-[40px] flex-1 resize-y rounded-lg border-0 px-2 py-2 text-sm focus:ring-0"
            />
            <Button onClick={send} loading={sending} disabled={!body.trim() && !files.length && !drive.length} aria-label="Send">
              <Send className="h-4 w-4" />
            </Button>
          </div>
        </div>
      )}

      {pickDrive && (
        <DrivePicker source={`/groups/${id}/drive-picker`} picked={drive} onClose={() => setPickDrive(false)}
          onPick={(f) => { setDrive(f); setPickDrive(false); }}
          note="Everyone in this group will be able to open and download these files. The file isn't copied, and the rest of your Drive stays private." />
      )}
      {managing && <GroupEditor group={g} onClose={() => setManaging(false)} onSaved={() => { setManaging(false); load(); }} />}
    </div>
  );
}
