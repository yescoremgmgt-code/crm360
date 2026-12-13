"use client";

import { Ban, History, Pencil, Printer } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert, Badge, Button, cx, Modal, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { billsService, rupees, type Bill } from "@/services/bills";

const n2 = (v: number | string) => Number(v).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** The bill, laid out as a GST tax invoice. Print → "Save as PDF" makes the PDF. */
export function BillView({ id, base }: { id: number; base: string }) {
  const [bill, setBill] = useState<Bill | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [cErr, setCErr] = useState<string | null>(null);
  // v2.16: asking the Boss for permission to edit (after dispatch), and the Boss's answer
  const [askOpen, setAskOpen] = useState(false);
  const [askReason, setAskReason] = useState("");
  const [askErr, setAskErr] = useState<string | null>(null);
  const [showHistory, setShowHistory] = useState(false);

  const load = () => billsService.get(id).then(setBill).catch((e) => setError(errorMessage(e)));
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  async function ask() {
    setBusy(true);
    setAskErr(null);
    try {
      await billsService.requestEdit(id, askReason.trim());
      setAskOpen(false);
      setAskReason("");
      await load();
    } catch (e) {
      setAskErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function decide(requestId: number, approve: boolean) {
    setBusy(true);
    try {
      await billsService.decideRequest(requestId, approve);
      await load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function cancel() {
    setBusy(true);
    setCErr(null);
    try {
      setBill(await billsService.cancel(id, reason.trim()));
      setCancelOpen(false);
    } catch (e) {
      setCErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (error) return <Alert>{error}</Alert>;
  if (!bill) return <Spinner />;
  const s = bill.seller;
  const intra = bill.supply_type === "intra";
  const cancelled = bill.status === "cancelled";
  const ei = bill.edit_info;
  const pending = ei?.requests.filter((r) => r.can_decide) ?? [];

  // HSN-wise tax summary
  const hsn = new Map<string, { taxable: number; rate: number; cgst: number; sgst: number; igst: number }>();
  for (const it of bill.items) {
    const k = `${it.hsn ?? "—"}|${it.gst_rate}`;
    const r = hsn.get(k) ?? { taxable: 0, rate: Number(it.gst_rate), cgst: 0, sgst: 0, igst: 0 };
    r.taxable += Number(it.taxable);
    r.cgst += Number(it.cgst);
    r.sgst += Number(it.sgst);
    r.igst += Number(it.igst);
    hsn.set(k, r);
  }

  // v2.22: the saved PDF is named after the customer / party only; the bill shows the advance from its order
  const advance = ei?.order_advance != null ? Number(ei.order_advance) : null;
  const partyName = bill.customer_company || bill.customer_name;
  function printBill() {
    const before = document.title;
    const party = (partyName || "").replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim();
    document.title = party || before;
    const restore = () => { document.title = before; window.removeEventListener("afterprint", restore); };
    window.addEventListener("afterprint", restore);
    window.print();
  }

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2 print:hidden">
        <Link href={`${base}/bills`} className="text-sm text-navy-700 hover:underline">← All bills</Link>
        {bill.order_id && <Link href={`${base}/orders/${bill.order_id}`} className="text-sm text-navy-700 hover:underline">Order {bill.order_code}</Link>}
        <div className="ml-auto flex flex-wrap gap-2">
          {ei?.edit.can_edit && (
            <Link href={`${base}/bills/${bill.id}/edit`}>
              <Button variant="secondary"><Pencil className="mr-1 h-4 w-4" aria-hidden /> Edit bill</Button>
            </Link>
          )}
          {ei?.edit.needs_permission && !ei.edit.pending_request && (
            <Button variant="secondary" onClick={() => setAskOpen(true)}><Pencil className="mr-1 h-4 w-4" aria-hidden /> Ask Boss to edit</Button>
          )}
          {ei?.edit.pending_request && <Badge tone="amber">Edit permission asked — waiting for the Boss</Badge>}
          {bill.can_cancel && (
            <Button variant="secondary" onClick={() => setCancelOpen(true)}><Ban className="mr-1 h-4 w-4" aria-hidden /> Cancel bill</Button>
          )}
          <Button onClick={printBill}><Printer className="mr-1 h-4 w-4" aria-hidden /> Print / Save PDF</Button>
        </div>
      </div>
      {pending.map((r) => (
        <div key={r.id} className="mb-4 print:hidden">
          <Alert tone="amber">
            <b>{r.by}</b> asks to edit this bill (order already dispatched): {r.reason}
            <span className="mt-2 flex gap-2">
              <Button onClick={() => void decide(r.id, true)} loading={busy}>Allow one edit</Button>
              <Button variant="secondary" onClick={() => void decide(r.id, false)} disabled={busy}>Refuse</Button>
            </span>
          </Alert>
        </div>
      ))}
      {ei && ei.order_amount != null && Number(ei.order_amount) !== Number(bill.grand_total) && !cancelled && (
        <p className="mb-3 text-sm text-slate-600 print:hidden">
          Bill {rupees(bill.grand_total)} · Order {rupees(ei.order_amount)} — the bill is its own record and can differ from the order.
        </p>
      )}
      {cancelled && (
        <div className="mb-4 print:hidden">
          <Alert>Cancelled {formatDateTime(bill.cancelled_at)} by {bill.cancelled_by} — {bill.cancel_reason}</Alert>
        </div>
      )}

      <article className="bill-print relative mx-auto max-w-[210mm] bg-white p-6 text-[13px] text-slate-900 shadow-xs ring-1 ring-slate-200 print:p-0 print:shadow-none print:ring-0">
        {cancelled && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <span className="rotate-[-25deg] rounded border-4 border-red-500/60 px-6 py-2 text-5xl font-bold text-red-500/60">CANCELLED</span>
          </div>
        )}
        <header className="flex items-start justify-between gap-4 border-b-2 border-slate-800 pb-3">
          <div>
            <div className="text-lg font-bold">{s.trade_name || s.legal_name}</div>
            {s.trade_name && <div className="text-xs">{s.legal_name}</div>}
            <div className="whitespace-pre-line text-xs">{s.address}</div>
            <div className="text-xs">
              {s.state} (State code {s.state_code}){s.phone && <> · {s.phone}</>}{s.email && <> · {s.email}</>}
            </div>
            {s.gstin && <div className="text-xs font-semibold">GSTIN: {s.gstin}</div>}
            {s.pan && <div className="text-xs">PAN: {s.pan}</div>}
          </div>
          <div className="text-right">
            <div className="text-base font-bold tracking-wide">TAX INVOICE</div>
            <div className="mt-1 text-xs">Invoice no: <b>{bill.invoice_no}</b></div>
            <div className="text-xs">Date: <b>{formatDate(bill.invoice_date)}</b></div>
            {bill.order_code && <div className="text-xs">Order: {bill.order_code}</div>}
            <div className="text-xs">Place of supply: {bill.customer_state} ({bill.customer_state_code})</div>
          </div>
        </header>

        <section className="grid grid-cols-2 gap-4 border-b border-slate-300 py-3 text-xs">
          <div>
            <div className="font-semibold uppercase text-slate-500">Bill to</div>
            <div className="text-sm font-semibold">{bill.customer_company || bill.customer_name}</div>
            {bill.customer_company && <div>{bill.customer_name}</div>}
            {bill.customer_address && <div className="whitespace-pre-line">{bill.customer_address}</div>}
            <div>{bill.customer_state} ({bill.customer_state_code})</div>
            {bill.customer_phone && <div>Phone: {bill.customer_phone}</div>}
            <div>GSTIN: {bill.customer_gstin || "Unregistered"}</div>
          </div>
          {bill.ship_to && (
            <div>
              <div className="font-semibold uppercase text-slate-500">Ship to</div>
              <div className="whitespace-pre-line">{bill.ship_to}</div>
            </div>
          )}
        </section>

        <table className="mt-3 w-full border-collapse text-xs">
          <thead>
            <tr className="border-y border-slate-800 text-left">
              <th className="py-1.5 pr-2">#</th>
              <th className="py-1.5 pr-2">Description</th>
              <th className="py-1.5 pr-2">HSN/SAC</th>
              <th className="py-1.5 pr-2 text-right">Qty</th>
              <th className="py-1.5 pr-2 text-right">Rate</th>
              <th className="py-1.5 pr-2 text-right">Disc.</th>
              <th className="py-1.5 pr-2 text-right">Taxable</th>
              <th className="py-1.5 pr-2 text-right">GST</th>
              <th className="py-1.5 text-right">Amount</th>
            </tr>
          </thead>
          <tbody>
            {bill.items.map((it, i) => (
              <tr key={i} className="border-b border-slate-200 align-top">
                <td className="py-1.5 pr-2">{i + 1}</td>
                <td className="whitespace-pre-line py-1.5 pr-2">{it.description}</td>
                <td className="py-1.5 pr-2">{it.hsn ?? "—"}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{Number(it.quantity).toLocaleString("en-IN")} {it.unit}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{n2(it.rate)}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{Number(it.discount) ? n2(it.discount) : "—"}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{n2(it.taxable)}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{Number(it.gst_rate)}%</td>
                <td className="py-1.5 text-right tabular-nums">{n2(it.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <section className="mt-3 grid grid-cols-[1fr_auto] gap-6">
          <table className="self-start text-[11px]">
            <thead>
              <tr className="border-b border-slate-300 text-left text-slate-500">
                <th className="pr-3">HSN/SAC</th>
                <th className="pr-3 text-right">Taxable</th>
                {intra ? (<><th className="pr-3 text-right">CGST</th><th className="pr-3 text-right">SGST</th></>) : <th className="pr-3 text-right">IGST</th>}
              </tr>
            </thead>
            <tbody>
              {[...hsn.entries()].map(([k, r]) => (
                <tr key={k}>
                  <td className="pr-3">{k.split("|")[0]}</td>
                  <td className="pr-3 text-right tabular-nums">{n2(r.taxable)}</td>
                  {intra ? (
                    <>
                      <td className="pr-3 text-right tabular-nums">{n2(r.cgst)} @{r.rate / 2}%</td>
                      <td className="pr-3 text-right tabular-nums">{n2(r.sgst)} @{r.rate / 2}%</td>
                    </>
                  ) : (
                    <td className="pr-3 text-right tabular-nums">{n2(r.igst)} @{r.rate}%</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <dl className="min-w-[220px] space-y-1 text-xs">
            <T k="Taxable value" v={n2(bill.taxable_total)} />
            {intra ? (<><T k="CGST" v={n2(bill.cgst_total)} /><T k="SGST" v={n2(bill.sgst_total)} /></>) : <T k="IGST" v={n2(bill.igst_total)} />}
            {Number(bill.round_off) !== 0 && <T k="Round off" v={n2(bill.round_off)} />}
            <div className="flex justify-between border-t-2 border-slate-800 pt-1 text-sm font-bold">
              <span>Grand total</span><span className="tabular-nums">{rupees(bill.grand_total)}</span>
            </div>
            {advance !== null && !cancelled && (
              <>
                {/* v2.43.1: "Advance received" / "Balance received" removed from the bill (Boss, 3 Dec 2026) */}
                <div className="flex justify-between border-t border-slate-400 pt-1 text-xs font-bold">
                  <span>Balance due · PAID</span><span className="tabular-nums">{n2("0")}</span>
                </div>
              </>
            )}
          </dl>
        </section>
        <p className="mt-2 text-xs"><b>Amount in words:</b> {bill.amount_in_words}</p>
        {bill.notes && <p className="mt-1 whitespace-pre-line text-xs"><b>Notes:</b> {bill.notes}</p>}

        <footer className="mt-4 grid grid-cols-2 gap-4 border-t border-slate-300 pt-3 text-xs">
          <div>
            {(s.bank_name || s.account_no) && (
              <>
                <div className="font-semibold">Bank details</div>
                {s.account_name && <div>A/c name: {s.account_name}</div>}
                {s.bank_name && <div>Bank: {s.bank_name}{s.branch ? `, ${s.branch}` : ""}</div>}
                {s.account_no && <div>A/c no: {s.account_no}</div>}
                {s.ifsc && <div>IFSC: {s.ifsc}</div>}
              </>
            )}
            {s.upi_id && <div>UPI: {s.upi_id}</div>}
            {s.terms && <div className="mt-2 whitespace-pre-line text-[11px] text-slate-600">{s.terms}</div>}
          </div>
          <div className="flex flex-col items-end justify-between">
            <div className="font-semibold">For {s.trade_name || s.legal_name}</div>
            {bill.signature ? (
              // v2.23: the Boss's signature, uploaded once in Settings → Billing
              // eslint-disable-next-line @next/next/no-img-element
              <img src={`/api/bills/signature?v=${bill.signature}`} alt="Signature" className="mt-2 h-14 max-w-[180px] object-contain" />
            ) : null}
            <div className={cx("border-t border-slate-400 pt-1", bill.signature ? "mt-1" : "mt-10")}>Authorised signatory</div>
          </div>
        </footer>
        <p className="mt-3 text-center text-[10px] text-slate-400">This is a computer-generated invoice.</p>
      </article>

      <p className="mt-3 text-center text-xs text-slate-500 print:hidden">
        Made by {bill.created_by} on {formatDateTime(bill.created_at)} · <Badge tone={cancelled ? "red" : "green"}>{cancelled ? "Cancelled" : "Issued"}</Badge>
        {ei && ei.version > 1 && (
          <> · Version {ei.version}, last edited {ei.edited_at ? formatDateTime(ei.edited_at) : ""}{ei.edited_by ? ` by ${ei.edited_by}` : ""}{" "}
            <button type="button" className="text-navy-700 underline" onClick={() => setShowHistory((x) => !x)}>
              <History className="mr-0.5 inline h-3 w-3" aria-hidden />{showHistory ? "Hide" : "Show"} history
            </button>
          </>
        )}
      </p>
      {showHistory && ei && (
        <div className="mx-auto mt-3 max-w-[210mm] space-y-2 print:hidden">
          {ei.history.map((h) => (
            <div key={h.version} className="rounded-lg bg-slate-50 p-3 text-sm ring-1 ring-slate-200">
              <p className="font-medium text-slate-900">
                Version {h.version} — {rupees(h.grand_total ?? 0)}{h.invoice_date ? ` · dated ${h.invoice_date}` : ""}
              </p>
              <p className="text-slate-600">Changed {formatDateTime(h.replaced_at)}{h.by ? ` by ${h.by}` : ""}: {h.reason}</p>
              <ul className="mt-1 list-disc pl-5 text-xs text-slate-600">
                {h.items.map((it, i) => (
                  <li key={i}>{it.description} — {Number(it.quantity)} {it.unit} × {rupees(it.rate)}, GST {Number(it.gst_rate)}% = {rupees(it.total)}</li>
                ))}
              </ul>
            </div>
          ))}
          {ei.requests.filter((r) => r.status !== "pending").map((r) => (
            <p key={r.id} className="text-xs text-slate-500">
              Permission asked by {r.by} ({r.reason}) — {r.status === "refused" ? "refused" : r.status === "used" ? "allowed and used" : "allowed"}
              {r.decision_note ? `: ${r.decision_note}` : ""}
            </p>
          ))}
        </div>
      )}
      {ei && !ei.edit.can_edit && !ei.edit.needs_permission && ei.edit.why && !cancelled && (
        <p className="mt-2 text-center text-xs text-slate-400 print:hidden">{ei.edit.why}</p>
      )}

      <Modal open={askOpen} onClose={() => setAskOpen(false)} title={`Ask the Boss to edit ${bill.invoice_no}`}
        footer={<>
          <Button variant="ghost" onClick={() => setAskOpen(false)}>Cancel</Button>
          <Button onClick={() => void ask()} loading={busy} disabled={askReason.trim().length < 5}>Send request</Button>
        </>}>
        <p className="mb-3 text-sm text-slate-600">The order has been dispatched, so editing its bill needs the Boss&apos;s permission. Each approval allows one edit.</p>
        <TextAreaField label="What needs changing and why? *" name="ask-reason" value={askReason} onChange={(e) => setAskReason(e.target.value)} rows={3} maxLength={1000} />
        {askErr && <div className="mt-2"><Alert>{askErr}</Alert></div>}
      </Modal>

      <Modal open={cancelOpen} onClose={() => setCancelOpen(false)} title={`Cancel bill ${bill.invoice_no}`}
        footer={<>
          <Button variant="ghost" onClick={() => setCancelOpen(false)}>Keep bill</Button>
          <Button variant="danger" onClick={cancel} loading={busy} disabled={reason.trim().length < 5}>Cancel bill</Button>
        </>}>
        <p className="mb-3 text-sm text-slate-600">The bill stays on record marked CANCELLED and its number isn&apos;t reused. A new bill can then be made for the order.</p>
        <TextAreaField label="Reason *" name="cancel-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={1000} />
        {cErr && <div className="mt-2"><Alert>{cErr}</Alert></div>}
      </Modal>
    </>
  );
}

function T({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt>{k}</dt>
      <dd className="tabular-nums">{v}</dd>
    </div>
  );
}
