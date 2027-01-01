"use client";

import {
  AlertTriangle, ArrowLeft, CheckCircle2, ChevronDown, ChevronRight, Clapperboard, Download, FileVideo, Pause, Play,
  Plus, RotateCcw, Search, Send, Trash2, Upload, UserCog, X,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { formatSize } from "@/components/AttachmentsSection";
import { useAuth } from "@/components/AuthProvider";
import { Alert, Button, Field, Modal, PageHeader, Spinner, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime, timeAgo } from "@/lib/format";
import { Lightbox } from "@/components/Lightbox";
import {
  VIDEO_STATUS_TONE, videoJobsService,
  type JobKind, type VideoClient, type VideoJob, type VideoJobDetail, type VideoList, type VideoPeople, type VideoTab,
} from "@/services/videoJobs";

type Role = "admin" | "employee";

/** v2.46: the same screens run Video Jobs and Graphic Jobs */
const K = {
  video: { title: "Video Jobs", path: "video-jobs", who: "video editor", Who: "Video editor", unit: "video",
    mine: "Your video editing jobs, by client", all: "Video editing jobs, by client",
    ph: "e.g. Clinic intro reel", instr: "Length, music, captions, format (9:16 / 16:9), anything the editor should know",
    refs: "Raw footage, logos or sample videos for the editor." },
  graphic: { title: "Graphic Jobs", path: "graphic-jobs", who: "digital designer", Who: "Digital designer", unit: "design",
    mine: "Your design jobs, by client", all: "Graphic design jobs, by client",
    ph: "e.g. World Heart Day post", instr: "Text for the design, size (1080×1080 / 1080×1350 / 1080×1920), colours, references",
    refs: "Logos, photos, sample designs or text for the designer." },
};

function StatusPill({ j }: { j: Pick<VideoJob, "status" | "status_label"> }) {
  return <span className={cx("rounded px-1.5 py-0.5 text-[11px] font-semibold", VIDEO_STATUS_TONE[j.status])}>{j.status_label}</span>;
}

function fmtDate(d: string | null) {
  if (!d) return null;
  return new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

const inputCls = "w-full rounded-lg border border-slate-300 px-3 py-2 text-sm";

// ----------------------------------------------------------------------------- list, grouped by client

export function VideoJobsPage({ role, kind = "video" }: { role: Role; kind?: JobKind }) {
  const k = K[kind];
  const base = `/${role === "admin" ? "admin" : "employee"}/${k.path}`;
  const [tab, setTab] = useState<VideoTab>("active");
  const [q, setQ] = useState("");
  const [editorId, setEditorId] = useState<number | null>(null);
  const [data, setData] = useState<VideoList | null>(null);
  const [people, setPeople] = useState<VideoPeople | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [newJob, setNewJob] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<number>>(new Set());

  useEffect(() => {
    videoJobsService.people(kind).then(setPeople).catch((e) => setError(errorMessage(e)));
  }, [kind]);
  const load = useCallback(() => {
    setData(null);
    videoJobsService.list({ tab, q: q.trim() || undefined, editor_id: editorId, kind }).then(setData).catch((e) => setError(errorMessage(e)));
  }, [tab, q, editorId, kind]);
  useEffect(() => {
    const t = setTimeout(load, q ? 300 : 0);
    return () => clearTimeout(t);
  }, [load, q]);

  const groups = useMemo(() => {
    const m = new Map<number, { name: string; jobs: VideoJob[] }>();
    for (const j of data?.jobs ?? []) {
      const id = j.client?.id ?? 0;
      if (!m.has(id)) m.set(id, { name: j.client?.name ?? "—", jobs: [] });
      m.get(id)!.jobs.push(j);
    }
    return [...m.entries()].sort((a, b) => a[1].name.localeCompare(b[1].name));
  }, [data]);

  const me = people?.me;
  const tabs: { v: VideoTab; label: string; n?: number }[] = [
    { v: "active", label: "Active", n: data?.counts.active },
    ...(me && (me.is_giver || me.is_boss) ? [{ v: "to_check" as VideoTab, label: "To check", n: data?.counts.to_check }] : []),
    { v: "completed", label: "Client approved" },
    { v: "cancelled", label: "Cancelled" },
  ];

  return (
    <>
      <PageHeader
        title={k.title}
        subtitle={me?.is_editor && !me.is_giver ? k.mine : k.all}
        actions={<Button onClick={() => setNewJob(true)}><Plus className="mr-1 h-4 w-4" />New job</Button>}
      />
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {data?.storage?.warning && <div className="mb-3"><Alert tone="amber">{data.storage.warning}</Alert></div>}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
          {tabs.map((t) => (
            <button key={t.v} onClick={() => setTab(t.v)}
              className={cx("rounded-md px-3 py-1.5", tab === t.v ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>
              {t.label}{t.n ? <span className={cx("ml-1.5 rounded-full px-1.5 text-[10px] font-semibold", tab === t.v ? "bg-white/20" : t.v === "to_check" ? "bg-amber-100 text-amber-800" : "bg-slate-100")}>{t.n}</span> : null}
            </button>
          ))}
        </div>
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search client or job" className={cx(inputCls, "pl-9")} />
        </div>
        {people && people.editors.length > 1 && (me?.is_giver || me?.is_boss) && (
          <select value={editorId ?? ""} onChange={(e) => setEditorId(e.target.value ? Number(e.target.value) : null)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">All {k.who}s</option>
            {people.editors.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </select>
        )}
        {data?.storage && <span className="text-xs text-slate-500">Files: {data.storage.used}{data.storage.free ? ` · ${data.storage.free} free on disk` : ""}</span>}
      </div>

      {!data ? <Spinner /> : groups.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
          {tab === "active" ? "No open jobs." : tab === "to_check" ? "Nothing waiting for your check." : "Nothing here yet."}
        </div>
      ) : (
        <div className="space-y-3">
          {groups.map(([cid, g]) => {
            const shut = collapsed.has(cid);
            return (
              <div key={cid} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                <button onClick={() => setCollapsed((s) => { const n = new Set(s); if (n.has(cid)) n.delete(cid); else n.add(cid); return n; })}
                  className="flex w-full items-center gap-2 bg-slate-50 px-4 py-2.5 text-left">
                  {shut ? <ChevronRight className="h-4 w-4 text-slate-400" /> : <ChevronDown className="h-4 w-4 text-slate-400" />}
                  <span className="font-semibold text-slate-900">{g.name}</span>
                  <span className="text-xs text-slate-500">{g.jobs.length} job{g.jobs.length === 1 ? "" : "s"}</span>
                </button>
                {!shut && (
                  <div className="divide-y divide-slate-100">
                    {g.jobs.map((j) => (
                      <Link key={j.id} href={`${base}/${j.id}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 hover:bg-slate-50">
                        <FileVideo className="h-4 w-4 shrink-0 text-slate-400" />
                        <span className="text-xs font-mono text-slate-400">{j.code}</span>
                        <span className="min-w-0 flex-1 truncate font-medium text-slate-800">{j.title}</span>
                        {j.category_label && <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">{j.category_label}</span>}
                        {j.job_date && <span className="text-xs text-slate-400">{fmtDate(j.job_date)}</span>}
                        <StatusPill j={j} />
                        {(j.internal_rejections + j.client_rejections) > 0 && (
                          <span className="text-[11px] font-medium text-red-600" title="Times sent back (assignee / client)">↺ {j.internal_rejections}/{j.client_rejections}</span>
                        )}
                        {j.posted_on && <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700">Posted</span>}
                        <span className="text-xs text-slate-500">
                          {j.editor?.name}{j.giver && j.giver.id !== j.editor?.id ? ` · checks: ${j.giver.name.split(" ")[0]}` : ""}
                        </span>
                        {j.due_date && j.status !== "verified" && (
                          <span className={cx("text-xs", j.overdue ? "font-semibold text-red-600" : "text-slate-500")}>
                            {j.overdue ? "Overdue · " : "Due "}{fmtDate(j.due_date)}
                          </span>
                        )}
                        {j.status === "verified" && j.verified_at && <span className="text-xs text-slate-500">Done {timeAgo(j.verified_at)}</span>}
                        {!!j.output_count && <span className="text-xs text-slate-500">{j.output_count} file{j.output_count === 1 ? "" : "s"}</span>}
                        {j.kind === "graphic" && !!j.graphics && j.graphics > 1 && <span className="text-xs text-slate-500">· {j.graphics} graphics</span>}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      {newJob && people && <NewJobModal kind={kind} people={people} onClose={() => setNewJob(false)}
        onCreated={(id) => { window.location.href = `${base}/${id}`; }} />}
    </>
  );
}

// ----------------------------------------------------------------------------- client picker (+ add a new client)

function ClientPicker({ value, onChange, kind }: { value: VideoClient | null; onChange: (c: VideoClient | null) => void; kind: JobKind }) {
  const [q, setQ] = useState("");
  const [list, setList] = useState<VideoClient[]>([]);
  const [adding, setAdding] = useState(false);
  const [phone, setPhone] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (value) return;
    const t = setTimeout(() => videoJobsService.clients(q.trim() || undefined, kind).then(setList).catch(() => undefined), 200);
    return () => clearTimeout(t);
  }, [q, value, kind]);

  if (value) {
    return (
      <div className="flex items-center justify-between rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm">
        <span className="font-medium">{value.name}</span>
        <button type="button" onClick={() => onChange(null)} className="text-xs text-navy-700 hover:underline">Change</button>
      </div>
    );
  }
  const exact = list.some((c) => c.name.toLowerCase() === q.trim().toLowerCase());
  const add = async () => {
    setBusy(true); setError(null);
    try {
      const c = await videoJobsService.createClient({ name: q.trim(), phone: phone || null, note: note || null }, kind);
      onChange(c); setAdding(false);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <div className="rounded-lg border border-slate-300">
      <input value={q} onChange={(e) => { setQ(e.target.value); setAdding(false); }} placeholder="Search or type a new client's name"
        className="w-full rounded-t-lg border-0 border-b border-slate-200 px-3 py-2 text-sm" />
      <div className="max-h-48 overflow-y-auto">
        {list.map((c) => (
          <button type="button" key={c.id} onClick={() => onChange(c)} className="block w-full px-3 py-1.5 text-left text-sm hover:bg-slate-50">
            {c.name}{c.phone ? <span className="ml-2 text-xs text-slate-400">{c.phone}</span> : null}
          </button>
        ))}
        {list.length === 0 && !q.trim() && <div className="px-3 py-2 text-sm text-slate-500">No clients yet. Type a name to add one.</div>}
      </div>
      {q.trim().length >= 2 && !exact && (
        <div className="border-t border-slate-200 p-2">
          {!adding ? (
            <button type="button" onClick={() => setAdding(true)} className="flex items-center gap-1 text-sm font-medium text-navy-700 hover:underline">
              <Plus className="h-4 w-4" />Add &quot;{q.trim()}&quot; as a new client
            </button>
          ) : (
            <div className="space-y-2">
              {error && <Alert>{error}</Alert>}
              <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Phone (optional)" maxLength={20} className={inputCls} />
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" maxLength={300} className={inputCls} />
              <div className="flex gap-2">
                <Button type="button" onClick={add} loading={busy}>Add client</Button>
                <Button type="button" variant="ghost" onClick={() => setAdding(false)}>Cancel</Button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- new job

function NewJobModal({ people, onClose, onCreated, kind }: { people: VideoPeople; onClose: () => void; onCreated: (id: number) => void; kind: JobKind }) {
  const k = K[kind];
  const me = people.me;
  const [category, setCategory] = useState(people.default_category);
  const [jobDate, setJobDate] = useState(new Date().toLocaleDateString("en-CA"));
  const giverMode = me.is_giver || me.is_boss;
  const [client, setClient] = useState<VideoClient | null>(null);
  const [title, setTitle] = useState("");
  const [instructions, setInstructions] = useState("");
  const [due, setDue] = useState("");
  const [editorId, setEditorId] = useState<number | null>(giverMode ? (people.editors.find((e) => e.id !== me.id)?.id ?? people.editors[0]?.id ?? null) : me.id);
  const [checkerId, setCheckerId] = useState<number | null>(people.default_checker_id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const selfJob = editorId === me.id;

  const save = async () => {
    if (!client || !editorId) return;
    setBusy(true); setError(null);
    try {
      const r = await videoJobsService.create({ client_id: client.id, title, instructions: instructions || null, due_date: due || null,
        editor_id: editorId, giver_id: selfJob ? checkerId : null, kind, category, job_date: jobDate || null });
      onCreated(r.id);
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };

  return (
    <Modal open title={`New ${k.unit} job`} onClose={onClose} size="lg"
      footer={<div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={save} loading={busy} disabled={!client || title.trim().length < 2 || !editorId || (selfJob && !checkerId)}>Create job</Button>
      </div>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        {people.editors.length === 0 && <Alert tone="amber">Nobody has the {k.Who} work role yet. Tick it on a team member&apos;s profile first.</Alert>}
        <div>
          <div className="mb-1.5 text-sm font-medium text-slate-700">Client</div>
          <ClientPicker value={client} onChange={setClient} kind={kind} />
          <p className="mt-1 text-xs text-slate-500">The same client list as Marketing. One job = one {k.unit}.</p>
        </div>
        <Field label={`What is the ${k.unit}?`} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={160}
          placeholder={k.ph} voice={false} />
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium text-slate-700">Category</span>
            <select value={category} onChange={(e) => setCategory(e.target.value)} className={inputCls}>
              {Object.entries(people.categories).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium text-slate-700">Job date</span>
            <input type="date" value={jobDate} max={new Date().toLocaleDateString("en-CA")} onChange={(e) => setJobDate(e.target.value)} className={inputCls} />
            <span className="mt-1 block text-xs text-slate-500">Can be an earlier date, for past work.</span>
          </label>
        </div>
        <label className="block">
          <span className="mb-1.5 block text-sm font-medium text-slate-700">Instructions (optional)</span>
          <textarea value={instructions} onChange={(e) => setInstructions(e.target.value)} rows={4} maxLength={8000} className={inputCls}
            placeholder={k.instr} />
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium text-slate-700">{k.Who}</span>
            <select value={editorId ?? ""} onChange={(e) => setEditorId(Number(e.target.value))} className={inputCls} disabled={!giverMode}>
              {people.editors.map((e) => <option key={e.id} value={e.id}>{e.name}{e.id === me.id ? " (me)" : ""}</option>)}
            </select>
          </label>
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium text-slate-700">Due date (optional)</span>
            <input type="date" value={due} onChange={(e) => setDue(e.target.value)} className={inputCls} />
          </label>
        </div>
        {selfJob ? (
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium text-slate-700">Who checks this job?</span>
            <select value={checkerId ?? ""} onChange={(e) => setCheckerId(Number(e.target.value))} className={inputCls}>
              <option value="" disabled>Choose…</option>
              {people.checkers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <span className="mt-1 block text-xs text-slate-500">Your finished files go to this person for approval, then to the client.</span>
          </label>
        ) : <p className="text-xs text-slate-500">You approve it when the {k.who} submits it, then record the client&apos;s answer.</p>}
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- one job

interface Uploading { key: string; name: string; size: number; sent: number; kind: "reference" | "output"; error?: string; ctrl: AbortController; file: File; uploadId?: string }

export function VideoJobView({ id, role, kind = "video" }: { id: number; role: Role; kind?: JobKind }) {
  const k = K[kind];
  const base = `/${role === "admin" ? "admin" : "employee"}/${k.path}`;
  const [clientDlg, setClientDlg] = useState<null | "approve" | "reject">(null);
  const [view, setView] = useState<number | null>(null);
  const [j, setJ] = useState<VideoJobDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [ups, setUps] = useState<Uploading[]>([]);
  const [comment, setComment] = useState("");
  const [dialog, setDialog] = useState<null | "submit" | "verify" | "send-back" | "cancel" | "reassign">(null);
  const outRef = useRef<HTMLInputElement>(null);
  const refRef = useRef<HTMLInputElement>(null);
  const resumeRef = useRef<HTMLInputElement>(null);
  const [resumeFor, setResumeFor] = useState<VideoJobDetail["pending_uploads"][number] | null>(null);

  const load = useCallback(() => {
    videoJobsService.get(id).then((d) => { setJ(d); setError(null); }).catch((e) => setError(errorMessage(e)));
  }, [id]);
  useEffect(load, [load]);

  // warn before closing the page while uploading
  const uploading = ups.some((u) => !u.error);
  useEffect(() => {
    if (!uploading) return;
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [uploading]);

  const run = async (fn: () => Promise<VideoJobDetail>) => {
    setBusy(true); setError(null);
    try { setJ(await fn()); setDialog(null); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };

  const startUpload = (file: File, kind: "reference" | "output", resumeId?: string) => {
    if (j && file.size > j.max_file_bytes) { setError(`${file.name} is ${formatSize(file.size)}. The limit is 5 GB a file.`); return; }
    const key = `${Date.now()}-${Math.random()}`;
    const ctrl = new AbortController();
    setUps((x) => [...x, { key, name: file.name, size: file.size, sent: 0, kind, ctrl, file, uploadId: resumeId }]);
    videoJobsService.upload(id, file, kind, (sent) => setUps((x) => x.map((u) => (u.key === key ? { ...u, sent } : u))), ctrl.signal, resumeId)
      .then(() => { setUps((x) => x.filter((u) => u.key !== key)); load(); })
      .catch((e) => { setUps((x) => x.map((u) => (u.key === key ? { ...u, error: e instanceof Error ? e.message : errorMessage(e) } : u))); load(); });
  };
  const pickFiles = (list: FileList | null, kind: "reference" | "output") => {
    for (const f of Array.from<File>(list ?? [])) startUpload(f, kind);
  };

  if (error && !j) return <Alert>{error}</Alert>;
  if (!j) return <Spinner />;
  const outputs = j.files.filter((f) => f.kind === "output");
  const refs = j.files.filter((f) => f.kind === "reference");
  const pendingNotActive = j.pending_uploads.filter((p) => !ups.some((u) => u.uploadId === p.upload_id));

  return (
    <div className="mx-auto max-w-5xl">
      <div className="mb-4 flex items-start gap-3">
        <Link href={base} className="mt-1 rounded-lg p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Back"><ArrowLeft className="h-5 w-5" /></Link>
        <div className="min-w-0 flex-1">
          <div className="text-sm text-slate-500">{j.client?.name} · <span className="font-mono">{j.code}</span></div>
          <h1 className="text-xl font-semibold text-slate-900">{j.title}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-600">
            <StatusPill j={j} />
            {j.category_label && <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">{j.category_label}</span>}
            {j.job_date && <span>{fmtDate(j.job_date)}</span>}
            {j.graphics_info && (
              <span className="rounded bg-violet-50 px-1.5 py-0.5 text-xs text-violet-800"
                title={j.graphics_info.corrected ? `Corrected by ${j.graphics_info.by ?? "the Boss"} — the files count ${j.graphics_info.from_files}` : "Each image = 1, each PDF = its pages"}>
                {j.graphics_info.count} graphic{j.graphics_info.count === 1 ? "" : "s"}{j.graphics_info.corrected ? " (corrected)" : ""}
              </span>
            )}
            {j.can.correct_graphics && (
              <button className="text-xs font-medium text-navy-700 hover:underline" disabled={busy} onClick={() => {
                const gi = j.graphics_info;
                const v = window.prompt(`How many graphics is this job? The files count ${gi?.from_files ?? 1}. Leave empty to count from the files.`,
                  String(gi?.count ?? ""));
                if (v === null) return;
                const t = v.trim();
                const n = t === "" ? null : Number(t);
                if (n !== null && (!Number.isInteger(n) || n < 1 || n > 500)) { window.alert("Write a whole number from 1 to 500."); return; }
                run(() => videoJobsService.setGraphicsCount(id, n));
              }}>Correct count</button>
            )}
            <span>· {k.Who}: <b>{j.editor?.name}</b></span>
            <span>· Checks: <b>{j.giver?.name}</b></span>
            {(j.internal_rejections + j.client_rejections) > 0 && (
              <span className="text-red-600">· Sent back {j.internal_rejections}× by assignee, {j.client_rejections}× by client</span>
            )}
            {j.posted_on && <span className="font-medium text-emerald-700">· Posted {fmtDate(j.posted_on)}{j.posted_platform ? ` on ${j.posted_platform}` : ""}</span>}
            {j.due_date && <span className={cx(j.overdue && "font-semibold text-red-600")}>· Due {fmtDate(j.due_date)}{j.overdue ? " (overdue)" : ""}</span>}
          </div>
        </div>
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {j.status === "returned" && j.return_note && (
        <div className="mb-3"><Alert tone="red"><b>Sent back:</b> {j.return_note}</Alert></div>
      )}
      {j.status === "submitted" && j.can.check && (
        <div className="mb-3"><Alert tone="amber">{j.editor?.name} submitted this job. Check the files below, then approve it (it goes to the client) or send it back.</Alert></div>
      )}
      {j.status === "client_review" && (
        <div className="mb-3"><Alert tone="amber">{j.can.client_decide ? "Show it to the client, then record the client's answer." : "Approved by the assignee — waiting for the client's answer."}</Alert></div>
      )}
      {j.status === "verified" && j.client_feedback && <div className="mb-3"><Alert tone="green"><b>Client:</b> {j.client_feedback}</Alert></div>}

      {/* actions */}
      <div className="mb-4 flex flex-wrap gap-2">
        {j.can.start && <Button variant="secondary" onClick={() => run(() => videoJobsService.act(id, "start"))} loading={busy}><Play className="mr-1 h-4 w-4" />Start working</Button>}
        {j.can.submit && <Button onClick={() => setDialog("submit")} disabled={outputs.length === 0 || uploading} title={outputs.length === 0 ? "Upload your finished files first" : undefined}><Send className="mr-1 h-4 w-4" />Submit for checking</Button>}
        {j.can.check && <Button onClick={() => setDialog("verify")}><CheckCircle2 className="mr-1 h-4 w-4" />Approve — send to client</Button>}
        {j.can.client_decide && <Button onClick={() => setClientDlg("approve")}><CheckCircle2 className="mr-1 h-4 w-4" />Client approved</Button>}
        {j.can.client_decide && <Button variant="secondary" onClick={() => setClientDlg("reject")}><RotateCcw className="mr-1 h-4 w-4" />Client wants changes</Button>}
        {j.can.check && <Button variant="secondary" onClick={() => setDialog("send-back")}><RotateCcw className="mr-1 h-4 w-4" />Send back</Button>}
        {j.can.manage && <Button variant="secondary" onClick={() => setDialog("reassign")}><UserCog className="mr-1 h-4 w-4" />Change {k.who}</Button>}
        {j.can.manage && <Button variant="ghost" onClick={() => setDialog("cancel")} className="text-red-600">Cancel job</Button>}
        {j.can.reopen && <Button variant="secondary" onClick={() => run(() => videoJobsService.act(id, "reopen"))} loading={busy}>Reopen</Button>}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {j.instructions && (
            <section className="rounded-xl border border-slate-200 bg-white p-4">
              <h2 className="mb-1.5 text-sm font-semibold text-slate-900">Instructions</h2>
              <p className="whitespace-pre-wrap text-sm text-slate-700">{j.instructions}</p>
            </section>
          )}

          {/* finished files */}
          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Finished files ({outputs.length})</h2>
              {j.can.upload_output && (
                <>
                  <Button variant="secondary" onClick={() => outRef.current?.click()}><Upload className="mr-1 h-4 w-4" />Upload files</Button>
                  <input ref={outRef} type="file" multiple hidden onChange={(e) => { pickFiles(e.target.files, "output"); e.target.value = ""; }} />
                </>
              )}
            </div>
            <p className="mb-2 text-xs text-slate-500">Up to 5 GB a file. Big files go up in pieces — if the internet drops, it carries on from where it stopped. Keep this page open until it finishes.</p>
            <UploadRows ups={ups.filter((u) => u.kind === "output")} onCancel={(u) => {
              u.ctrl.abort();
              setUps((x) => x.filter((y) => y.key !== u.key));
            }} onRetry={(u) => { setUps((x) => x.filter((y) => y.key !== u.key)); startUpload(u.file, u.kind); }} />
            <FileRows files={outputs} job={j} onView={(f) => setView(outputs.findIndex((x) => x.id === f.id))} onRemove={(f) => {
              if (window.confirm(`Remove ${f.name}?`)) void run(() => videoJobsService.removeFile(id, f.id));
            }} />
            {outputs.length === 0 && ups.filter((u) => u.kind === "output").length === 0 && <div className="py-4 text-center text-sm text-slate-500">No files yet.</div>}
          </section>

          {pendingNotActive.length > 0 && (
            <section className="rounded-xl border border-amber-200 bg-amber-50 p-4">
              <h2 className="mb-1.5 text-sm font-semibold text-amber-900">Unfinished uploads</h2>
              <p className="mb-2 text-xs text-amber-800">These stopped part-way. Choose the same file again to carry on from where it stopped. Unfinished uploads are removed after 3 days.</p>
              {pendingNotActive.map((p) => (
                <div key={p.upload_id} className="flex items-center gap-2 py-1 text-sm">
                  <FileVideo className="h-4 w-4 text-amber-700" />
                  <span className="min-w-0 flex-1 truncate">{p.name}</span>
                  <span className="text-xs text-amber-800">{Math.floor((p.received_bytes / p.size_bytes) * 100)}% of {formatSize(p.size_bytes)}</span>
                  <Button variant="secondary" onClick={() => { setResumeFor(p); resumeRef.current?.click(); }}>Resume</Button>
                  <button onClick={() => videoJobsService.cancelUpload(id, p.upload_id).then(load)} className="rounded p-1 text-amber-700 hover:bg-amber-100" aria-label="Discard"><X className="h-4 w-4" /></button>
                </div>
              ))}
              <input ref={resumeRef} type="file" hidden onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (!f || !resumeFor) return;
                if (f.size !== resumeFor.size_bytes) { setError(`That's not the same file — ${resumeFor.name} is ${formatSize(resumeFor.size_bytes)}.`); return; }
                startUpload(f, resumeFor.kind as "reference" | "output", resumeFor.upload_id);
              }} />
            </section>
          )}

          {/* reference files */}
          {(refs.length > 0 || j.can.upload_reference) && (
            <section className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="mb-2 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900">Raw / reference files ({refs.length})</h2>
                {j.can.upload_reference && (
                  <>
                    <Button variant="secondary" onClick={() => refRef.current?.click()}><Upload className="mr-1 h-4 w-4" />Add files</Button>
                    <input ref={refRef} type="file" multiple hidden onChange={(e) => { pickFiles(e.target.files, "reference"); e.target.value = ""; }} />
                  </>
                )}
              </div>
              <UploadRows ups={ups.filter((u) => u.kind === "reference")} onCancel={(u) => { u.ctrl.abort(); setUps((x) => x.filter((y) => y.key !== u.key)); }}
                onRetry={(u) => { setUps((x) => x.filter((y) => y.key !== u.key)); startUpload(u.file, u.kind); }} />
              <FileRows files={refs} job={j} onView={(f) => window.open(f.url, "_blank")} onRemove={(f) => {
                if (window.confirm(`Remove ${f.name}?`)) void run(() => videoJobsService.removeFile(id, f.id));
              }} />
              {refs.length === 0 && <div className="py-3 text-center text-sm text-slate-500">{k.refs}</div>}
            </section>
          )}
        </div>

        {/* history + comments */}
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 className="mb-2 text-sm font-semibold text-slate-900">History &amp; comments</h2>
          <form className="mb-3 flex gap-2" onSubmit={(e) => {
            e.preventDefault();
            if (comment.trim()) void run(() => videoJobsService.act(id, "comments", comment)).then(() => setComment(""));
          }}>
            <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Write a comment" maxLength={2000} className={inputCls} />
            <Button type="submit" variant="secondary" disabled={!comment.trim() || busy} aria-label="Send"><Send className="h-4 w-4" /></Button>
          </form>
          <ol className="space-y-2.5">
            {[...j.events].reverse().map((e) => (
              <li key={e.id} className="text-sm">
                <div className={cx(e.action === "comment" ? "text-slate-800" : "text-slate-600")}>
                  <b>{e.actor}</b> {e.action === "comment" ? "" : e.label}
                </div>
                {e.note && <div className={cx("whitespace-pre-wrap", e.action === "comment" ? "rounded-lg bg-slate-50 px-2.5 py-1.5 text-slate-800" : "text-xs text-slate-500")}>{e.note}</div>}
                <div className="text-[11px] text-slate-400" title={formatDateTime(e.created_at)}>{timeAgo(e.created_at)}</div>
              </li>
            ))}
          </ol>
        </section>
      </div>

      {view !== null && view >= 0 && <Lightbox items={outputs} start={view} title={j.title} onClose={() => setView(null)} />}
      {clientDlg && <ClientDialog approve={clientDlg === "approve"} busy={busy} onClose={() => setClientDlg(null)}
        onRun={(fb) => void run(() => videoJobsService.clientDecision(id, clientDlg === "approve", fb)).then(() => setClientDlg(null))} />}
      {dialog && <ActionDialog kind={dialog} job={j} busy={busy} onClose={() => setDialog(null)} onRun={(note, editorId) => {
        if (dialog === "reassign" && editorId) void run(() => videoJobsService.reassign(id, editorId, note));
        else if (dialog !== "reassign") void run(() => videoJobsService.act(id, dialog, note));
      }} />}
    </div>
  );
}

function UploadRows({ ups, onCancel, onRetry }: { ups: Uploading[]; onCancel: (u: Uploading) => void; onRetry: (u: Uploading) => void }) {
  if (!ups.length) return null;
  return (
    <div className="mb-2 space-y-2">
      {ups.map((u) => {
        const pct = u.size ? Math.floor((u.sent / u.size) * 100) : 0;
        return (
          <div key={u.key} className={cx("rounded-lg border p-2.5 text-sm", u.error ? "border-red-200 bg-red-50" : "border-sky-200 bg-sky-50")}>
            <div className="flex items-center gap-2">
              <Upload className="h-4 w-4 text-sky-700" />
              <span className="min-w-0 flex-1 truncate">{u.name}</span>
              <span className="text-xs text-slate-600">{formatSize(u.sent)} / {formatSize(u.size)} · {pct}%</span>
              {u.error ? (
                <Button variant="secondary" onClick={() => onRetry(u)}><Play className="mr-1 h-3.5 w-3.5" />Try again</Button>
              ) : (
                <button onClick={() => onCancel(u)} className="rounded p-1 text-slate-500 hover:bg-white" aria-label="Pause"><Pause className="h-4 w-4" /></button>
              )}
            </div>
            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-white"><div className="h-full bg-sky-600 transition-all" style={{ width: `${pct}%` }} /></div>
            {u.error && <div className="mt-1 text-xs text-red-700">{u.error} It will show under &quot;Unfinished uploads&quot; so you can resume it.</div>}
          </div>
        );
      })}
    </div>
  );
}

function FileRows({ files, job, onRemove, onView }: { files: VideoJobDetail["files"]; job: VideoJobDetail; onRemove: (f: VideoJobDetail["files"][number]) => void; onView: (f: VideoJobDetail["files"][number]) => void }) {
  const [playing, setPlaying] = useState<number | null>(null);
  const { user } = useAuth();
  const isBoss = user?.role === "admin";
  const closed = job.status === "verified" || job.status === "cancelled";
  return (
    <ul className="divide-y divide-slate-100">
      {files.map((f) => {
        const isVideo = f.content_type.startsWith("video/") && f.inline;
        // same rule as the server: your own files while the job is open; the Boss any time
        const canRemove = isBoss || (f.uploaded_by_id === user?.id && !closed && job.status !== "submitted" && job.status !== "client_review");
        const isImage = f.content_type.startsWith("image/") && f.inline;
        return (
          <li key={f.id} className="py-2">
            <div className="flex items-center gap-2 text-sm">
              {isImage ? (
                <button onClick={() => onView(f)} className="shrink-0" aria-label="View">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={f.url} alt="" className="h-12 w-12 rounded border border-slate-200 object-cover" />
                </button>
              ) : f.content_type.startsWith("video/") ? <Clapperboard className="h-4 w-4 shrink-0 text-slate-400" /> : <FileVideo className="h-4 w-4 shrink-0 text-slate-400" />}
              <button onClick={() => f.inline ? onView(f) : undefined} className="min-w-0 flex-1 truncate text-left" title={f.name}>{f.name}</button>
              <span className="hidden text-xs text-slate-400 sm:inline">{f.uploaded_by} · {timeAgo(f.created_at)}</span>
              {!!f.page_count && <span className="text-xs text-violet-700">{f.page_count} page{f.page_count === 1 ? "" : "s"}</span>}
              <span className="text-xs text-slate-500">{formatSize(f.size_bytes)}</span>
              {isVideo && <button onClick={() => setPlaying(playing === f.id ? null : f.id)} className="rounded p-1 text-navy-700 hover:bg-slate-100" aria-label="Play"><Play className="h-4 w-4" /></button>}
              {!isVideo && f.inline && <button onClick={() => onView(f)} className="text-xs font-medium text-navy-700 hover:underline">View</button>}
              <a href={`${f.url}?download=1`} className="rounded p-1 text-navy-700 hover:bg-slate-100" aria-label="Download"><Download className="h-4 w-4" /></a>
              {canRemove && <button onClick={() => onRemove(f)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-red-600" aria-label="Remove"><Trash2 className="h-4 w-4" /></button>}
            </div>
            {playing === f.id && (
              // eslint-disable-next-line jsx-a11y/media-has-caption
              <video src={f.url} controls preload="metadata" className="mt-2 max-h-[60vh] w-full rounded-lg bg-black" />
            )}
          </li>
        );
      })}
    </ul>
  );
}

function ActionDialog({ kind, job, busy, onClose, onRun }: {
  kind: "submit" | "verify" | "send-back" | "cancel" | "reassign"; job: VideoJobDetail; busy: boolean;
  onClose: () => void; onRun: (note: string, editorId?: number) => void;
}) {
  const [note, setNote] = useState("");
  const [people, setPeople] = useState<VideoPeople | null>(null);
  const [editorId, setEditorId] = useState<number | null>(null);
  useEffect(() => {
    if (kind === "reassign") videoJobsService.people(job.kind).then((p) => { setPeople(p); setEditorId(p.editors.find((e) => e.id !== job.editor?.id)?.id ?? null); }).catch(() => undefined);
  }, [kind, job.editor?.id]);
  const cfg = {
    submit: { title: "Submit for checking", text: `${job.giver?.name} will be told to check your files.`, btn: "Submit", ph: "Note for the checker (optional)", need: false },
    verify: { title: "Approve — send to the client", text: "Level 1 done. Show it to the client, then record the client's answer on this page.", btn: "Approve", ph: "Note (optional)", need: false },
    "send-back": { title: "Send back for changes", text: `${job.editor?.name} will see your note and can upload new files. This counts as a rejection.`, btn: "Send back", ph: "What needs to change?", need: true },
    cancel: { title: "Cancel this job", text: "The job moves to Cancelled. Its files stay until removed.", btn: "Cancel job", ph: "Reason (optional)", need: false },
    reassign: { title: job.kind === "graphic" ? "Change digital designer" : "Change video editor", text: "The job and all its files move to the new person. Both are told.", btn: "Move job", ph: "Note (optional)", need: false },
  }[kind];
  return (
    <Modal open title={cfg.title} onClose={onClose}
      footer={<div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Back</Button>
        <Button variant={kind === "cancel" ? "danger" : "primary"} loading={busy}
          disabled={(cfg.need && note.trim().length < 3) || (kind === "reassign" && !editorId)}
          onClick={() => onRun(note, editorId ?? undefined)}>{cfg.btn}</Button>
      </div>}>
      <div className="space-y-3">
        <p className="text-sm text-slate-600">{cfg.text}</p>
        {kind === "reassign" && (
          !people ? <Spinner /> : (
            <select value={editorId ?? ""} onChange={(e) => setEditorId(Number(e.target.value))} className={inputCls}>
              {people.editors.filter((e) => e.id !== job.editor?.id).map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
            </select>
          )
        )}
        {kind === "reassign" && people && people.editors.filter((e) => e.id !== job.editor?.id).length === 0 && (
          <Alert tone="amber"><AlertTriangle className="mr-1 inline h-4 w-4" />There&apos;s no one else with this role you can give jobs to.</Alert>
        )}
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={1000} placeholder={cfg.ph} className={inputCls} />
      </div>
    </Modal>
  );
}


/** v2.46 level 2: the assignee records the client's answer. */
function ClientDialog({ approve, busy, onClose, onRun }: { approve: boolean; busy: boolean; onClose: () => void; onRun: (feedback: string) => void }) {
  const [fb, setFb] = useState("");
  return (
    <Modal open title={approve ? "Client approved" : "Client wants changes"} onClose={onClose}
      footer={<div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Back</Button>
        <Button loading={busy} disabled={!approve && fb.trim().length < 3} onClick={() => onRun(fb.trim())}>{approve ? "Record approval" : "Send back to designer"}</Button>
      </div>}>
      <div className="space-y-3">
        <p className="text-sm text-slate-600">{approve
          ? "It becomes ready to post and shows on the client's Marketing page. The Posts & Reels handler marks it posted."
          : "It goes back to the designer with the client's comments. This counts as a client rejection."}</p>
        <textarea value={fb} onChange={(e) => setFb(e.target.value)} rows={3} maxLength={1000} className={inputCls}
          placeholder={approve ? "Client's comment (optional)" : "What does the client want changed?"} />
      </div>
    </Modal>
  );
}
