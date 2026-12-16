"use client";

/** v2.68: Roles & responsibilities — set by the Boss, Lallan Sir and Satish Sir; read and confirmed by each employee. */
import { CheckCircle2, Circle, History, ScrollText } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Button, Card, cx, Modal, PageHeader, Spinner } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type Version = { id: number; body: string; updated_at: string; updated_by: string | null; ack_at: string | null };
type Resp = { user_id: number; name: string; current: Version | null; can_edit: boolean; needs_ack: boolean; history?: Version[] };
type Person = { id: number; name: string; designation: string | null; role: string; set: boolean; updated_at: string | null; acknowledged: boolean };

const svc = {
  mine: () => api<Resp>("/me/responsibilities"),
  ack: () => api<Resp>("/me/responsibilities/ack", { method: "POST" }),
  of: (id: number) => api<Resp>(`/users/${id}/responsibilities`),
  save: (id: number, body: string) => api<Resp>(`/users/${id}/responsibilities`, { method: "PUT", body: { body } }),
  people: () => api<Person[]>("/responsibilities/people"),
};

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });

/** Lines starting with "#" are headings; every other line is a point. */
function Body({ text }: { text: string }) {
  const blocks: { heading: string | null; points: string[] }[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith("#")) blocks.push({ heading: line.replace(/^#+\s*/, ""), points: [] });
    else {
      if (!blocks.length) blocks.push({ heading: null, points: [] });
      blocks[blocks.length - 1].points.push(line.replace(/^[-*•]\s*/, ""));
    }
  }
  return (
    <div className="space-y-3 text-sm text-slate-800">
      {blocks.map((b, i) => (
        <div key={i}>
          {b.heading && <h3 className="mb-1 font-semibold text-slate-900">{b.heading}</h3>}
          <ul className="list-disc space-y-1 pl-5">
            {b.points.map((p, j) => <li key={j}>{p}</li>)}
          </ul>
        </div>
      ))}
    </div>
  );
}

/** Employee dashboard: my roles & responsibilities, with "I have read and understood". */
export function MyResponsibilitiesCard() {
  const [data, setData] = useState<Resp | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    svc.mine().then((d) => { setData(d); if (d.needs_ack) setOpen(true); }).catch(() => undefined);
  }, []);
  if (!data?.current) return null;

  async function ack() {
    setBusy(true);
    setErr(null);
    try {
      setData(await svc.ack());
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const cur = data.current;
  return (
    <Card className={cx("mb-4 p-4", data.needs_ack && "border-amber-300 bg-amber-50/60")}>
      <div className="flex flex-wrap items-center gap-2">
        <ScrollText className={cx("h-5 w-5", data.needs_ack ? "text-amber-600" : "text-navy-500")} aria-hidden />
        <h2 className="text-sm font-semibold text-slate-900">My roles &amp; responsibilities</h2>
        {data.needs_ack ? (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">New — please read and confirm</span>
        ) : (
          <span className="inline-flex items-center gap-1 text-xs text-green-700"><CheckCircle2 className="h-3.5 w-3.5" /> Read on {when(cur.ack_at!)}</span>
        )}
        <Button variant={data.needs_ack ? "primary" : "secondary"} className="ml-auto !px-3 !py-1 text-xs" onClick={() => setOpen((o) => !o)}>
          {open ? "Hide" : "Open"}
        </Button>
      </div>
      {open && (
        <div className="mt-3 border-t border-slate-200 pt-3">
          <Body text={cur.body} />
          <p className="mt-3 text-xs text-slate-500">Set by {cur.updated_by ?? "management"} on {when(cur.updated_at)}</p>
          {err && <div className="mt-2"><Alert>{err}</Alert></div>}
          {data.needs_ack && (
            <Button className="mt-3" loading={busy} onClick={ack}>
              <CheckCircle2 className="h-4 w-4" /> I have read and understood
            </Button>
          )}
        </div>
      )}
    </Card>
  );
}

const HINT = `# Daily
Reply to every new lead within 15 minutes
Update the CRM before leaving
# Weekly
Send the weekly report to Lallan Sir on Saturday`;

/** Write / change one person's roles & responsibilities (Boss, Lallan Sir, Satish Sir). */
export function ResponsibilitiesEditor({ userId, onClose, onSaved }: { userId: number; onClose: () => void; onSaved?: () => void }) {
  const [data, setData] = useState<Resp | null>(null);
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [showHistory, setShowHistory] = useState(false);

  useEffect(() => {
    svc.of(userId).then((d) => { setData(d); setBody(d.current?.body ?? ""); }).catch((e) => setErr(errorMessage(e)));
  }, [userId]);

  async function save() {
    setBusy(true);
    setErr(null);
    try {
      const d = await svc.save(userId, body);
      setData(d);
      onSaved?.();
      onClose();
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const cur = data?.current;
  return (
    <Modal
      open
      size="lg"
      title={`Roles & responsibilities${data ? ` — ${data.name}` : ""}`}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          {data?.can_edit && <Button loading={busy} disabled={body.trim().length < 5 || body.trim() === (cur?.body ?? "")} onClick={save}>Save &amp; send</Button>}
        </>
      }
    >
      {!data && !err ? <Spinner /> : (
        <div className="space-y-3">
          {err && <Alert>{err}</Alert>}
          {cur && (
            <p className="text-xs text-slate-600">
              Last set by {cur.updated_by ?? "—"} on {when(cur.updated_at)} ·{" "}
              {cur.ack_at ? <span className="text-green-700">read &amp; understood on {when(cur.ack_at)}</span> : <span className="text-amber-700">not confirmed yet</span>}
            </p>
          )}
          <textarea
            value={body}
            onChange={(e) => setBody(e.target.value)}
            rows={14}
            maxLength={20000}
            placeholder={HINT}
            className="w-full rounded-md border border-slate-300 p-3 font-mono text-sm"
          />
          <p className="text-xs text-slate-500">
            One point per line. Start a line with <b>#</b> for a heading (e.g. &quot;# Daily&quot;). When you save, the employee is told and
            must tick &quot;I have read and understood&quot; again.
          </p>
          {body.trim() && (
            <details className="rounded-md border border-slate-200 p-3">
              <summary className="cursor-pointer text-xs font-medium text-slate-600">Preview (how the employee sees it)</summary>
              <div className="mt-2"><Body text={body} /></div>
            </details>
          )}
          {!!data?.history?.length && data.history.length > 1 && (
            <div>
              <button type="button" className="inline-flex items-center gap-1 text-xs text-navy-600 hover:underline" onClick={() => setShowHistory((s) => !s)}>
                <History className="h-3.5 w-3.5" /> Earlier versions ({data.history.length - 1})
              </button>
              {showHistory && (
                <ul className="mt-2 space-y-2">
                  {data.history.slice(1).map((v) => (
                    <li key={v.id} className="rounded-md border border-slate-200 bg-slate-50 p-2 text-xs">
                      <div className="mb-1 text-slate-500">
                        {when(v.updated_at)} by {v.updated_by ?? "—"} · {v.ack_at ? `confirmed ${when(v.ack_at)}` : "not confirmed"}
                      </div>
                      <pre className="whitespace-pre-wrap font-sans text-slate-700">{v.body}</pre>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

/** The list page: everyone, whether theirs is set and confirmed. */
export function ResponsibilitiesPage() {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [q, setQ] = useState("");

  const load = () => svc.people().then(setPeople).catch((e) => setErr(errorMessage(e)));
  useEffect(() => { load(); }, []);

  const shown = (people ?? []).filter((p) => !q || p.name.toLowerCase().includes(q.toLowerCase()));
  const notSet = (people ?? []).filter((p) => !p.set).length;
  const pending = (people ?? []).filter((p) => p.set && !p.acknowledged).length;

  return (
    <>
      <PageHeader title="Roles & responsibilities" subtitle="Write each person's duties. They read them on their dashboard and confirm." />
      {err && <Alert>{err}</Alert>}
      {!people ? <Spinner /> : (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name…" className="w-56 rounded-md border border-slate-300 px-3 py-1.5" />
            <span className="text-slate-600">{notSet} not set · {pending} waiting for confirmation</span>
          </div>
          <Card>
            <ul className="divide-y divide-slate-100">
              {shown.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium text-slate-900">{p.name}{p.role === "admin" && " (Boss)"}</div>
                    <div className="text-xs text-slate-500">{p.designation ?? ""}</div>
                  </div>
                  <span className="text-xs">
                    {!p.set ? (
                      <span className="inline-flex items-center gap-1 text-slate-500"><Circle className="h-3.5 w-3.5" /> Not set</span>
                    ) : p.acknowledged ? (
                      <span className="inline-flex items-center gap-1 text-green-700"><CheckCircle2 className="h-3.5 w-3.5" /> Read &amp; understood</span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-amber-700"><Circle className="h-3.5 w-3.5" /> Not confirmed yet</span>
                    )}
                  </span>
                  <Button variant="secondary" className="!px-3 !py-1 text-xs" onClick={() => setEditing(p.id)}>{p.set ? "View / change" : "Write"}</Button>
                </li>
              ))}
            </ul>
          </Card>
        </>
      )}
      {editing !== null && <ResponsibilitiesEditor userId={editing} onClose={() => setEditing(null)} onSaved={load} />}
    </>
  );
}
