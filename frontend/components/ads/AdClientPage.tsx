"use client";

import { ArrowLeft, Download, History, Paperclip, Pencil, Plus, Printer, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { ClientFormModal } from "@/components/ads/ClientFormModal";
import { EntryModal } from "@/components/ads/EntryModal";
import { Alert, Badge, Button, Card, Modal, Spinner, TextAreaField, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { DATE_PRESETS, presetRange, type DatePreset } from "@/lib/dateRanges";
import { formatDateTime } from "@/lib/format";
import {
  adsService, balanceText, balanceTone, inr, type AdEntry, type AdOptions, type AdStatement, type EntryKind,
} from "@/services/adAccounts";

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
const ACTIONS: Record<string, string> = {
  added: "added an entry", edited: "edited an entry", deleted: "deleted an entry",
  client_added: "added the client", client_edited: "edited the client details",
};

function describe(d: Record<string, unknown> | null): string {
  if (!d) return "";
  const kind = d.kind === "spend" ? `Ad spend (${d.platform})` : d.kind === "payment" ? "Payment" : d.kind === "fee" ? "Fee" : null;
  if (kind) return `${kind} ₹${Number(d.amount).toLocaleString("en-IN")} on ${d.entry_date}`;
  return Object.entries(d).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ");
}

/** v2.18: one ad client's passbook — spend, payments, fees and the running balance. */
export function AdClientPage({ id, base }: { id: number; base: "/admin" | "/employee" }) {
  const [data, setData] = useState<AdStatement | null>(null);
  const [opts, setOpts] = useState<AdOptions | null>(null);
  const [preset, setPreset] = useState<DatePreset>("all");
  const [range, setRange] = useState({ start: "", end: "" });
  const [platform, setPlatform] = useState("");
  const [kind, setKind] = useState("");
  const [adding, setAdding] = useState<EntryKind | null>(null);
  const [editing, setEditing] = useState<AdEntry | null>(null);
  const [deleting, setDeleting] = useState<AdEntry | null>(null);
  const [reason, setReason] = useState("");
  const [editClient, setEditClient] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    adsService.options().then(setOpts).catch((e) => setError(errorMessage(e)));
  }, []);

  useEffect(() => {
    adsService.statement(id, { start: range.start || undefined, end: range.end || undefined, platform: platform || undefined, kind: kind || undefined })
      .then(setData).catch((e) => setError(errorMessage(e)));
  }, [id, range.start, range.end, platform, kind, reload]);

  async function doDelete() {
    if (!deleting) return;
    setBusy(true);
    setError(null);
    try {
      await adsService.deleteEntry(deleting.id, reason.trim());
      setDeleting(null);
      setReason("");
      setReload((n) => n + 1);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (error && !data) return <Alert>{error}</Alert>;
  if (!data) return <Spinner />;
  const c = data.client;
  const p = data.period;
  const filtered = !!(range.start || range.end || platform || kind);
  const saved = () => { setAdding(null); setEditing(null); setReload((n) => n + 1); };

  return (
    <>
      <Link href={`${base}/ads`} className="mb-3 inline-flex items-center gap-1 text-sm text-navy-700 hover:underline">
        <ArrowLeft className="h-4 w-4" aria-hidden /> All ad clients
      </Link>

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900 sm:text-2xl">
            {c.name} {!c.is_active && <Badge>Stopped</Badge>}
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            {[c.business_name, c.business_type, c.city, c.phone].filter(Boolean).join(" · ")}
            {c.handled_by && <> · handled by <b>{c.handled_by}</b></>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => setEditClient(true)}><Pencil className="h-4 w-4" aria-hidden /> Edit client</Button>
          <a href={adsService.pdfUrl(id, range.start || undefined, range.end || undefined, false)} target="_blank" rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            <Printer className="h-4 w-4" aria-hidden /> View statement
          </a>
          <a href={adsService.pdfUrl(id, range.start || undefined, range.end || undefined)}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            <Download className="h-4 w-4" aria-hidden /> Download PDF
          </a>
        </div>
      </div>

      {error && <div className="mb-3"><Alert>{error}</Alert></div>}

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card className={cx("p-4", Number(c.balance) < 0 ? "ring-2 ring-red-200" : Number(c.balance) > 0 ? "ring-2 ring-emerald-200" : "")}>
          <p className="text-xs text-slate-500">Balance now</p>
          <p className={cx("mt-1 text-xl font-semibold tabular-nums", Number(c.balance) < 0 ? "text-red-700" : Number(c.balance) > 0 ? "text-emerald-700" : "text-slate-900")}>
            {balanceText(c.balance)}
          </p>
          <p className="mt-1 text-xs text-slate-600">{Number(c.balance) < 0 ? "Client has to pay us" : Number(c.balance) > 0 ? "Client's money left with us" : "Nothing due"}</p>
        </Card>
        <Card className="p-4"><p className="text-xs text-slate-500">Total ad spend</p><p className="mt-1 text-xl font-semibold tabular-nums">{inr(c.total_spend)}</p></Card>
        <Card className="p-4"><p className="text-xs text-slate-500">Total our fee</p><p className="mt-1 text-xl font-semibold tabular-nums">{inr(c.total_fee)}</p>
          {c.default_fee && <p className="mt-1 text-xs text-slate-600">Usual: {inr(c.default_fee)}/month</p>}</Card>
        <Card className="p-4"><p className="text-xs text-slate-500">Total received</p><p className="mt-1 text-xl font-semibold tabular-nums">{inr(c.total_paid)}</p>
          {Number(c.opening_balance) !== 0 && <p className="mt-1 text-xs text-slate-600">Opening: {balanceText(c.opening_balance)}</p>}</Card>
      </div>

      <div className="mb-3 flex flex-wrap gap-2">
        <Button onClick={() => setAdding("spend")}><Plus className="h-4 w-4" aria-hidden /> Ad spend</Button>
        <Button onClick={() => setAdding("payment")}><Plus className="h-4 w-4" aria-hidden /> Payment received</Button>
        <Button onClick={() => setAdding("fee")}><Plus className="h-4 w-4" aria-hidden /> Our fee</Button>
        <Button variant="ghost" onClick={() => setShowHistory(true)}><History className="h-4 w-4" aria-hidden /> History</Button>
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <select value={preset} aria-label="Period" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          onChange={(e) => {
            const v = e.target.value as DatePreset;
            setPreset(v);
            if (v !== "custom") setRange(presetRange(v));
            else if (!range.start && !range.end) setRange(presetRange("month"));
          }}>
          {DATE_PRESETS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
        {preset === "custom" && (
          <>
            <input type="date" aria-label="From" className="rounded-lg border border-slate-300 px-2 py-1.5 text-sm" value={range.start}
              max={range.end || undefined} onChange={(e) => setRange((r) => ({ ...r, start: e.target.value }))} />
            <input type="date" aria-label="To" className="rounded-lg border border-slate-300 px-2 py-1.5 text-sm" value={range.end}
              min={range.start || undefined} onChange={(e) => setRange((r) => ({ ...r, end: e.target.value }))} />
          </>
        )}
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Type" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
          <option value="">All types</option>
          {opts && Object.entries(opts.kinds).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select value={platform} onChange={(e) => setPlatform(e.target.value)} aria-label="Platform" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
          <option value="">All platforms</option>
          {opts && Object.entries(opts.platforms).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        {filtered && (
          <button type="button" className="text-sm text-navy-700 underline"
            onClick={() => { setPreset("all"); setRange({ start: "", end: "" }); setKind(""); setPlatform(""); }}>Clear</button>
        )}
      </div>

      {filtered && (
        <p className="mb-3 text-sm text-slate-600">
          In this view: spend <b>{inr(p.spend)}</b> · fee <b>{inr(p.fee)}</b> · received <b>{inr(p.paid)}</b>
          {(range.start || range.end) && <> · opening {balanceText(p.opening)} → closing <b>{balanceText(p.closing)}</b></>}
          {p.by_platform.length > 1 && <> · {p.by_platform.map((x) => `${x.label}: ${inr(x.amount)}`).join(", ")}</>}
        </p>
      )}

      {data.entries.length === 0 ? (
        <Card className="p-6 text-center text-sm text-slate-500">No entries {filtered ? "match these filters" : "yet — add the first ad spend or payment above"}.</Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-4 py-2">Date</th>
                <th className="px-4 py-2">Details</th>
                <th className="px-4 py-2 text-right">Spend / fee</th>
                <th className="px-4 py-2 text-right">Received</th>
                <th className="px-4 py-2 text-right">Balance after</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.entries.map((e) => (
                <tr key={e.id}>
                  <td className="whitespace-nowrap px-4 py-2 align-top text-slate-700">
                    {day(e.entry_date)}{e.period_to && <span className="block text-xs text-slate-500">to {day(e.period_to)}</span>}
                  </td>
                  <td className="px-4 py-2 align-top">
                    <p className="font-medium text-slate-900">
                      {e.kind === "spend" ? `Ad spend — ${e.platform_label}` : e.kind === "payment" ? "Payment received" : (e.description || "Our fee")}
                    </p>
                    <p className="text-xs text-slate-500">
                      {[e.campaign, e.kind === "payment" ? e.mode_label : null, e.reference, e.note].filter(Boolean).join(" · ")}
                    </p>
                    <p className="text-xs text-slate-400">
                      {e.added_by && <>by {e.added_by}</>}{e.edited && " · edited"}
                      {e.file_url && (
                        <a href={e.file_url} target="_blank" rel="noreferrer" className="ml-2 inline-flex items-center gap-0.5 text-navy-700 hover:underline">
                          <Paperclip className="h-3 w-3" aria-hidden /> proof
                        </a>
                      )}
                    </p>
                  </td>
                  <td className="px-4 py-2 text-right align-top tabular-nums text-slate-900">{e.kind !== "payment" ? inr(e.amount) : ""}</td>
                  <td className="px-4 py-2 text-right align-top tabular-nums text-emerald-700">{e.kind === "payment" ? inr(e.amount) : ""}</td>
                  <td className="px-4 py-2 text-right align-top">
                    {e.running_balance !== null && <Badge tone={balanceTone(e.running_balance)}>{balanceText(e.running_balance)}</Badge>}
                  </td>
                  <td className="whitespace-nowrap px-4 py-2 text-right align-top">
                    <button type="button" onClick={() => setEditing(e)} className="rounded p-1 text-slate-500 hover:bg-slate-100" aria-label="Edit entry">
                      <Pencil className="h-4 w-4" />
                    </button>
                    <button type="button" onClick={() => { setDeleting(e); setReason(""); }} className="rounded p-1 text-red-500 hover:bg-red-50" aria-label="Delete entry">
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {opts && (adding || editing) && (
        <EntryModal opts={opts} client={c} entry={editing ?? undefined} kind={adding ?? undefined}
          onClose={() => { setAdding(null); setEditing(null); }} onSaved={saved} />
      )}
      {opts && editClient && (
        <ClientFormModal opts={opts} client={c} onClose={() => setEditClient(false)}
          onSaved={() => { setEditClient(false); setReload((n) => n + 1); }} />
      )}
      <Modal open={!!deleting} title="Delete entry" onClose={() => setDeleting(null)}
        footer={<><Button variant="secondary" onClick={() => setDeleting(null)}>Cancel</Button>
          <Button variant="danger" loading={busy} disabled={reason.trim().length < 3} onClick={() => void doDelete()}>Delete</Button></>}>
        {deleting && (
          <div className="space-y-3">
            <p className="text-sm text-slate-700">
              {deleting.kind_label} of <b>{inr(deleting.amount)}</b> on {day(deleting.entry_date)}. It will stop counting in the balance,
              and stays in the History with your reason.
            </p>
            <TextAreaField label="Why are you deleting it?" name="reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)}
              placeholder="e.g. Entered twice" />
          </div>
        )}
      </Modal>
      <Modal open={showHistory} title={`History — ${c.name}`} size="lg" onClose={() => setShowHistory(false)}>
        {data.history.length === 0 ? <p className="text-sm text-slate-500">No changes yet.</p> : (
          <ul className="divide-y divide-slate-100 text-sm">
            {data.history.map((h) => (
              <li key={h.id} className="py-2">
                <p><b>{h.user_name ?? "Someone"}</b> {ACTIONS[h.action] ?? h.action} <span className="text-xs text-slate-500">· {formatDateTime(h.created_at)}</span></p>
                {h.action === "edited" ? (
                  <p className="text-xs text-slate-600">From: {describe(h.before)}<br />To: {describe(h.after)}</p>
                ) : (
                  <p className="text-xs text-slate-600">{describe(h.after ?? h.before)}</p>
                )}
                {h.reason && <p className="text-xs text-red-700">Reason: {h.reason}</p>}
              </li>
            ))}
          </ul>
        )}
      </Modal>
    </>
  );
}
