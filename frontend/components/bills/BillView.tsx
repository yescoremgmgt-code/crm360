"use client";

import { Ban, History, Pencil, Printer } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert, Badge, Button, Modal, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { billsService, rupees, type Bill } from "@/services/bills";
import { ordersService } from "@/services/orders";
import { BillDocument } from "@/components/bills/BillDocument";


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
  const cancelled = bill.status === "cancelled";
  const ei = bill.edit_info;
  const pending = ei?.requests.filter((r) => r.can_decide) ?? [];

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
          <Alert>
            Cancelled {formatDateTime(bill.cancelled_at)} by {bill.cancelled_by} — {bill.cancel_reason}
            {bill.replaced_by && <> · Replaced by <Link href={`${base}/bills/${bill.replaced_by.id}`} className="font-semibold underline">{bill.replaced_by.invoice_no}</Link></>}
          </Alert>
        </div>
      )}
      <p className="mb-2 print:hidden"><span className={`inline-flex rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${bill.bill_type === "digital" ? "bg-violet-50 text-violet-700 ring-violet-600/20" : "bg-slate-100 text-slate-600 ring-slate-500/20"}`}>{bill.bill_type_label ?? "Printing"}</span></p>
      {bill.source === "other" && (
        <div className="mb-3 print:hidden">
          <Alert tone="amber">
            This bill was made in other software and recorded here with its own number ({bill.invoice_no}).
            {bill.original_file_id ? <> <a href={ordersService.fileUrl(bill.original_file_id) + "?inline=1"} target="_blank" rel="noreferrer" className="font-semibold underline">Open the original PDF</a> — print or send that one.</> : null}
          </Alert>
        </div>
      )}
      {bill.old_invoice_no && (
        <p className="mb-3 text-sm text-slate-500 print:hidden">Earlier no. <span className="font-medium text-slate-700">{bill.old_invoice_no}</span> (bills were renumbered on 22 Dec 2026)</p>
      )}
      {bill.replaces && (
        <div className="mb-4 print:hidden">
          <Alert tone="navy">
            Replaces bill <Link href={`${base}/bills/${bill.replaces.id}`} className="font-semibold underline">{bill.replaces.invoice_no}</Link> (moved from another business; that bill is cancelled).
          </Alert>
        </div>
      )}

      <BillDocument bill={bill} advance={advance} />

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
