"use client";

import { Check, ChevronLeft, ChevronRight, Download, ExternalLink, Paperclip, RefreshCw, Search, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { ProofButton, ProofThumb, VerifyBar } from "@/components/orders/ProofLightbox";
import { Alert, Badge, Button, Card, Modal, PageHeader, Spinner, TextAreaField, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { ordersService } from "@/services/orders";

/** v2.26: every payment still waiting for a check, oldest first (Boss and Accounts). */
interface Row {
  id: number; order_id: number; order_code: string; customer_name: string; salesperson: string | null; stage_label: string;
  checkpoint_label: string; amount: string; mode_label: string; paid_on: string; reference: string | null;
  mode?: string; no_proof?: boolean; ref_changed?: boolean; proof_read_ref?: string | null; // v2.35
  file_id: number | null; file_name: string | null; file_type?: string | null; added_by: string; days_waiting: number;
}

const inr = (v: string) => "₹" + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 });
const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });

function Waiting({ days }: { days: number }) {
  const tone = days >= 3 ? "bg-red-100 text-red-700" : days >= 1 ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-700";
  return <span className={cx("rounded-full px-2 py-0.5 text-xs font-semibold", tone)}>{days === 0 ? "Today" : `${days} day${days === 1 ? "" : "s"}`}</span>;
}

