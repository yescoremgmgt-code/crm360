"use client";

import { Download, ExternalLink, MessageCircle, Paperclip, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, cx, Field, Modal, PageHeader, SelectField, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime, timeAgo } from "@/lib/format";
import {
  waLeadsService, waQuery, type MetaJob, type MetaJobList, type MetaSendResult, type WaEventList, type WaFilters, type WaLeadDetail, type WaLeadList, type WaMessage,
} from "@/services/waLeads";

type Mark = "doctor" | "printer" | "other";
const MARK_BTNS: { k: Mark; label: string; cls: string }[] = [
  { k: "doctor", label: "Doctor", cls: "bg-sky-600 hover:bg-sky-700" },
  { k: "printer", label: "Printer", cls: "bg-red-600 hover:bg-red-700" },
  { k: "other", label: "Other", cls: "bg-slate-500 hover:bg-slate-600" },
];
const META_TONE: Record<string, "green" | "amber" | "red" | "slate"> = { sent: "green", queued: "amber", failed: "red", not_reportable: "slate", cancelled: "slate" };

/** v2.120: what "Send to Meta" did, in words */
function sendText(r: MetaSendResult): string {
  if (!r.tried) return r.waiting_keys ? "Nothing could be sent yet — the Meta keys for it aren't on the server." : "Nothing to send — every marked lead has already gone to Meta.";
  const parts = [`${r.sent} sent to Meta`];
  if (r.failed) parts.push(`${r.failed} failed (see the Meta log)`);
  if (r.not_reportable) parts.push(`${r.not_reportable} not reportable (no ad click ID)`);
  if (r.left) parts.push(`${r.left} more still to send — press Send again`);
  return parts.join(" · ") + ".";
}

const STATUS_TONE: Record<string, "amber" | "blue" | "red" | "slate"> = { pending: "amber", doctor: "blue", printer: "red", other: "slate" };
const fmtPhone = (p: string) => (p.startsWith("91") && p.length === 12 ? `+91 ${p.slice(2, 7)} ${p.slice(7)}` : `+${p}`);

/** v2.117 (Boss, 2 Jan 2027): WhatsApp Leads — every WhatsApp enquiry from MSG91 on one page. Phase 1: collect.
 * (Phase 2 adds Doctor / Printer / Other marking and the Meta reporting.) */
