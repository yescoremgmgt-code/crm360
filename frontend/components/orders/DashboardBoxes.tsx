"use client";

import { CheckCircle2, IndianRupee, Layers, ReceiptText, ScanEye, Undo2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { useAuth } from "@/components/AuthProvider";
import { DesignLightbox, ProtectedDesign } from "@/components/orders/DesignViewer";
import { ProofButton } from "@/components/orders/ProofLightbox";
import { Alert, Badge, Button, Card, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { billsService, type UnbilledOrder } from "@/services/bills";
import { boardsService, type DesignReviewCard, type PlateRow } from "@/services/boards";
import { ordersService, rupee, type PaymentNeeded, type PaymentToCheck } from "@/services/orders";

function useBase(): string {
  const { user } = useAuth();
  return user?.role === "admin" ? "/admin" : "/employee";
}

// ----------------------------------------------------------------------------- designs to review

/** Salesperson: designs waiting for their review. Lallan Sir (management / plate): designs approved for plate. */
export function DesignReviewBox() {
  const base = useBase();
  const [cards, setCards] = useState<DesignReviewCard[] | null>(null);
  const load = useCallback(() => {
    boardsService.designReviews().then(setCards).catch(() => setCards([]));
  }, []);
  useEffect(load, [load]);
  if (!cards || cards.length === 0) return null;

  const review = cards.filter((c) => c.stage === "sales_review");
  const plate = cards.filter((c) => c.stage === "plate");
  return (
    <div className="mb-6 space-y-4">
      {review.length > 0 && (
        <Section title="Designs to review" count={review.length} icon={<ScanEye className="h-4 w-4 text-emerald-600" aria-hidden />}
          note="The customer approved these designs. Check each one against the order, then approve it for plate.">
          {review.map((c) => <ReviewCard key={c.order_id} c={c} base={base} onDone={load} />)}
        </Section>
      )}
      {plate.length > 0 && (
        <Section title="Approved designs — ready for plate" count={plate.length} icon={<Layers className="h-4 w-4 text-navy-600" aria-hidden />}
          note="Approved by the salesperson. Open an order to process its plate.">
          {plate.map((c) => <ReviewCard key={c.order_id} c={c} base={base} onDone={load} />)}
        </Section>
      )}
    </div>
  );
}

function Section({ title, count, icon, note, children }: { title: string; count: number; icon: ReactNode; note: string; children: ReactNode }) {
  return (
    <Card>
      <div className="border-b border-slate-100 px-5 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          {icon} {title} <Badge tone="navy">{count}</Badge>
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">{note}</p>
      </div>
      <div className="grid gap-4 p-4 sm:grid-cols-2 xl:grid-cols-3">{children}</div>
    </Card>
  );
}

function ReviewCard({ c, base, onDone }: { c: DesignReviewCard; base: string; onDone: () => void }) {
  const [big, setBig] = useState(false);
  const [mode, setMode] = useState<"" | "approve" | "return">("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function act() {
    setBusy(true);
    setError(null);
    try {
      if (mode === "approve") await ordersService.salesApprove(c.order_id, text.trim());
      else await ordersService.salesReturn(c.order_id, text.trim());
      onDone();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col rounded-xl border border-slate-200 bg-white p-3">
      <button type="button" onClick={() => c.previewable && setBig(true)} className="block w-full text-left" aria-label={`Open design for ${c.order_code}`}>
        {c.version_id ? (
          <ProtectedDesign orderId={c.order_id} versionId={c.version_id} orderCode={c.order_code} isPdf={c.is_pdf} maxHeight={240} clickToZoom={false} />
        ) : (
          <div className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">No design file found</div>
        )}
      </button>
      <div className="mt-2 flex-1 text-sm">
        <Link href={`${base}/orders/${c.order_id}`} className="font-mono text-xs text-navy-700 hover:underline">{c.order_code}</Link>
        <div className="font-medium text-slate-900">{c.customer_name}{c.customer_company ? ` · ${c.customer_company}` : ""}</div>
        <div className="text-slate-600">{c.product} × {c.quantity.toLocaleString("en-IN")} {c.unit}</div>
        <div className="mt-1 flex flex-wrap gap-1.5 text-xs text-slate-500">
          {c.version_no && <Badge tone={c.approved_by_customer ? "green" : "slate"}>V{c.version_no}{c.approved_by_customer ? " · customer approved" : ""}</Badge>}
          {c.designer && <span>Designer: {c.designer}</span>}
        </div>
      </div>
      {error && <div className="mt-2"><Alert>{error}</Alert></div>}
      {c.stage === "sales_review" && (
        <div className="mt-3">
          {mode ? (
            <div className="space-y-2">
              <TextAreaField
                label={mode === "return" ? "What needs correcting? *" : "Remarks (optional)"}
                name={`rv-${c.order_id}`}
                value={text}
                onChange={(e) => setText(e.target.value)}
                rows={2}
                maxLength={2000}
              />
              <div className="flex gap-2">
                <Button onClick={act} loading={busy} disabled={mode === "return" && text.trim().length < 3}
                  variant={mode === "approve" ? "primary" : "danger"}>
                  {mode === "approve" ? "Approve for plate" : "Send back to designer"}
                </Button>
                <Button variant="ghost" onClick={() => { setMode(""); setText(""); }}>Cancel</Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => setMode("approve")}><CheckCircle2 className="mr-1 h-4 w-4" aria-hidden /> Approve for plate</Button>
              <Button variant="secondary" onClick={() => setMode("return")}><Undo2 className="mr-1 h-4 w-4" aria-hidden /> Doesn&apos;t match</Button>
            </div>
          )}
        </div>
      )}
      {c.stage === "plate" && (
        <div className="mt-3">
          <Link href={`${base}/orders/${c.order_id}`}><Button variant="secondary">Open order → plate</Button></Link>
        </div>
      )}
      <DesignLightbox open={big} onClose={() => setBig(false)} orderId={c.order_id} versionId={c.version_id} orderCode={c.order_code}
        isPdf={c.is_pdf} title={`${c.order_code} · ${c.customer_name}`} />
    </div>
  );
}

// ----------------------------------------------------------------------------- designer: plate progress

export function DesignerPlateBox() {
  const [rows, setRows] = useState<PlateRow[] | null>(null);
  useEffect(() => {
    boardsService.myPlate().then(setRows).catch(() => setRows([]));
  }, []);
  if (!rows || rows.length === 0) return null;
  return (
    <Card className="mb-6">
      <div className="border-b border-slate-100 px-5 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Layers className="h-4 w-4 text-navy-600" aria-hidden /> My designs at plate & production
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">View only. Lallan Sir updates the plate.</p>
      </div>
      <ul className="divide-y divide-slate-100">
        {rows.map((r) => (
          <li key={r.order_id}>
            <Link href={`/employee/orders/${r.order_id}`} className="flex flex-wrap items-center gap-3 px-5 py-3 hover:bg-slate-50">
              <div className="min-w-0 flex-1">
                <div className="font-mono text-[11px] text-slate-400">{r.order_code}</div>
                <div className="truncate text-sm font-medium text-slate-900">{r.customer_name} · {r.product}</div>
                <div className="text-xs text-slate-500">
                  {r.plate_vendor && <>Plate vendor: {r.plate_vendor} · </>}
                  {r.plate_sent_at ? <>Plate sent {formatDateTime(r.plate_sent_at)}</> : r.plate_started_at ? <>Started {formatDateTime(r.plate_started_at)}</> : <>Approved {formatDateTime(r.approved_at)}</>}
                  {r.plate_remarks && <> · “{r.plate_remarks}”</>}
                </div>
              </div>
              <div className="flex flex-col items-end gap-1">
                <Badge tone={r.plate_status === "sent" ? "green" : r.plate_status === "in_process" ? "blue" : "amber"}>Plate: {r.plate_label}</Badge>
                {r.stage === "production" && <span className="text-xs text-slate-500">In production</span>}
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ----------------------------------------------------------------------------- orders waiting for a bill

export function UnbilledBox() {
  const base = useBase();
  const [rows, setRows] = useState<UnbilledOrder[] | null>(null);
  useEffect(() => {
    billsService.unbilled().then(setRows).catch(() => setRows([]));
  }, []);
  if (!rows || rows.length === 0) return null;
  return (
    <Card className="mb-6">
      <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <ReceiptText className="h-4 w-4 text-navy-600" aria-hidden /> Orders without a bill <Badge tone="amber">{rows.length}</Badge>
        </h2>
        <Link href={`${base}/bills`} className="text-xs font-medium text-navy-700 hover:underline">All bills</Link>
      </div>
      <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto">
        {rows.map((o) => (
          <li key={o.id} className="flex items-center gap-3 px-5 py-2.5">
            <div className="min-w-0 flex-1">
              <Link href={`${base}/orders/${o.id}`} className="font-mono text-[11px] text-navy-700 hover:underline">{o.order_code}</Link>
              <div className="truncate text-sm text-slate-900">{o.customer_name} · {o.product} × {o.quantity.toLocaleString("en-IN")} {o.unit}</div>
            </div>
            <Link href={`${base}/bills/new?order=${o.id}`}>
              <Button variant="secondary"><ReceiptText className="mr-1 h-4 w-4" aria-hidden /> Make bill</Button>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ----------------------------------------------------------------------------- v2.9 payments

/** Boss / Accounts: payment proofs waiting to be checked. */
export function PaymentsToCheckBox() {
  const base = useBase();
  const [rows, setRows] = useState<PaymentToCheck[] | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [rejectFor, setRejectFor] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    ordersService.paymentsToCheck().then(setRows).catch(() => setRows([]));
  }, []);
  useEffect(load, [load]);
  if (!rows || rows.length === 0) return null;

  async function act(id: number, verify: boolean) {
    setBusy(id);
    setError(null);
    try {
      await ordersService.checkPayment(id, verify, reason.trim());
      setRejectFor(null);
      setReason("");
      load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card className="mb-6">
      <div className="border-b border-slate-100 px-5 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <IndianRupee className="h-4 w-4 text-emerald-600" aria-hidden /> Payments to check <Badge tone="amber">{rows.length}</Badge>
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">UPI / bank / cheque proofs are confirmed by the bank statement upload. Cash needs your Verify. Orders wait for this.</p>
      </div>
      {error && <div className="px-5 pt-3"><Alert>{error}</Alert></div>}
      <ul className="max-h-[28rem] divide-y divide-slate-100 overflow-y-auto">
        {rows.map((p) => (
          <li key={p.id} className="px-5 py-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold tabular-nums text-slate-900">{rupee(p.amount)}</span>
                  <Badge tone="slate">{p.checkpoint_label}</Badge>
                  {["upi", "bank", "card", "cheque"].includes(p.mode) ? (
                    <Badge tone={p.bank_status === "not_found" || p.bank_status === "no_reference" ? "red" : "navy"}>
                      {p.bank_status === "not_found" ? "Not found in bank" : p.bank_status === "no_reference" ? "No reference no." : "Bank statement will confirm"}
                    </Badge>
                  ) : (
                    <Badge tone="amber">Cash — check by hand</Badge>
                  )}
                  <Link href={`${base}/orders/${p.order_id}`} className="font-mono text-xs text-navy-700 hover:underline">{p.order_code}</Link>
                </div>
                <div className="truncate text-xs text-slate-500">
                  {p.customer_name} · {p.mode_label}{p.reference ? ` · ref ${p.reference}` : ""} · paid {formatDate(p.paid_on)} · by {p.added_by}
                  {p.order_amount != null && <> · order {rupee(p.order_amount)}</>}
                </div>
              </div>
              {p.file_id && (
                <ProofButton fileId={p.file_id} name={p.file_name} type={p.file_type} className="text-left text-sm font-medium text-navy-700 hover:underline">View proof</ProofButton>
              )}
              {rejectFor !== p.id && (
                <>
                  <Button onClick={() => void act(p.id, true)} loading={busy === p.id}>Verify</Button>
                  <Button variant="secondary" onClick={() => { setRejectFor(p.id); setReason(""); }}>Reject</Button>
                </>
              )}
            </div>
            {rejectFor === p.id && (
              <div className="mt-2 space-y-2">
                <TextAreaField label="Why is it rejected? *" name={`rj-${p.id}`} value={reason} onChange={(e) => setReason(e.target.value)} rows={2} maxLength={1000} />
                <div className="flex gap-2">
                  <Button variant="danger" onClick={() => void act(p.id, false)} loading={busy === p.id} disabled={reason.trim().length < 3}>Reject proof</Button>
                  <Button variant="ghost" onClick={() => setRejectFor(null)}>Cancel</Button>
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Salesperson: orders waiting for a payment proof from them. */
export function PaymentNeededBox() {
  const base = useBase();
  const [rows, setRows] = useState<PaymentNeeded[] | null>(null);
  useEffect(() => {
    ordersService.paymentsNeeded().then(setRows).catch(() => setRows([]));
  }, []);
  if (!rows || rows.length === 0) return null;
  return (
    <Card className="mb-6 border-amber-200">
      <div className="border-b border-slate-100 px-5 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <IndianRupee className="h-4 w-4 text-amber-600" aria-hidden /> Payment proofs needed <Badge tone="amber">{rows.length}</Badge>
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">These orders can&apos;t move forward until you attach the payment proof.</p>
      </div>
      <ul className="divide-y divide-slate-100">
        {rows.map((r) => (
          <li key={r.order_id}>
            <Link href={`${base}/orders/${r.order_id}`} className="flex flex-wrap items-center gap-3 px-5 py-2.5 hover:bg-slate-50">
              <span className="font-mono text-xs text-navy-700">{r.order_code}</span>
              <span className="min-w-0 flex-1 truncate text-sm text-slate-900">{r.customer_name}</span>
              {r.rejected && <Badge tone="red">Proof rejected</Badge>}
              <Badge tone="amber">{r.label}</Badge>
              {r.balance != null && <span className="text-xs text-slate-500">balance {rupee(r.balance)}</span>}
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}