export function PaymentsToVerify({ base }: { base: "/admin" | "/employee" }) {
  const [tab, setTab] = useState<"to_verify" | "verified">("to_verify"); // v2.47
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [sp, setSp] = useState("");
  const [busy, setBusy] = useState<number | null>(null);
  const [rejecting, setRejecting] = useState<Row | null>(null);
  const [reason, setReason] = useState("");
  const [reload, setReload] = useState(0);
  const [noProof, setNoProof] = useState<boolean | null>(null); // v2.27: the temporary "without proof" switch
  // v2.89 (Boss, 25 Dec 2026): cards with the screenshot on show (default), or the compact table
  const [view, setView] = useState<"cards" | "table">("cards");
  useEffect(() => {
    try { if (localStorage.getItem("ct360.ptv.view") === "table") setView("table"); } catch { /* no storage */ }
  }, []);
  const pickView = (v: "cards" | "table") => {
    setView(v);
    try { localStorage.setItem("ct360.ptv.view", v); } catch { /* no storage */ }
  };

  useEffect(() => {
    if (base === "/admin") ordersService.noProofSetting().then((r) => setNoProof(r.enabled)).catch(() => undefined);
  }, [base]);
  async function toggleNoProof() {
    if (noProof === null) return;
    try {
      const r = await ordersService.setNoProofSetting(!noProof);
      setNoProof(r.enabled);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  useEffect(() => {
    api<Row[]>("/payments/to-verify").then(setRows).catch((e) => setError(errorMessage(e)));
  }, [reload]);

  const people = useMemo(() => [...new Set((rows ?? []).map((r) => r.salesperson).filter(Boolean) as string[])].sort(), [rows]);
  const shown = (rows ?? []).filter((r) => (!sp || r.salesperson === sp) && (!q.trim()
    || `${r.order_code} ${r.customer_name} ${r.reference ?? ""}`.toLowerCase().includes(q.trim().toLowerCase())));
  const total = shown.reduce((a, r) => a + Number(r.amount), 0);
  const late = shown.filter((r) => r.days_waiting >= 3).length;

  async function check(r: Row, verify: boolean, why?: string, rethrow = false) {
    setBusy(r.id);
    setError(null);
    try {
      await ordersService.checkPayment(r.id, verify, why);
      setRows((all) => (all ?? []).filter((x) => x.id !== r.id));
      setRejecting(null);
      setReason("");
    } catch (e) {
      if (rethrow) throw new Error(errorMessage(e));
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }
  const lightboxBar = (r: Row) => (close: () => void) => (
    <VerifyBar
      summary={<><b className="text-lg">{inr(r.amount)}</b> · {r.order_code} · {r.customer_name} · {r.mode_label} · paid {day(r.paid_on)}
        {r.reference ? <> · ref <b className="font-mono">{r.reference}</b></> : " · no reference"}</>}
      onVerify={async () => { await check(r, true, undefined, true); close(); }}
      onReject={async (why) => { await check(r, false, why, true); close(); }}
    />
  );

  return (
    <>
      <PageHeader title="Payments to verify"
        subtitle="Every payment recorded on a sales order that hasn't been checked yet, oldest first."
        actions={<Button variant="secondary" onClick={() => setReload((n) => n + 1)}><RefreshCw className="h-4 w-4" aria-hidden /> Refresh</Button>} />
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {noProof !== null && (
        <div className={cx("mb-4 flex flex-wrap items-center gap-3 rounded-xl px-4 py-3 text-sm ring-1",
          noProof ? "bg-amber-50 text-amber-900 ring-amber-200" : "bg-slate-50 text-slate-700 ring-slate-200")}>
          <span className="flex-1">
            <b>Payments without proof:</b> {noProof ? "allowed" : "switched off"}.{" "}
            {noProof ? "The Boss, Satish Sir and Lallan Sir can pass a stuck order's payment without a proof (it is marked “No proof”)." : "Every payment needs a proof."}
          </span>
          <Button variant={noProof ? "danger" : "secondary"} onClick={() => void toggleNoProof()}>{noProof ? "Switch off" : "Switch on"}</Button>
        </div>
      )}
      <div className="mb-4 inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
        {([["to_verify", "To verify"], ["verified", "Verified"]] as const).map(([v, l]) => (
          <button key={v} onClick={() => setTab(v)}
            className={cx("rounded-md px-4 py-1.5", tab === v ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>
            {l}{v === "to_verify" && rows ? <span className={cx("ml-1.5 rounded-full px-1.5 text-[10px] font-semibold", tab === v ? "bg-white/20" : "bg-amber-100 text-amber-800")}>{rows.length}</span> : null}
          </button>
        ))}
      </div>
      {tab === "verified" ? <VerifiedPayments base={base} /> : !rows ? <Spinner /> : (
        <>
          <div className="mb-4 grid grid-cols-3 gap-3">
            <Card className="p-4"><p className="text-xs text-slate-500">Waiting for check</p><p className="mt-1 text-2xl font-bold tabular-nums text-slate-900">{shown.length}</p></Card>
            <Card className="p-4"><p className="text-xs text-slate-500">Total amount</p><p className="mt-1 text-2xl font-bold tabular-nums text-slate-900">{inr(String(total))}</p></Card>
            <Card className={cx("p-4", late > 0 && "ring-2 ring-red-200")}><p className="text-xs text-slate-500">Waiting 3+ days</p><p className={cx("mt-1 text-2xl font-bold tabular-nums", late ? "text-red-700" : "text-slate-900")}>{late}</p></Card>
          </div>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Order no., customer, reference" aria-label="Search"
                className="w-64 rounded-lg border border-slate-300 py-2 pl-8 pr-3 text-sm" />
            </div>
            <select value={sp} onChange={(e) => setSp(e.target.value)} aria-label="Salesperson" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
              <option value="">All salespeople</option>
              {people.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
            <div className="ml-auto inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs" role="group" aria-label="View">
              {([["cards", "Screenshots"], ["table", "Compact table"]] as const).map(([v, l]) => (
                <button key={v} type="button" onClick={() => pickView(v)}
                  className={cx("rounded-md px-3 py-1.5 font-medium", view === v ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>{l}</button>
              ))}
            </div>
          </div>
          {shown.length === 0 ? (
            <Card className="p-8 text-center text-sm text-slate-500">{rows.length === 0 ? "All payments are checked. Nothing waiting." : "No payments match."}</Card>
          ) : view === "cards" ? (
            <div className="space-y-3">
              {shown.map((r) => (
                <Card key={r.id} className="flex flex-col gap-4 p-4 sm:flex-row">
                  {r.file_id ? (
                    <ProofThumb fileId={r.file_id} name={r.file_name} type={r.file_type} height={300} footer={lightboxBar(r)} className="self-start" />
                  ) : (
                    <div className="flex h-[120px] w-[200px] shrink-0 items-center justify-center rounded-lg bg-red-50 text-sm font-semibold text-red-700 ring-1 ring-red-200">No proof uploaded</div>
                  )}
                  <div className="flex min-w-0 flex-1 flex-col">
                    <div className="flex flex-wrap items-start gap-x-6 gap-y-2">
                      <div>
                        <p className="text-xs text-slate-500">Amount</p>
                        <p className="text-3xl font-bold tabular-nums text-slate-900">{inr(r.amount)}</p>
                      </div>
                      <div>
                        <p className="text-xs text-slate-500">UTR / reference</p>
                        <p className={cx("font-mono text-xl font-semibold", r.reference ? "text-slate-900" : "text-red-700")}>{r.reference || "— none —"}</p>
                      </div>
                      <div className="ml-auto"><Waiting days={r.days_waiting} /></div>
                    </div>
                    <div className="mt-2 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
                      <div><span className="text-slate-500">Order </span>
                        <Link href={`${base}/orders/${r.order_id}`} className="font-mono font-semibold text-navy-700 hover:underline">{r.order_code}</Link>
                        <span className="text-slate-400"> · {r.stage_label}</span></div>
                      <div><span className="text-slate-500">Customer </span><b className="text-slate-900">{r.customer_name}</b></div>
                      <div><span className="text-slate-500">Payment </span>{r.checkpoint_label} · {r.mode_label}</div>
                      <div><span className="text-slate-500">Paid on </span>{day(r.paid_on)}</div>
                      <div><span className="text-slate-500">Salesperson </span>{r.salesperson ?? "—"}</div>
                      <div><span className="text-slate-500">Added by </span>{r.added_by}</div>
                    </div>
                    <div className="mt-1 space-y-0.5">
                      {r.no_proof && r.file_id && <div className="text-xs font-semibold text-red-700">⚠ No UTR / ref. in proof</div>}
                      {r.ref_changed && <div className="text-xs font-semibold text-amber-700">Ref. changed by hand (the proof shows {r.proof_read_ref})</div>}
                      {r.mode === "cheque" && <div className="text-xs font-semibold text-amber-700">Cheque — verify by hand</div>}
                    </div>
                    <div className="mt-auto flex flex-wrap justify-end gap-2 pt-3">
                      <Link href={`${base}/orders/${r.order_id}`} className="inline-flex items-center gap-1 rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
                        <ExternalLink className="h-4 w-4" aria-hidden /> Open order
                      </Link>
                      <button type="button" disabled={busy === r.id} onClick={() => { setRejecting(r); setReason(""); }}
                        className="inline-flex items-center gap-1 rounded-lg border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-50">
                        <X className="h-4 w-4" aria-hidden /> Reject
                      </button>
                      <button type="button" disabled={busy === r.id} onClick={() => void check(r, true)}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50">
                        <Check className="h-4 w-4" aria-hidden /> {busy === r.id ? "Saving…" : "Verify"}
                      </button>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          ) : (
            <Card className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                  <tr>
                    <th className="px-4 py-2">Order</th>
                    <th className="px-4 py-2">Customer</th>
                    <th className="px-4 py-2">Salesperson</th>
                    <th className="px-4 py-2 text-right">Amount</th>
                    <th className="px-4 py-2">Date paid</th>
                    <th className="px-4 py-2">Waiting</th>
                    <th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {shown.map((r) => (
                    <tr key={r.id} className="align-top hover:bg-slate-50">
                      <td className="px-4 py-2.5">
                        <Link href={`${base}/orders/${r.order_id}`} className="font-mono text-xs font-semibold text-navy-700 hover:underline">{r.order_code}</Link>
                        <div className="text-[11px] text-slate-400">{r.stage_label}</div>
                      </td>
                      <td className="px-4 py-2.5 font-medium text-slate-900">{r.customer_name}</td>
                      <td className="px-4 py-2.5 text-slate-600">{r.salesperson ?? "—"}</td>
                      <td className="px-4 py-2.5 text-right">
                        <span className="font-semibold tabular-nums text-slate-900">{inr(r.amount)}</span>
                        <div className="text-[11px] text-slate-500">{r.checkpoint_label} · {r.mode_label}{r.reference ? ` · ${r.reference}` : ""}</div>
                        {r.no_proof && r.file_id && <div className="text-[11px] font-semibold text-red-700">⚠ No UTR / ref. in proof</div>}
                        {r.ref_changed && <div className="text-[11px] font-semibold text-amber-700" title={`The proof shows ${r.proof_read_ref}`}>Ref. changed by hand (proof: {r.proof_read_ref})</div>}
                        {r.mode === "cheque" && <div className="text-[11px] font-semibold text-amber-700">Cheque — verify by hand</div>}
                      </td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-slate-700">
                        {day(r.paid_on)}
                        <div className="text-[11px] text-slate-400">added by {r.added_by}</div>
                      </td>
                      <td className="px-4 py-2.5"><Waiting days={r.days_waiting} /></td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-right">
                        <div className="flex justify-end gap-1.5">
                          {r.file_id && (
                            <ProofButton fileId={r.file_id} name={r.file_name} type={r.file_type} footer={lightboxBar(r)}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50">
                              <Paperclip className="h-3.5 w-3.5" aria-hidden /> Proof
                            </ProofButton>
                          )}
                          <button type="button" disabled={busy === r.id} onClick={() => void check(r, true)}
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2 py-1 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50">
                            <Check className="h-3.5 w-3.5" aria-hidden /> Verify
                          </button>
                          <button type="button" disabled={busy === r.id} onClick={() => { setRejecting(r); setReason(""); }}
                            className="inline-flex items-center gap-1 rounded-lg border border-red-300 px-2 py-1 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-50">
                            <X className="h-3.5 w-3.5" aria-hidden /> Reject
                          </button>
                          <Link href={`${base}/orders/${r.order_id}`} aria-label="Open order" className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-navy-700">
                            <ExternalLink className="h-4 w-4" />
                          </Link>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
          <p className="mt-3 text-xs text-slate-500">
            Waiting is counted from the day the payment was added to the CRM: <Badge tone="green">today</Badge> <Badge tone="amber">1–2 days</Badge> <Badge tone="red">3+ days</Badge>.
            Payments matched by a bank statement upload are verified automatically and leave this list.
          </p>
        </>
      )}
      <Modal open={!!rejecting} title="Reject payment proof" onClose={() => setRejecting(null)}
        footer={<><Button variant="secondary" onClick={() => setRejecting(null)}>Cancel</Button>
          <Button variant="danger" loading={busy === rejecting?.id} disabled={reason.trim().length < 3}
            onClick={() => rejecting && void check(rejecting, false, reason.trim())}>Reject</Button></>}>
        {rejecting && (
          <div className="space-y-3">
            <p className="text-sm text-slate-700">{inr(rejecting.amount)} from <b>{rejecting.customer_name}</b> ({rejecting.order_code}). The salesperson will be told the reason.</p>
            <TextAreaField label="Why is it rejected?" name="reject-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)}
              placeholder="e.g. Not in bank statement / wrong amount" />
          </div>
        )}
      </Modal>
    </>
  );
}


// ----------------------------------------------------------------------------- v2.47: verified payments by day

interface CheckedRow extends Row {
  status: "verified" | "rejected"; verified_by: string | null; checked_at: string | null; reject_reason: string | null;
}
interface Checked {
  rows: CheckedRow[];
  totals: { verified_count: number; verified_amount: string; rejected_count: number; rejected_amount: string; by_mode: { mode: string; amount: string }[] };
}

const isoDay = (d: Date) => d.toLocaleDateString("en-CA");
const shift = (d: string, n: number) => { const x = new Date(`${d}T00:00:00`); x.setDate(x.getDate() + n); return isoDay(x); };

function VerifiedPayments({ base }: { base: "/admin" | "/employee" }) {
  const today = isoDay(new Date());
  const [start, setStart] = useState(today);
  const [end, setEnd] = useState(today);
  const [range, setRange] = useState(false);
  const [data, setData] = useState<Checked | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [show, setShow] = useState<"all" | "verified" | "rejected">("all");

  useEffect(() => {
    setData(null); setError(null);
    const e = range ? end : start;
    api<Checked>(`/payments/checked?start=${start}&end=${e}`).then(setData).catch((x) => setError(errorMessage(x)));
  }, [start, end, range]);

  const shown = (data?.rows ?? []).filter((r) => (show === "all" || r.status === show) && (!q.trim()
    || `${r.order_code} ${r.customer_name} ${r.reference ?? ""} ${r.salesperson ?? ""}`.toLowerCase().includes(q.trim().toLowerCase())));
  const e = range ? end : start;
  const label = start === e ? (start === today ? "today" : day(start)) : `${day(start)} – ${day(e)}`;
  const time = (iso: string | null) => (iso ? new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "numeric", minute: "2-digit" }) : "—");

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {!range ? (
          <div className="inline-flex items-center rounded-lg border border-slate-300 bg-white">
            <button onClick={() => setStart(shift(start, -1))} className="p-2 text-slate-500 hover:bg-slate-50" aria-label="Previous day"><ChevronLeft className="h-4 w-4" /></button>
            <input type="date" value={start} max={today} onChange={(x) => x.target.value && setStart(x.target.value)} className="border-0 px-1 py-1.5 text-sm" />
            <button onClick={() => setStart(shift(start, 1))} disabled={start >= today} className="p-2 text-slate-500 hover:bg-slate-50 disabled:opacity-30" aria-label="Next day"><ChevronRight className="h-4 w-4" /></button>
          </div>
        ) : (
          <>
            <input type="date" value={start} max={today} onChange={(x) => x.target.value && setStart(x.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
            <span className="text-sm text-slate-500">to</span>
            <input type="date" value={end} max={today} onChange={(x) => x.target.value && setEnd(x.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
          </>
        )}
        <button onClick={() => { setRange(!range); if (!range) setEnd(today); }} className="text-sm font-medium text-navy-700 hover:underline">
          {range ? "One day" : "Date range"}
        </button>
        {start !== today && !range && <button onClick={() => setStart(today)} className="text-sm text-slate-600 hover:underline">Today</button>}
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
          <input value={q} onChange={(x) => setQ(x.target.value)} placeholder="Order, party, reference" aria-label="Search"
            className="w-56 rounded-lg border border-slate-300 py-2 pl-8 pr-3 text-sm" />
        </div>
        <select value={show} onChange={(x) => setShow(x.target.value as typeof show)} className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
          <option value="all">Verified + rejected</option><option value="verified">Verified only</option><option value="rejected">Rejected only</option>
        </select>
        <a href={`/api/payments/checked.xlsx?start=${start}&end=${e}`} className="ml-auto inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm hover:bg-slate-50">
          <Download className="h-4 w-4" />Excel
        </a>
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!data ? <Spinner /> : (
        <>
          <div className="mb-4 grid gap-3 sm:grid-cols-3">
            <Card className="p-4">
              <p className="text-xs text-slate-500">Verified {label}</p>
              <p className="mt-1 text-2xl font-bold tabular-nums text-emerald-700">{inr(data.totals.verified_amount)}</p>
              <p className="text-xs text-slate-500">{data.totals.verified_count} payment{data.totals.verified_count === 1 ? "" : "s"}</p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-slate-500">By mode</p>
              {data.totals.by_mode.length === 0 ? <p className="mt-1 text-sm text-slate-400">—</p> : (
                <ul className="mt-1 space-y-0.5 text-sm">
                  {data.totals.by_mode.map((m) => <li key={m.mode} className="flex justify-between"><span className="text-slate-600">{m.mode}</span><span className="font-medium tabular-nums">{inr(m.amount)}</span></li>)}
                </ul>
              )}
            </Card>
            <Card className={cx("p-4", data.totals.rejected_count > 0 && "ring-2 ring-red-100")}>
              <p className="text-xs text-slate-500">Rejected {label}</p>
              <p className={cx("mt-1 text-2xl font-bold tabular-nums", data.totals.rejected_count ? "text-red-700" : "text-slate-900")}>{data.totals.rejected_count}</p>
              <p className="text-xs text-slate-500">{inr(data.totals.rejected_amount)}</p>
            </Card>
          </div>
          {shown.length === 0 ? (
            <Card className="p-8 text-center text-sm text-slate-500">{data.rows.length === 0 ? `No payments were checked ${label}.` : "No payments match."}</Card>
          ) : (
            <Card className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                  <tr>
                    <th className="px-4 py-2">Checked</th><th className="px-4 py-2">Order</th><th className="px-4 py-2">Party</th>
                    <th className="px-4 py-2">Salesperson</th><th className="px-4 py-2 text-right">Amount</th><th className="px-4 py-2">Paid on</th><th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {shown.map((r) => (
                    <tr key={r.id} className={cx("align-top hover:bg-slate-50", r.status === "rejected" && "bg-red-50/40")}>
                      <td className="whitespace-nowrap px-4 py-2.5">
                        {r.status === "verified" ? <Badge tone="green">Verified</Badge> : <Badge tone="red">Rejected</Badge>}
                        <div className="mt-0.5 text-[11px] text-slate-500">{time(r.checked_at)} · {r.verified_by ?? "—"}</div>
                      </td>
                      <td className="px-4 py-2.5">
                        <Link href={`${base}/orders/${r.order_id}`} className="font-mono text-xs font-semibold text-navy-700 hover:underline">{r.order_code}</Link>
                        <div className="text-[11px] text-slate-400">{r.stage_label}</div>
                      </td>
                      <td className="px-4 py-2.5 font-medium text-slate-900">{r.customer_name}</td>
                      <td className="px-4 py-2.5 text-slate-600">{r.salesperson ?? "—"}</td>
                      <td className="px-4 py-2.5 text-right">
                        <span className={cx("font-semibold tabular-nums", r.status === "rejected" ? "text-red-700 line-through" : "text-slate-900")}>{inr(r.amount)}</span>
                        <div className="text-[11px] text-slate-500">{r.checkpoint_label} · {r.mode_label}{r.reference ? ` · ${r.reference}` : ""}</div>
                        {r.status === "rejected" && r.reject_reason && <div className="text-[11px] font-medium text-red-700">Reason: {r.reject_reason}</div>}
                      </td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-slate-700">{day(r.paid_on)}<div className="text-[11px] text-slate-400">added by {r.added_by}</div></td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-right">
                        {r.file_id && (
                          <ProofButton fileId={r.file_id} name={r.file_name} type={r.file_type}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50">
                            <Paperclip className="h-3.5 w-3.5" aria-hidden /> Proof
                          </ProofButton>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
          <p className="mt-3 text-xs text-slate-500">Payments matched by a bank statement upload count on the day they were matched, shown as checked by &quot;Bank statement&quot;.</p>
        </>
      )}
    </>
  );
}