export function WaLeads() {
  const [tab, setTab] = useState<"leads" | "log" | "meta">("leads");
  const [sel, setSel] = useState<number[]>([]); // v2.118: bulk marking
  const [marking, setMarking] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendMsg, setSendMsg] = useState<string | null>(null);
  async function doSend(ids?: number[]) { // v2.120: only when pressed
    setSending(true); setErr(null); setSendMsg(null);
    try { setSendMsg(sendText(await waLeadsService.metaSend(ids))); setSel([]); load(); } catch (e) { setErr(errorMessage(e)); } finally { setSending(false); }
  }
  async function doMark(ids: number[], st: Mark) {
    if (!ids.length) return;
    setMarking(true); setErr(null);
    try { await waLeadsService.mark(ids, st); setSel([]); load(); } catch (e) { setErr(errorMessage(e)); } finally { setMarking(false); }
  }
  const [f, setF] = useState<WaFilters>({ page: 1 });
  const [search, setSearch] = useState("");
  const [r, setR] = useState<WaLeadList | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  const load = useCallback(() => {
    setErr(null);
    waLeadsService.list(f).then(setR).catch((e) => setErr(errorMessage(e)));
  }, [f]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { // new enquiries appear without reloading
    const t = window.setInterval(() => { if (document.visibilityState === "visible" && tab === "leads") load(); }, 30000);
    return () => window.clearInterval(t);
  }, [load, tab]);
  useEffect(() => {
    const t = window.setTimeout(() => setF((x) => (x.search === search ? x : { ...x, search, page: 1 })), 400);
    return () => window.clearTimeout(t);
  }, [search]);

  const set = (k: keyof WaFilters, v: string) => setF((x) => ({ ...x, [k]: v, page: 1 }));
  const pages = r ? Math.max(1, Math.ceil(r.total / r.page_size)) : 1;
  const { page: _p, ...exportFilters } = f;

  return (
    <>
      <PageHeader title="WhatsApp Leads"
        subtitle="Every WhatsApp enquiry on our Yes Print numbers (through MSG91) — one lead per mobile number, with all its messages."
        actions={tab === "leads" ? (
          <div className="flex flex-wrap gap-2">
          {r?.can_mark && (
            <Button loading={sending} disabled={!r.meta_pending} onClick={() => doSend()}
              title="Sends the Doctor / Printer markings that haven't gone to Meta yet. Nothing is sent by itself.">
              Send to Meta{r.meta_pending ? ` (${r.meta_pending})` : ""}
            </Button>
          )}
          <a href={`/api/wa-leads/export?${waQuery(exportFilters)}`} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            <Download className="h-4 w-4" aria-hidden /> Excel
          </a>
          </div>
        ) : undefined} />

      <div className="mb-4 flex gap-1 border-b border-slate-200">
        {([["leads", "Leads"], ["meta", "Meta log"], ["log", `Raw log${r?.errors ? ` (${r.errors} error${r.errors > 1 ? "s" : ""})` : ""}`]] as const).map(([k, label]) => (
          <button key={k} type="button" onClick={() => setTab(k)}
            className={cx("-mb-px border-b-2 px-4 py-2 text-sm font-medium", tab === k ? "border-navy-700 text-navy-800" : "border-transparent text-slate-500 hover:text-slate-800")}>
            {label}
          </button>
        ))}
      </div>

      {r && !r.webhook_ready && (
        <div className="mb-4"><Alert tone="amber">
          Not connected yet: the MSG91 secret (MSG91_WEBHOOK_SECRET) isn&apos;t set on the server, so no enquiries can come in. See the setup steps.
        </Alert></div>
      )}
      {r && tab === "leads" && r.can_mark && (!r.meta_ready.doctor || !r.meta_ready.printer) && (
        <div className="mb-4"><Alert tone="navy">
          Markings are saved. Nothing goes to Meta by itself — it goes only when you press <b>Send to Meta</b>, and that works
          once these are added on the server: {r.meta_ready.missing.join(", ")}.
        </Alert></div>
      )}
      {sendMsg && <div className="mb-3"><Alert tone="green">{sendMsg}</Alert></div>}
      {err && <div className="mb-3"><Alert>{err}</Alert></div>}

      {tab === "log" ? <RawLog onChanged={load} /> : tab === "meta" ? <MetaLog /> : (
        <>
          {r && (
            <div className="mb-3 flex flex-wrap gap-1.5">
              {[["", `All (${Object.values(r.counts).reduce((a, b) => a + b, 0)})`], ...Object.entries(r.statuses).map(([k, v]) => [k, `${v} (${r.counts[k] ?? 0})`])].map(([k, label]) => (
                <button key={k} type="button" onClick={() => set("status", k)}
                  className={cx("rounded-full border px-3 py-1 text-sm", (f.status ?? "") === k ? "border-navy-700 bg-navy-700 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50")}>
                  {label}
                </button>
              ))}
            </div>
          )}
          <Card className="mb-4 grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-5">
            <Field label="Search name or phone" name="wa-search" value={search} onChange={(e) => setSearch(e.target.value)} />
            <SelectField label="Received on number" name="wa-number" value={f.number ?? ""} onChange={(v) => set("number", v)}
              options={[{ value: "", label: "All numbers" }, ...(r?.numbers ?? []).map((n) => ({ value: n.number, label: `${fmtPhone(n.number)}${n.label ? ` · ${n.label}` : ""}` }))]} />
            <SelectField label="Ad" name="wa-ad" value={f.ad ?? ""} onChange={(v) => set("ad", v)}
              options={[{ value: "", label: "All" }, { value: "with_ad", label: "From an ad" }, { value: "no_ad", label: "No ad details" },
                ...(r?.ads ?? []).map((a) => ({ value: a.ad_id, label: `${a.headline || "Ad"} · ${a.ad_id} (${a.leads})` }))]} />
            <Field label="From" name="wa-from" type="date" value={f.date_from ?? ""} onChange={(e) => set("date_from", e.target.value)} />
            <Field label="To" name="wa-to" type="date" value={f.date_to ?? ""} onChange={(e) => set("date_to", e.target.value)} />
          </Card>

          {r?.can_mark && sel.length > 0 && (
            <div className="sticky top-0 z-10 mb-3 flex flex-wrap items-center gap-2 rounded-lg bg-navy-900 px-3 py-2 text-sm text-white shadow">
              <b>{sel.length} selected</b> — mark as:
              {MARK_BTNS.map((b) => (
                <button key={b.k} type="button" disabled={marking} onClick={() => doMark(sel, b.k)}
                  className={cx("rounded px-3 py-1 text-xs font-semibold text-white disabled:opacity-50", b.cls)}>{b.label}</button>
              ))}
              <button type="button" disabled={sending} onClick={() => doSend(sel)}
                className="ml-2 rounded bg-emerald-600 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50">Send selected to Meta</button>
              <button type="button" className="ml-auto text-xs underline" onClick={() => setSel([])}>Clear</button>
            </div>
          )}
          {!r ? <Spinner /> : r.items.length === 0 ? (
            <Card className="p-8 text-center text-sm text-slate-500">No WhatsApp leads{f.search || f.status || f.number || f.ad || f.date_from || f.date_to ? " match these filters" : " yet"}.</Card>
          ) : (
            <Card className="overflow-x-auto">
              <table className="w-full min-w-[900px] text-sm">
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    {r.can_mark && (
                      <th className="w-8 px-3 py-2">
                        <input type="checkbox" aria-label="Select all on this page" checked={r.items.length > 0 && r.items.every((x) => sel.includes(x.id))}
                          onChange={(e) => setSel(e.target.checked ? Array.from(new Set([...sel, ...r.items.map((x) => x.id)])) : sel.filter((i) => !r.items.some((x) => x.id === i)))} />
                      </th>
                    )}
                    <th className="px-3 py-2">Lead</th><th className="px-3 py-2">Received on</th><th className="px-3 py-2">Ad</th>
                    <th className="px-3 py-2">First message</th><th className="px-3 py-2">First / last</th><th className="px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {r.items.map((x) => (
                    <tr key={x.id} onClick={() => setOpen(x.id)} className={cx("cursor-pointer border-t border-slate-100 align-top hover:bg-slate-50", sel.includes(x.id) && "bg-sky-50")}>
                      {r.can_mark && (
                        <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                          <input type="checkbox" aria-label={`Select ${x.name || x.phone}`} checked={sel.includes(x.id)}
                            onChange={(e) => setSel((p) => (e.target.checked ? [...p, x.id] : p.filter((i) => i !== x.id)))} />
                        </td>
                      )}
                      <td className="px-3 py-2">
                        <div className="font-medium text-slate-900">{x.name || "—"}</div>
                        <div className="tabular-nums text-xs text-slate-600">{fmtPhone(x.phone)}</div>
                      </td>
                      <td className="px-3 py-2 text-xs text-slate-700">
                        {x.first_number ? fmtPhone(x.first_number) : "—"}
                        {x.first_number_label && <div className="text-slate-500">{x.first_number_label}</div>}
                      </td>
                      <td className="max-w-[200px] px-3 py-2 text-xs">
                        {x.ad_id ? (
                          <>
                            <div className="truncate font-medium text-slate-800" title={x.ad_headline ?? ""}>{x.ad_headline || "Ad"}</div>
                            <div className="text-slate-500">ID {x.ad_id}{x.has_click_id ? " · click ID ✓" : ""}</div>
                          </>
                        ) : <span className="text-slate-400">—</span>}
                      </td>
                      <td className="max-w-[320px] px-3 py-2 text-xs text-slate-700"><div className="line-clamp-2">{x.first_text || "—"}</div></td>
                      <td className="whitespace-nowrap px-3 py-2 text-xs text-slate-600">
                        {formatDateTime(x.first_message_at)}
                        <div className="text-slate-400">last {timeAgo(x.last_message_at)} · {x.message_count} msg</div>
                      </td>
                      <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                        <Badge tone={STATUS_TONE[x.status] ?? "slate"}>{x.status_label}</Badge>
                        {x.marked_by && <div className="mt-0.5 text-[11px] text-slate-500">{x.marked_by} · {timeAgo(x.marked_at ?? null)}</div>}
                        {x.meta && <div className="mt-0.5"><Badge tone={META_TONE[x.meta.status] ?? "slate"}>Meta: {x.meta.status_label}</Badge></div>}
                        {r.can_mark && (
                          <div className="mt-1 flex gap-1">
                            {MARK_BTNS.filter((b) => b.k !== x.status).map((b) => (
                              <button key={b.k} type="button" disabled={marking} onClick={() => doMark([x.id], b.k)}
                                className={cx("rounded px-2 py-0.5 text-[11px] font-semibold text-white disabled:opacity-50", b.cls)}>{b.label}</button>
                            ))}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
          {r && pages > 1 && (
            <div className="mt-3 flex items-center justify-end gap-2 text-sm">
              <Button variant="secondary" disabled={r.page <= 1} onClick={() => setF((x) => ({ ...x, page: (x.page ?? 1) - 1 }))}>Previous</Button>
              <span className="text-slate-600">Page {r.page} of {pages} · {r.total} leads</span>
              <Button variant="secondary" disabled={r.page >= pages} onClick={() => setF((x) => ({ ...x, page: (x.page ?? 1) + 1 }))}>Next</Button>
            </div>
          )}
        </>
      )}
      {open !== null && <LeadModal id={open} onClose={() => setOpen(null)} onChanged={load} />}
    </>
  );
}

function LeadModal({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const [d, setD] = useState<WaLeadDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const get = useCallback(() => { waLeadsService.get(id).then(setD).catch((e) => setErr(errorMessage(e))); }, [id]);
  useEffect(() => { get(); }, [get]);
  async function markAs(st: Mark) {
    setBusy(true); setErr(null);
    try { await waLeadsService.mark([id], st); get(); onChanged(); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  return (
    <Modal open onClose={onClose} size="lg" title={d ? `${d.name || "WhatsApp lead"} · ${fmtPhone(d.phone)}` : "WhatsApp lead"}
      footer={<Button variant="ghost" onClick={onClose}>Close</Button>}>
      {err && <Alert>{err}</Alert>}
      {!d ? (!err && <Spinner />) : (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={STATUS_TONE[d.status] ?? "slate"}>{d.status_label}</Badge>
            <span className="text-slate-600">{d.message_count} message(s) · first {formatDateTime(d.first_message_at)}</span>
            <a href={`https://wa.me/${d.phone}`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 hover:underline">
              <MessageCircle className="h-3.5 w-3.5" aria-hidden /> Open in WhatsApp
            </a>
          </div>
          {/* v2.118: marking */}
          <div className="mb-4 rounded-lg p-3 ring-1 ring-slate-200">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-semibold text-slate-900">Mark as:</span>
              {d.can_mark ? MARK_BTNS.map((b) => (
                <button key={b.k} type="button" disabled={busy || d.status === b.k} onClick={() => markAs(b.k)}
                  className={cx("rounded-lg px-3 py-1.5 text-sm font-semibold text-white disabled:cursor-default", d.status === b.k ? "ring-2 ring-offset-1 ring-slate-900" : "", b.cls, busy && "opacity-60")}>
                  {d.status === b.k ? "✓ " : ""}{b.label}
                </button>
              )) : <span className="text-xs text-slate-500">(the Boss, Hitesh or Satish Sir mark leads)</span>}
            </div>
            {d.marked_by && <p className="mt-1 text-xs text-slate-600">Marked {d.status_label} by <b>{d.marked_by}</b>, {formatDateTime(d.marked_at ?? null)}</p>}
            {!d.ctwa_clid && <p className="mt-1 text-xs text-amber-700">No Meta ad click ID for this lead — if marked Doctor it can&apos;t be reported to Meta (Printer still works).</p>}
            {d.history.length > 0 && (
              <details className="mt-2 text-xs text-slate-600">
                <summary className="cursor-pointer font-medium text-slate-700">History ({d.history.length})</summary>
                <ul className="mt-1 space-y-0.5">
                  {d.history.map((h, i) => (
                    <li key={i}>{formatDateTime(h.at)} — {h.by ?? "—"}: {h.old_label ?? "—"} → <b>{h.new_label}</b>{h.note ? ` (${h.note})` : ""}</li>
                  ))}
                </ul>
              </details>
            )}
            {d.meta_calls.length > 0 && (
              <div className="mt-2 space-y-1 text-xs">
                <div className="flex items-center gap-2 font-medium text-slate-700">Meta
                  {d.can_retry && d.meta_calls.some((j) => j.status === "queued" || j.status === "failed") && (
                    <Button variant="secondary" loading={busy} onClick={async () => {
                      setBusy(true); setErr(null);
                      try { const x = await waLeadsService.metaSend([id]); window.alert(sendText(x)); get(); onChanged(); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
                    }}>Send this lead to Meta</Button>
                  )}
                </div>
                {d.meta_calls.map((j) => <MetaLine key={j.id} j={j} canRetry={d.can_retry} onDone={get} />)}
              </div>
            )}
          </div>
          <div className="mb-4 rounded-lg bg-slate-50 p-3 text-xs text-slate-700 ring-1 ring-slate-200">
            <div className="mb-1 font-semibold text-slate-900">Ad details (from Meta, as received)</div>
            {d.referral ? (
              <dl className="grid grid-cols-[120px_1fr] gap-x-2 gap-y-0.5">
                {Object.entries(d.referral).map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="text-slate-500">{k}</dt>
                    <dd className="break-all">{k.endsWith("_url") && typeof v === "string" ? <a href={v} target="_blank" rel="noreferrer" className="text-navy-700 hover:underline">{v}</a> : typeof v === "string" ? v : JSON.stringify(v)}</dd>
                  </div>
                ))}
              </dl>
            ) : <p className="text-slate-500">None received — this enquiry didn&apos;t come with ad details (or MSG91 didn&apos;t pass them on).</p>}
          </div>
          <div className="max-h-[55vh] space-y-2 overflow-auto pr-1">
            {d.messages.map((m) => <MessageBubble key={m.id} m={m} />)}
          </div>
        </>
      )}
    </Modal>
  );
}

function show(v: unknown): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "string") return v;
  const o = v as Record<string, unknown>;
  const t = (o.text ?? o.title ?? o.payload ?? (o.button_reply as Record<string, unknown> | undefined)?.title ?? (o.list_reply as Record<string, unknown> | undefined)?.title) as string | undefined;
  return t ?? JSON.stringify(v);
}

function MessageBubble({ m }: { m: WaMessage }) {
  const img = m.media_link && (m.media_type ?? "").startsWith("image/");
  const audio = m.media_link && (m.media_type ?? "").startsWith("audio/");
  return (
    <div className="max-w-[85%] rounded-xl bg-emerald-50 px-3 py-2 text-sm ring-1 ring-emerald-100">
      <div className="mb-1 flex flex-wrap gap-x-2 text-[11px] text-slate-500">
        <span>{formatDateTime(m.sent_at ?? m.received_at)}</span>
        {m.number && <span>→ {fmtPhone(m.number)}{m.number_label ? ` (${m.number_label})` : ""}</span>}
        {m.content_type && m.content_type !== "text" && <span className="uppercase">{m.content_type}</span>}
        {m.referral && <Badge tone="blue">from ad</Badge>}
      </div>
      {m.text && <p className="whitespace-pre-wrap text-slate-900">{m.text}</p>}
      {m.button != null && <p className="text-slate-800">Button: <b>{show(m.button)}</b></p>}
      {m.interactive != null && <p className="text-slate-800">Reply: <b>{show(m.interactive)}</b></p>}
      {m.location && <p className="text-slate-800">Location: {String(m.location.latitude ?? "")}, {String(m.location.longitude ?? "")}</p>}
      {img && <a href={m.media_link!} target="_blank" rel="noreferrer"><img src={m.media_link!} alt="" className="mt-1 max-h-60 rounded" /></a>}
      {audio && <audio controls src={m.media_link!} className="mt-1 w-full" />}
      {m.media_link && !img && !audio && (
        <a href={m.media_link} className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-navy-700 hover:underline">
          <Paperclip className="h-3.5 w-3.5" aria-hidden /> {m.media_filename || "Attachment"}
        </a>
      )}
      {m.media_status === "pending" && <p className="mt-1 text-xs text-amber-700">Attachment being saved…</p>}
      {m.media_status === "failed" && <p className="mt-1 text-xs text-red-700">Attachment couldn&apos;t be saved: {m.media_error}</p>}
      {m.caption && <p className="mt-1 whitespace-pre-wrap text-slate-800">{m.caption}</p>}
    </div>
  );
}

const EV_TONE: Record<string, "green" | "slate" | "amber" | "red"> = { processed: "green", duplicate: "slate", ignored: "slate", new: "amber", error: "red" };

function RawLog({ onChanged }: { onChanged: () => void }) {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [r, setR] = useState<WaEventList | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const load = useCallback(() => { waLeadsService.events(status, page).then(setR).catch((e) => setErr(errorMessage(e))); }, [status, page]);
  useEffect(() => { load(); }, [load]);
  const pages = r ? Math.max(1, Math.ceil(r.total / r.page_size)) : 1;
  return (
    <>
      <p className="mb-3 text-sm text-slate-600">
        Every request MSG91 sent, exactly as received. Use it to check what MSG91 sends — especially whether the ad details
        (<code>referral</code>, with <code>ctwa_clid</code>) come through — and to see anything that couldn&apos;t be read.
      </p>
      <div className="mb-3 flex flex-wrap items-center gap-1.5">
        {["", "processed", "error", "duplicate", "ignored", "new"].map((k) => (
          <button key={k} type="button" onClick={() => { setStatus(k); setPage(1); }}
            className={cx("rounded-full border px-3 py-1 text-sm", status === k ? "border-navy-700 bg-navy-700 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50")}>
            {k ? `${k[0].toUpperCase()}${k.slice(1)} (${r?.counts[k] ?? 0})` : "All"}
          </button>
        ))}
        <button type="button" onClick={load} className="ml-auto inline-flex items-center gap-1 text-sm text-navy-700 hover:underline"><RefreshCw className="h-3.5 w-3.5" aria-hidden /> Refresh</button>
      </div>
      {err && <div className="mb-3"><Alert>{err}</Alert></div>}
      {!r ? <Spinner /> : r.items.length === 0 ? <Card className="p-8 text-center text-sm text-slate-500">Nothing received yet.</Card> : (
        <Card className="divide-y divide-slate-100">
          {r.items.map((e) => (
            <div key={e.id} className="p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs text-slate-500">#{e.id}</span>
                <Badge tone={EV_TONE[e.status] ?? "slate"}>{e.status}</Badge>
                <span className="text-xs text-slate-600">{formatDateTime(e.received_at)}</span>
                {e.customer && <span className="text-xs text-slate-700">from {e.customer}</span>}
                {e.has_referral && <Badge tone="blue">ad details found</Badge>}
                {e.attempts > 1 && <span className="text-xs text-slate-400">tried {e.attempts}×</span>}
                <button type="button" className="ml-auto text-xs font-medium text-navy-700 hover:underline" onClick={() => setOpenId(openId === e.id ? null : e.id)}>
                  {openId === e.id ? "Hide" : "Show"} request
                </button>
                {r.can_manage && (e.status === "error" || e.status === "new") && e.payload != null && (
                  <Button variant="secondary" loading={busy === e.id} onClick={async () => {
                    setBusy(e.id);
                    try { await waLeadsService.reprocess(e.id); load(); onChanged(); } catch (x) { setErr(errorMessage(x)); } finally { setBusy(null); }
                  }}>Process again</Button>
                )}
              </div>
              {e.error && <p className="mt-1 text-xs text-red-700">{e.error}</p>}
              {openId === e.id && (
                <pre className="mt-2 max-h-96 overflow-auto rounded bg-slate-900 p-3 text-[11px] leading-relaxed text-slate-100">
                  {e.payload != null ? JSON.stringify(e.payload, null, 2) : e.raw_text || "(empty)"}
                </pre>
              )}
            </div>
          ))}
        </Card>
      )}
      {r && pages > 1 && (
        <div className="mt-3 flex items-center justify-end gap-2 text-sm">
          <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <span className="text-slate-600">Page {page} of {pages}</span>
          <Button variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
      <p className="mt-4 flex items-center gap-1 text-xs text-slate-400"><ExternalLink className="h-3 w-3" aria-hidden /> Requests are kept as received, for checking. Nothing here is sent anywhere.</p>
    </>
  );
}


function MetaLine({ j, canRetry, onDone }: { j: MetaJob; canRetry: boolean; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Badge tone={META_TONE[j.status] ?? "slate"}>{j.status_label}</Badge>
      <span className="text-slate-700">{j.action_label}</span>
      <span className="text-slate-400">{formatDateTime(j.sent_at ?? j.created_at)}{j.attempts > 1 ? ` · tried ${j.attempts}×` : ""}</span>
      {canRetry && (j.status === "failed" || j.status === "queued") && (
        <button type="button" disabled={busy} className="font-medium text-navy-700 hover:underline disabled:opacity-50" onClick={async () => {
          setBusy(true);
          try { const x = await waLeadsService.metaRetry(j.id); window.alert(sendText(x)); onDone(); }
          catch (e) { window.alert(errorMessage(e)); } finally { setBusy(false); }
        }}>{j.status === "failed" ? "Send again" : "Send now"}</button>
      )}
      {j.last_error && <span className="basis-full text-[11px] text-slate-500">{j.last_error}</span>}
    </div>
  );
}

/** v2.118: every call to Meta — Doctor (QualifiedLead) and Printer (exclusion audience) — with Meta's answer. */
function MetaLog() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [r, setR] = useState<MetaJobList | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const load = useCallback(() => { waLeadsService.metaLog(status, page).then(setR).catch((e) => setErr(errorMessage(e))); }, [status, page]);
  useEffect(() => { load(); }, [load]);
  const pages = r ? Math.max(1, Math.ceil(r.total / r.page_size)) : 1;
  return (
    <>
      <p className="mb-3 text-sm text-slate-600">
        Doctor → a <b>QualifiedLead</b> event to Meta (only leads with an ad click ID). Printer → the number is added to the
        <b> exclusion audience</b> (removed again if the marking changes). Other → nothing.
      </p>
      {r && (!r.ready.doctor || !r.ready.printer) && (
        <div className="mb-3"><Alert tone="amber">The Meta keys aren&apos;t on the server yet: {r.ready.missing.join(", ")}. Calls stay &quot;Not sent yet&quot; — nothing is sent until you press Send to Meta.</Alert></div>
      )}
      <div className="mb-3 flex flex-wrap items-center gap-1.5">
        {[["", "All"], ...Object.entries(r?.statuses ?? {})].map(([k, label]) => (
          <button key={k} type="button" onClick={() => { setStatus(k); setPage(1); }}
            className={cx("rounded-full border px-3 py-1 text-sm", status === k ? "border-navy-700 bg-navy-700 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50")}>
            {label}{k ? ` (${r?.counts[k] ?? 0})` : ""}
          </button>
        ))}
        <button type="button" onClick={load} className="ml-auto inline-flex items-center gap-1 text-sm text-navy-700 hover:underline"><RefreshCw className="h-3.5 w-3.5" aria-hidden /> Refresh</button>
      </div>
      {err && <div className="mb-3"><Alert>{err}</Alert></div>}
      {!r ? <Spinner /> : r.items.length === 0 ? <Card className="p-8 text-center text-sm text-slate-500">No Meta calls yet — they start when leads are marked Doctor or Printer.</Card> : (
        <Card className="divide-y divide-slate-100">
          {r.items.map((j) => (
            <div key={j.id} className="p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-slate-900">{j.lead_name || "—"}</span>
                <span className="tabular-nums text-xs text-slate-600">{j.lead_phone ? fmtPhone(j.lead_phone) : ""}</span>
                <button type="button" className="ml-auto text-xs font-medium text-navy-700 hover:underline" onClick={() => setOpenId(openId === j.id ? null : j.id)}>
                  {openId === j.id ? "Hide" : "Show"} Meta&apos;s answer
                </button>
              </div>
              <div className="mt-1"><MetaLine j={j} canRetry={r.can_retry} onDone={load} /></div>
              <div className="mt-0.5 text-[11px] text-slate-400">by {j.requested_by ?? "—"}{j.fbtrace_id ? ` · fbtrace ${j.fbtrace_id}` : ""}</div>
              {openId === j.id && (
                <pre className="mt-2 max-h-72 overflow-auto rounded bg-slate-900 p-3 text-[11px] text-slate-100">{j.response != null ? JSON.stringify(j.response, null, 2) : "(nothing yet)"}</pre>
              )}
            </div>
          ))}
        </Card>
      )}
      {r && pages > 1 && (
        <div className="mt-3 flex items-center justify-end gap-2 text-sm">
          <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <span className="text-slate-600">Page {page} of {pages}</span>
          <Button variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </>
  );
}
