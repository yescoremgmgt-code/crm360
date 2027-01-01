"use client";

import { Banknote, CheckCircle2, Clock, IndianRupee, Link2, Pencil, Plus, Trash2, TriangleAlert, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ProofThumb, VerifyBar } from "@/components/orders/ProofLightbox";
import { Alert, Badge, Button, Card, cx, Field, Modal, SelectField, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { ordersService, PAYMENT_MODES, rupee, type LinkCandidate, type Order, type Payment, type PaymentSummary, type ProofRead } from "@/services/orders";

const STEPS: { key: "advance" | "second" | "final"; label: string; when: string }[] = [
  { key: "advance", label: "Advance", when: "before submitting" },
  { key: "second", label: "2nd payment", when: "before plate" },
  { key: "final", label: "Final payment", when: "before dispatch" },
];

const todayISO = () => new Date(Date.now() + 5.5 * 3600_000).toISOString().slice(0, 10);

/** v2.9: payment proofs on an order — three checkpoints, verified by the Boss / Accounts. */
export function PaymentsPanel({ order, onChanged }: { order: Order; onChanged?: () => void }) {
  const [s, setS] = useState<PaymentSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState<false | "proof" | "manual">(false); // v2.115: "manual" = cash / no screenshot
  const [linking, setLinking] = useState(false); // v2.115
  const [noProof, setNoProof] = useState(false); // v2.27
  const [waive, setWaive] = useState(false); // v2.113
  const [waiveWhy, setWaiveWhy] = useState("");
  const [waiveBusy, setWaiveBusy] = useState(false);
  const [waiveErr, setWaiveErr] = useState<string | null>(null);

  const load = useCallback(() => {
    ordersService.payments(order.id).then(setS).catch((e) => setError(errorMessage(e)));
  }, [order.id]);
  useEffect(load, [load, order.stage, order.stage_status]);

  if (error) return <Alert>{error}</Alert>;
  if (!s) return null;

  return (
    <Card className="mb-6">
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 px-5 py-3">
        <IndianRupee className="h-4 w-4 text-slate-400" aria-hidden />
        <h2 className="text-base font-semibold text-slate-900">Payments</h2>
        {s.needed && (
          <Badge tone="amber">
            {s.needed === "advance" ? "Advance proof needed" : s.needed === "second" ? "2nd payment proof needed" : "Final payment needed"}
          </Badge>
        )}
        <div className="ml-auto flex flex-wrap gap-2">
          {s.can_add_no_proof && (
            <Button variant="ghost" onClick={() => setNoProof(true)} title="Temporary: for orders stuck without a proof">
              <TriangleAlert className="mr-1 h-4 w-4 text-amber-600" aria-hidden /> Without proof
            </Button>
          )}
          {s.can_add && (
            <Button variant="secondary" onClick={() => setAdding("manual")} title="Cash or any payment without a screenshot — counts once the Boss or Accounts verify it">
              <Banknote className="mr-1 h-4 w-4" aria-hidden /> Cash / no screenshot
            </Button>
          )}
          {s.can_add && (
            <Button variant={s.needed ? "primary" : "secondary"} onClick={() => setAdding("proof")}>
              <Plus className="mr-1 h-4 w-4" aria-hidden /> Add payment proof
            </Button>
          )}
        </div>
      </div>
      {/* v2.113: go ahead without a 2nd payment proof — the Boss / Lallan Sir */}
      {s.second_waived && (
        <div className="border-b border-emerald-200 bg-emerald-50 px-5 py-2 text-sm text-emerald-900">
          Allowed to go ahead without a 2nd payment proof{s.second_waived.by ? ` by ${s.second_waived.by}` : ""}
          {s.second_waived.at ? ` (${formatDateTime(s.second_waived.at)})` : ""}{s.second_waived.reason ? ` — ${s.second_waived.reason}` : ""}.
        </div>
      )}
      {s.can_waive_second && ["sales_review", "plate"].includes(order.stage) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-200 bg-amber-50 px-5 py-2 text-sm text-amber-900">
          <span>No 2nd payment proof. If the client already paid 50% (e.g. with the advance), you can let it go to the plate vendor / printer.</span>
          <Button variant="secondary" onClick={() => { setWaive(true); setWaiveErr(null); }}>Allow without 2nd payment</Button>
        </div>
      )}
      <Modal open={waive} onClose={() => setWaive(false)} title={`Allow without 2nd payment — ${order.order_code}`}
        footer={<>
          <Button variant="ghost" onClick={() => setWaive(false)}>Cancel</Button>
          <Button loading={waiveBusy} disabled={waiveWhy.trim().length < 3} onClick={async () => {
            setWaiveBusy(true);
            setWaiveErr(null);
            try { setS(await ordersService.waiveSecond(order.id, waiveWhy.trim())); setWaive(false); setWaiveWhy(""); onChanged?.(); }
            catch (e) { setWaiveErr(errorMessage(e)); }
            finally { setWaiveBusy(false); }
          }}>Allow</Button>
        </>}>
        <div className="space-y-3">
          <p className="text-sm text-slate-700">The order can then be approved for plate and e-mailed to the plate vendor / printer without a 2nd payment proof. The final payment is still needed before dispatch.</p>
          <TextAreaField label="Why? *" name="waive-why" value={waiveWhy} rows={2} maxLength={500} onChange={(e) => setWaiveWhy(e.target.value)}
            placeholder="e.g. Client paid 50% with the advance" />
          {waiveErr && <Alert>{waiveErr}</Alert>}
        </div>
      </Modal>
      {s.items.some((p) => p.no_proof && !p.file_id && p.status !== "rejected") && (
        <div className="border-b border-amber-200 bg-amber-50 px-5 py-2 text-sm text-amber-900">
          <TriangleAlert className="mr-1 inline h-4 w-4" aria-hidden />
          This order has a payment passed <b>without proof</b>. It was confirmed by management, not by a proof or bank statement.
        </div>
      )}

      {s.missing?.includes("advance") && (
        <div className="mx-5 mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800 ring-1 ring-red-200">
          <TriangleAlert className="mr-1 inline h-4 w-4" aria-hidden />
          <b>Advance payment missing.</b> It was deleted after the order moved on. Add the advance — it is still compulsory.
        </div>
      )}
      <div className="grid grid-cols-2 gap-3 px-5 py-4 sm:grid-cols-4">
        <Stat label="Order amount" value={rupee(s.amount_total)} />
        <Stat label="Received" value={rupee(s.received)} sub={Number(s.pending) > 0 ? `${rupee(s.pending)} not checked yet` : undefined} />
        <Stat label="Verified" value={rupee(s.verified)} />
        {Number(s.balance) < 0
          ? <Stat label="Excess received" value={rupee(String(-Number(s.balance)))} strong /> /* v2.49: more paid than the order amount */
          : <Stat label="Balance" value={rupee(s.balance)} strong={Number(s.balance) > 0} />}
      </div>

      {/* v2.115: the client's orders linked in the ledger — payments checked together */}
      {s.link ? (
        <div className="mx-5 mb-3 rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-900 ring-1 ring-sky-200">
          <div className="flex flex-wrap items-center gap-2">
            <Link2 className="h-4 w-4" aria-hidden />
            <b>Linked in the client&apos;s ledger — payments checked together:</b>
            {s.can_link && (
              <button className="ml-auto text-xs font-medium text-sky-800 hover:underline" onClick={() => setLinking(true)}>Link more</button>
            )}
            {s.can_link && (
              <button className="text-xs font-medium text-red-700 hover:underline" onClick={async () => {
                if (!window.confirm(`Unlink ${order.order_code}? Its payments will be checked on their own again.`)) return;
                try { setS(await ordersService.unlinkPayments(order.id)); onChanged?.(); } catch (e) { window.alert(errorMessage(e)); }
              }}>Unlink this order</button>
            )}
          </div>
          <ul className="mt-1 space-y-0.5 text-xs">
            {s.link.orders.map((x) => (
              <li key={x.id} className={cx(x.this && "font-semibold")}>
                {x.order_code}{x.this ? " (this order)" : ""}: {rupee(x.received)} paid of {rupee(x.amount_total)}
                {Number(x.balance) < 0 ? ` — ${rupee(String(-Number(x.balance)))} extra` : Number(x.balance) > 0 ? ` — ${rupee(x.balance)} due` : " — paid"}
              </li>
            ))}
          </ul>
          <div className="mt-1 text-xs">
            Together: <b>{rupee(s.link.received)}</b> paid of <b>{rupee(s.link.amount_total)}</b>
            {Number(s.link.balance) > 0 ? <> — <b>{rupee(s.link.balance)}</b> due</> : Number(s.link.balance) < 0 ? <> — {rupee(String(-Number(s.link.balance)))} extra</> : " — fully paid"}
          </div>
        </div>
      ) : s.can_link && order.stage !== "cancelled" ? (
        <div className="px-5 pb-3">
          <button className="inline-flex items-center gap-1 text-xs font-medium text-navy-700 hover:underline" onClick={() => setLinking(true)}>
            <Link2 className="h-3.5 w-3.5" aria-hidden /> Link with this client&apos;s other orders (one paid less, another more)
          </button>
        </div>
      ) : null}
      {linking && <LinkOrders orderId={order.id} onClose={() => setLinking(false)} onSaved={(x) => { setS(x); setLinking(false); onChanged?.(); }} />}

      <div className="flex flex-wrap gap-2 px-5 pb-4">
        {STEPS.map((st) => {
          const c = s.checkpoints[st.key];
          return (
            <div key={st.key} className={cx("flex items-center gap-1.5 rounded-full px-3 py-1 text-xs ring-1",
              c.verified ? "bg-emerald-50 text-emerald-800 ring-emerald-200" : c.attached ? "bg-amber-50 text-amber-800 ring-amber-200" : "bg-white text-slate-500 ring-slate-200")}>
              {c.verified ? <CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> : <Clock className="h-3.5 w-3.5" aria-hidden />}
              <b>{st.label}</b> · {c.verified ? "verified" : c.attached ? "waiting for check" : st.when}
              {(() => {
                // v2.34: a stage can be paid in parts — show how much came in and in how many payments
                const g = s.stages?.find((x) => x.checkpoint === st.key);
                return g && g.count > 0 ? <span className="opacity-80">· {rupee(g.amount)}{g.count > 1 ? ` in ${g.count} payments` : ""}{g.pending_count > 0 && g.verified_count > 0 ? ` (${g.pending_count} not checked)` : ""}</span> : null;
              })()}
            </div>
          );
        })}
      </div>

      {s.items.length > 0 && (
        <ul className="divide-y divide-slate-100 border-t border-slate-100">
          {s.items.map((p) => <PaymentRow key={p.id} p={p} canVerify={s.can_verify} onDone={() => { load(); onChanged?.(); }} />)}
        </ul>
      )}

      {noProof && (
        <NoProofPayment orderId={order.id} balance={s.balance === null ? null : String(s.balance)} choose={s.can_choose_checkpoint ? (!s.checkpoints.advance.attached ? "advance" : !s.checkpoints.second.attached && s.next_checkpoint !== "advance" ? "second" : s.next_checkpoint) : null} onClose={() => setNoProof(false)}
          onSaved={() => { setNoProof(false); load(); onChanged?.(); }} />
      )}
      {adding && (
        <AddPayment orderId={order.id} balance={s.balance} choose={s.can_choose_checkpoint ? (!s.checkpoints.advance.attached ? "advance" : !s.checkpoints.second.attached && s.next_checkpoint !== "advance" ? "second" : s.next_checkpoint) : null} onClose={() => setAdding(false)}
          manual={adding === "manual"} onSaved={(n) => { setS(n); setAdding(false); onChanged?.(); }} />
      )}
    </Card>
  );
}

function Stat({ label, value, sub, strong }: { label: string; value: string; sub?: string; strong?: boolean }) {
  return (
    <div>
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cx("text-lg font-semibold tabular-nums", strong ? "text-amber-700" : "text-slate-900")}>{value}</div>
      {sub && <div className="text-[11px] text-amber-700">{sub}</div>}
    </div>
  );
}

function PaymentRow({ p, canVerify, onDone }: { p: Payment; canVerify: boolean; onDone: () => void }) {
  const [rejecting, setRejecting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false); // v2.34.2
  const [delReason, setDelReason] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function act(verify: boolean, why?: string) {
    setBusy(true);
    setError(null);
    try {
      await ordersService.checkPayment(p.id, verify, (why ?? reason).trim());
      setRejecting(false);
      onDone();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="px-5 py-3">
      <div className="flex flex-wrap items-start gap-3">
        {/* v2.89: the screenshot right here — a click opens it big, with Verify / Reject for checkers */}
        {p.file_id && (
          <ProofThumb fileId={p.file_id} name={p.file_name} type={p.file_type} height={180}
            footer={canVerify && p.status === "pending" ? (close) => (
              <VerifyBar
                summary={<><b className="text-lg">{rupee(p.amount)}</b> · {p.mode_label} · paid {formatDate(p.paid_on)}{p.reference ? <> · ref <b className="font-mono">{p.reference}</b></> : " · no reference"}</>}
                onVerify={async () => { await ordersService.checkPayment(p.id, true, ""); close(); onDone(); }}
                onReject={async (why) => { await ordersService.checkPayment(p.id, false, why); close(); onDone(); }}
              />
            ) : undefined} />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-base font-semibold tabular-nums text-slate-900">{rupee(p.amount)}</span>
            <Badge tone="slate">{p.part_label ?? p.checkpoint_label}</Badge>
            <Badge tone={p.status === "verified" ? "green" : p.status === "rejected" ? "red" : "amber"}>
              {p.status === "verified" ? "Verified" : p.status === "rejected" ? "Rejected" : "Waiting for check"}
            </Badge>
            {p.no_proof && <Badge tone="red">{p.file_id ? "⚠ No UTR / ref. in proof" : "⚠ No proof"}</Badge>}
            {p.manual && <Badge tone={p.status === "pending" ? "amber" : "slate"}>{p.status === "pending" ? "Entered by hand — counts once verified" : "Entered by hand"}</Badge>}
            {p.ref_changed && <Badge tone="amber">Ref. changed by hand</Badge>}
            {p.mode === "cheque" && p.status === "pending" && <Badge tone="amber">Cheque — Boss / Accounts verify</Badge>}
            {p.bank_status === "matched" && <Badge tone="green">Bank confirmed ✓</Badge>}
            {p.bank_status === "not_found" && <Badge tone="red">Not found in bank</Badge>}
            {p.bank_status === "no_reference" && <Badge tone="red">No reference no. — can&apos;t check with bank</Badge>}
          </div>
          <div className="mt-0.5 text-xs text-slate-500">
            {p.mode_label} · paid {formatDate(p.paid_on)}{p.reference ? ` · ref ${p.reference}` : ""}{p.approved_by ? ` · approved by ${p.approved_by}` : ""} · added by {p.added_by}, {formatDateTime(p.added_at)}
          </div>
          {p.note && <div className="mt-0.5 text-xs text-slate-600">{p.note}</div>}
          {p.no_proof && !p.file_id && <div className="mt-0.5 text-xs font-medium text-red-700">Passed without proof by {p.verified_by}: {p.no_proof_reason}</div>}
          {p.no_proof && !!p.file_id && <div className="mt-0.5 text-xs font-medium text-red-700">The proof has no UTR / reference number — counted as without proof. Only the Boss or Accounts can verify it.</div>}
          {p.ref_changed && <div className="mt-0.5 text-xs text-amber-800">The proof shows <b>{p.proof_read_ref}</b>; the reference was changed to <b>{p.reference}</b>.</div>}
          {p.status === "verified" && p.verified_by && <div className="mt-0.5 text-xs text-emerald-700">Verified by {p.verified_by}, {formatDateTime(p.verified_at)}</div>}
          {p.status === "rejected" && <div className="mt-0.5 text-xs text-red-700">Rejected by {p.verified_by}: {p.reject_reason}</div>}
        </div>
        <div className="flex items-center gap-2">
          {p.can_edit && !rejecting && (
            <Button variant="ghost" onClick={() => setEditing(true)} title={p.checked ? "Correct this checked payment (reason needed)" : "Fix a mistake in this entry"}>
              <Pencil className="mr-1 h-4 w-4" aria-hidden /> {p.checked ? "Correct" : "Edit"}
            </Button>
          )}
          {p.can_delete && !rejecting && (
            <Button variant="ghost" onClick={() => setDeleting(true)} title="Delete this payment entry (reason needed)" className="text-red-600">
              <Trash2 className="mr-1 h-4 w-4" aria-hidden /> Delete
            </Button>
          )}
          {canVerify && p.status === "pending" && !rejecting && (
            <>
              <Button onClick={() => void act(true)} loading={busy}><CheckCircle2 className="mr-1 h-4 w-4" aria-hidden /> Verify</Button>
              <Button variant="secondary" onClick={() => setRejecting(true)}><XCircle className="mr-1 h-4 w-4" aria-hidden /> Reject</Button>
            </>
          )}
        </div>
      </div>
      {rejecting && (
        <div className="mt-2 space-y-2">
          <TextAreaField label="Why is this proof rejected? *" name={`rej-${p.id}`} value={reason} onChange={(e) => setReason(e.target.value)} rows={2} maxLength={1000}
            placeholder="e.g. Amount not received in the bank / screenshot unclear" />
          <div className="flex gap-2">
            <Button variant="danger" onClick={() => void act(false)} loading={busy} disabled={reason.trim().length < 3}>Reject proof</Button>
            <Button variant="ghost" onClick={() => setRejecting(false)}>Cancel</Button>
          </div>
        </div>
      )}
      {error && <div className="mt-2"><Alert>{error}</Alert></div>}
      {editing && <EditPayment p={p} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); onDone(); }} />}
      {deleting && (
        <Modal open onClose={() => setDeleting(false)} title="Delete this payment?"
          footer={<>
            <Button variant="ghost" onClick={() => setDeleting(false)}>Cancel</Button>
            <Button variant="danger" loading={busy} disabled={delReason.trim().length < 3} onClick={async () => {
              setBusy(true); setError(null);
              try { await ordersService.deletePayment(p.id, delReason.trim()); setDeleting(false); onDone(); }
              catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
            }}>Delete payment</Button>
          </>}>
          <p className="mb-3 text-sm text-slate-700">
            <b>{p.part_label ?? p.checkpoint_label}</b> · {rupee(p.amount)} · {p.mode_label} · {formatDate(p.paid_on)}
          </p>
          <p className="mb-3 text-sm text-slate-600">
            It is removed from the order&apos;s totals. The order timeline keeps a record of it, with your reason. The order
            doesn&apos;t move back, but the advance is still needed to move it forward.
          </p>
          <TextAreaField label="Why is it being deleted? *" name={`del-${p.id}`} value={delReason} onChange={(e) => setDelReason(e.target.value)}
            rows={2} maxLength={1000} placeholder="e.g. Added twice by mistake / wrong order" />
          {error && <div className="mt-3"><Alert>{error}</Alert></div>}
        </Modal>
      )}
    </li>
  );
}

/** v2.14: fix an unchecked payment entry, or (Boss / Accounts) correct a checked one with a reason. */
function EditPayment({ p, onClose, onSaved }: { p: Payment; onClose: () => void; onSaved: () => void }) {
  const [v, setV] = useState({ file: null as File | null, amount: String(Number(p.amount)), mode: p.mode, paid_on: p.paid_on, reference: p.reference ?? "" });
  const [note, setNote] = useState(p.note ?? "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const checked = !!p.checked;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await ordersService.editPayment(p.id, {
        file: v.file, amount: v.amount, mode: v.mode, paid_on: v.paid_on, reference: v.reference.trim() || undefined,
        note: note.trim() || undefined, reason: reason.trim() || undefined,
      });
      onSaved();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={checked ? "Correct a checked payment" : "Edit payment entry"}
      footer={<>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button onClick={() => void save()} loading={busy}
          disabled={!(Number(v.amount) > 0) || !v.paid_on || (checked && reason.trim().length < 3)
            || (!["cash", "other"].includes(v.mode) && v.reference.replace(/[^0-9a-z]/gi, "").length < 6
              && !(p.no_proof && !!p.file_id && !v.reference.trim()))}>
          {checked ? "Save correction" : "Save changes"}
        </Button>
      </>}>
      {checked ? (
        <p className="mb-3 text-sm text-amber-800">
          This payment was already {p.bank_status === "matched" ? "confirmed by the bank statement" : "verified"}. The correction and its
          reason are recorded on the order timeline with the old values, and the salesperson is told.
          {p.bank_status === "matched" && " If you change its amount or reference number, the bank match is undone."}
        </p>
      ) : (
        <p className="mb-3 text-sm text-slate-600">
          Fix any mistake below. The old values stay on the order timeline. It will be checked against the bank statement again.
        </p>
      )}
      <PaymentFields value={v} onChange={setV} fileOptional />
      <div className="mt-3 grid gap-3">
        <TextAreaField label="Note (optional)" name="pay-edit-note" value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000} />
        {checked && (
          <TextAreaField label="Reason for the correction *" name="pay-edit-reason" value={reason} onChange={(e) => setReason(e.target.value)}
            rows={2} maxLength={1000} placeholder="e.g. Salesperson typed 5,000 instead of 50,000" />
        )}
      </div>
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
    </Modal>
  );
}

type PayValue = { file: File | null; amount: string; mode: string; paid_on: string; reference: string; read?: ProofRead | null;
  approved_by?: string }; // v2.113
/** v2.113 (Boss, 1 Jan 2027): who approved the payment — chosen on every payment screenshot. */
export const APPROVERS = ["Box", "Satish Sir", "Himanshu Sir", "Lallan Sir"];

export function PaymentFields({ value, onChange, fileOptional = false }: {
  value: PayValue;
  onChange: (v: PayValue) => void;
  /** v2.14: editing — keep the current proof unless a new one is chosen */
  fileOptional?: boolean;
}) {
  const [reading, setReading] = useState(false);
  const needsRef = !["cash", "other"].includes(value.mode);

  // v2.35: the CRM reads the UTR / reference / cheque number from the proof; the salesperson can correct it
  async function pick(file: File | null) {
    const next: PayValue = { ...value, file, read: null };
    onChange(next);
    if (!file || !needsRef) return;
    setReading(true);
    try {
      const r = await ordersService.readProof(file);
      onChange({
        ...next, read: r,
        reference: r.reference && !next.reference.trim() ? r.reference : next.reference,
        amount: !next.amount && r.amount ? String(r.amount) : next.amount,
        paid_on: r.date && r.date <= todayISO() && next.paid_on === todayISO() ? r.date : next.paid_on,
      });
    } catch {
      onChange({ ...next, read: { status: "failed", reference: null, message: "The proof couldn't be read — type the number." } });
    } finally {
      setReading(false);
    }
  }

  const r = value.read;
  const amountDiffers = r?.amount && value.amount && Math.abs(Number(value.amount) - r.amount) > 0.5;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="sm:col-span-2">
        <label className="mb-1 block text-sm font-medium text-slate-700">
          {fileOptional ? "New proof (optional — the current one is kept otherwise)" : "Payment proof *"}{" "}
          <span className="font-normal text-slate-500">(photo / screenshot / PDF)</span>
        </label>
        <input type="file" accept="image/*,application/pdf" onChange={(e) => void pick(e.target.files?.[0] ?? null)}
          className="block w-full text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-navy-50 file:px-3 file:py-2 file:text-sm file:font-medium file:text-navy-800" />
        {reading && <p className="mt-1.5 text-xs text-slate-500">Reading the proof…</p>}
        {!reading && r && needsRef && (
          <p className={cx("mt-1.5 rounded-md px-2 py-1 text-xs",
            r.status === "found" ? "bg-emerald-50 text-emerald-800" : r.status === "none" ? "bg-amber-50 text-amber-900" : "bg-slate-100 text-slate-600")}>
            {r.status === "found" && <>Read from the proof: <b>{r.reference}</b> — check it below and correct it if needed.</>}
            {r.status === "none" && <>No UTR / reference number found in this proof. If you save it like this it is recorded as <b>without proof</b>, and only the Boss or Accounts can verify it.</>}
            {r.status === "failed" && <>{r.message ?? "The proof couldn't be read."} Type the number yourself.</>}
          </p>
        )}
      </div>
      <Field label="Amount received (₹) *" name="pay-amount" type="number" min={1} step="0.01" value={value.amount} onChange={(e) => onChange({ ...value, amount: e.target.value })}
        hint={amountDiffers ? `The proof shows ₹${r!.amount!.toLocaleString("en-IN")} — check the amount.` : undefined} />
      <SelectField label="Paid by *" name="pay-mode" value={value.mode} onChange={(v) => onChange({ ...value, mode: v })}
        options={PAYMENT_MODES.map(([k, l]) => ({ value: k, label: l }))} />
      <Field label="Payment date *" name="pay-date" type="date" max={todayISO()} value={value.paid_on} onChange={(e) => onChange({ ...value, paid_on: e.target.value })} />
      <Field
        label={!needsRef ? "Receipt no. (optional)" : value.mode === "cheque" ? "Cheque no." : "UTR / UPI Ref No."}
        name="pay-ref" value={value.reference} onChange={(e) => onChange({ ...value, reference: e.target.value })} maxLength={80}
        hint={!needsRef ? undefined : value.mode === "cheque"
          ? "Read from the cheque photo. A cheque counts only after the Boss or Accounts verify it."
          : "Read from the screenshot automatically — correct it if it's wrong (PhonePe: the UTR, not the T… ID)."}
      />
    </div>
  );
}

/** Can this payment be saved? A UTR / reference is needed unless the proof was read and has none (without proof). */
export function payReady(v: PayValue): boolean {
  if (!v.file || !(Number(v.amount) > 0) || !v.paid_on) return false;
  if (["cash", "other"].includes(v.mode)) return true;
  return v.reference.replace(/[^0-9a-z]/gi, "").length >= 6 || v.read?.status === "none";
}

export const emptyPayment = (): PayValue => ({ file: null, amount: "", mode: "upi", paid_on: todayISO(), reference: "", read: null });

/** v2.99 (Boss, 28 Dec 2026): several screenshots at once — each becomes its own payment (its own UTR). */
export type PayRow = PayValue & { key: string; url: string | null; error?: string | null; reading?: boolean;
  /** v2.115: cash / manual payment — no screenshot (a receipt photo is optional) */
  manual?: boolean; note?: string };
export const manualRow = (approvedBy = ""): PayRow => ({
  ...emptyPayment(), mode: "cash", approved_by: approvedBy, key: `${Date.now()}-${Math.random()}`, url: null, manual: true, note: "",
});
const manualReady = (r: PayRow) => Number(r.amount) > 0 && !!r.paid_on && (r.mode === "cash" || (r.note ?? "").trim().length >= 3);
const MAX_AT_ONCE = 10;

export const rowsReady = (rows: PayRow[]) => rows.length > 0
  && rows.every((r) => !r.reading && (r.manual ? manualReady(r) : payReady(r)) && !!r.approved_by);
export const rowsTotal = (rows: PayRow[]) => rows.reduce((a, r) => a + (Number(r.amount) || 0), 0);

/** Save every row as its own payment, one after another. Returns the rows that failed (with the reason) and the
 * last summary. */
export async function saveRows(orderId: number, rows: PayRow[], extra: { note?: string; checkpoint?: string } = {}):
  Promise<{ failed: PayRow[]; summary: PaymentSummary | null }> {
  const failed: PayRow[] = [];
  let summary: PaymentSummary | null = null;
  for (const r of rows) {
    try {
      if (r.manual) { // v2.115
        summary = await ordersService.addManualPayment(orderId, {
          file: r.file, amount: r.amount, mode: r.mode, paid_on: r.paid_on, reference: r.reference.trim() || undefined,
          note: [r.note?.trim(), extra.note].filter(Boolean).join(" — ") || undefined, checkpoint: extra.checkpoint, approved_by: r.approved_by,
        });
        continue;
      }
      summary = await ordersService.addPayment(orderId, {
        file: r.file!, amount: r.amount, mode: r.mode, paid_on: r.paid_on, reference: r.reference.trim() || undefined,
        note: extra.note, checkpoint: extra.checkpoint, approved_by: r.approved_by,
      });
    } catch (e) {
      failed.push({ ...r, error: errorMessage(e) });
    }
  }
  return { failed, summary };
}

export function MultiPaymentFields({ rows, onChange, idPrefix = "mp" }: {
  rows: PayRow[];
  onChange: (fn: (rows: PayRow[]) => PayRow[]) => void;
  idPrefix?: string;
}) {
  const [drag, setDrag] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [approver, setApprover] = useState(""); // v2.113: one choice for all the screenshots added together

  async function add(files: File[]) {
    setNote(null);
    // v2.99.1: some phone galleries give no file type — accept by name too (the server checks every file)
    const ok = files.filter((f) => f.type.startsWith("image/") || f.type === "application/pdf"
      || (!f.type && /\.(jpe?g|png|webp|heic|heif|gif|pdf)$/i.test(f.name)) || !f.type);
    const room = MAX_AT_ONCE - rows.length;
    const fresh = ok.filter((f) => !rows.some((r) => r.file && r.file.name === f.name && r.file.size === f.size)).slice(0, Math.max(room, 0));
    if (ok.length > fresh.length) setNote(room <= 0 || ok.length - fresh.length > 0 ? `Up to ${MAX_AT_ONCE} screenshots at once; duplicates are skipped.` : null);
    if (!fresh.length) return;
    const base = rows[rows.length - 1];
    const made: PayRow[] = fresh.map((f) => ({
      ...emptyPayment(), mode: base?.mode ?? "upi", approved_by: approver || base?.approved_by || "", file: f, key: `${Date.now()}-${Math.random()}`,
      url: f.type.startsWith("image/") ? URL.createObjectURL(f) : null, reading: true,
    }));
    onChange((rs) => [...rs, ...made]);
    await Promise.all(made.map(async (row) => {
      let patch: Partial<PayRow>;
      try {
        const r = ordersService.readProof(row.file!);
        const read = await r;
        patch = {
          read, reference: read.reference ?? "", amount: read.amount ? String(read.amount) : "",
          paid_on: read.date && read.date <= todayISO() ? read.date : row.paid_on,
        };
      } catch {
        patch = { read: { status: "failed", reference: null, message: "The proof couldn't be read — type the number." } };
      }
      onChange((rs) => rs.map((x) => (x.key === row.key ? { ...x, ...patch, reading: false } : x)));
    }));
  }

  const set = (key: string, v: Partial<PayRow>) => onChange((rs) => rs.map((x) => (x.key === key ? { ...x, ...v, error: null } : x)));
  const remove = (key: string) => onChange((rs) => {
    const r = rs.find((x) => x.key === key);
    if (r?.url) URL.revokeObjectURL(r.url);
    return rs.filter((x) => x.key !== key);
  });
  const refs = rows.map((r) => r.reference.replace(/[^0-9a-z]/gi, "").toUpperCase()).filter((x) => x.length >= 6);
  const dupRef = (r: PayRow) => {
    const k = r.reference.replace(/[^0-9a-z]/gi, "").toUpperCase();
    return k.length >= 6 && refs.filter((x) => x === k).length > 1;
  };

  return (
    <div onPaste={(e) => { const fs = Array.from(e.clipboardData.files) as File[]; if (fs.length) { e.preventDefault(); void add(fs); } }}>
      {/* v2.99.1: a photos-only picker — on Android this opens the phone's Photo picker, which lets you tick many
          screenshots at once (a picker that also allows PDFs opens the Gallery / Files chooser, where some phones'
          Gallery apps return only one photo). PDFs have their own small button. */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); void add(Array.from(e.dataTransfer.files) as File[]); }}
        className={cx("rounded-lg border-2 border-dashed p-4 text-center text-sm", drag ? "border-navy-500 bg-navy-50" : "border-slate-300")}>
        <div className="font-medium text-slate-800">{rows.length ? "Add more screenshots" : "Payment proof(s) *"}</div>
        <div className="mt-2 flex flex-wrap items-center justify-center gap-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-navy-900 px-3 py-2 font-medium text-white hover:bg-navy-800">
            <Plus className="h-4 w-4" aria-hidden /> Select screenshots
            <input type="file" multiple accept="image/*" className="hidden"
              onChange={(e) => { void add(e.target.files ? Array.from(e.target.files) : []); e.target.value = ""; }} />
          </label>
          <button type="button" onClick={() => onChange((rs) => [...rs, manualRow(approver || rs[rs.length - 1]?.approved_by || "")])}
            className="inline-flex items-center gap-1 rounded-lg px-3 py-2 text-xs font-medium text-navy-700 ring-1 ring-slate-200 hover:bg-slate-50">
            <Banknote className="h-3.5 w-3.5" aria-hidden /> Cash / no screenshot
          </button>
          <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg px-3 py-2 text-xs font-medium text-navy-700 ring-1 ring-slate-200 hover:bg-slate-50">
            Add PDF
            <input type="file" multiple accept="application/pdf,.pdf" className="hidden"
              onChange={(e) => { void add(e.target.files ? Array.from(e.target.files) : []); e.target.value = ""; }} />
          </label>
        </div>
        <div className="mt-2 text-xs text-slate-500">
          Tick all the screenshots together (phone: long-press the first one, then tap the others · computer: Ctrl + click),
          drag them here, or paste (Ctrl+V). Each screenshot is saved as its own payment (up to {MAX_AT_ONCE}).
        </div>
      </div>
      {note && <p className="mt-1.5 text-xs text-amber-700">{note}</p>}
      {/* v2.113 */}
      <div className="mt-3">
        <SelectField label="Approved by *" name={`${idPrefix}-approved-by`} value={approver || rows[0]?.approved_by || ""}
          onChange={(v) => { setApprover(v); onChange((rs) => rs.map((x) => ({ ...x, approved_by: v }))); }}
          options={[{ value: "", label: "Choose…" }, ...APPROVERS.map((a) => ({ value: a, label: a }))]} />
        {rows.length > 0 && !rows.every((r) => r.approved_by) && <p className="mt-1 text-xs text-amber-700">Choose who approved this payment.</p>}
      </div>
      <div className="mt-3 space-y-3">
        {rows.map((r, i) => {
          const needsRef = !["cash", "other"].includes(r.mode);
          const amountDiffers = r.read?.amount && r.amount && Math.abs(Number(r.amount) - r.read.amount) > 0.5;
          return (
            <div key={r.key} className={cx("rounded-lg border p-3", r.error ? "border-red-300 bg-red-50/40" : "border-slate-200")}>
              <div className="mb-2 flex items-start gap-3">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {r.url ? <img src={r.url} alt="" className="h-16 w-16 shrink-0 rounded border border-slate-200 object-cover" />
                  : r.manual && !r.file ? <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded border border-amber-200 bg-amber-50 text-amber-700"><Banknote className="h-6 w-6" aria-hidden /></div>
                  : <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded border border-slate-200 bg-slate-50 text-xs text-slate-500">PDF</div>}
                <div className="min-w-0 flex-1 text-xs">
                  <div className="truncate font-medium text-slate-800">{i + 1}. {r.manual ? "Cash / no screenshot" : r.file?.name}</div>
                  {r.manual && (
                    <div className="mt-1 space-y-1">
                      <p className="rounded bg-amber-50 px-1.5 py-0.5 text-amber-900">Entered by hand. It counts for the order once the Boss or Accounts verify it.</p>
                      <label className="inline-flex cursor-pointer items-center gap-1 font-medium text-navy-700 hover:underline">
                        {r.file ? `Receipt photo: ${r.file.name} (change)` : "+ Receipt photo (optional)"}
                        <input type="file" accept="image/*,application/pdf,.pdf" className="hidden" onChange={(e) => {
                          const f = e.target.files?.[0] ?? null; e.target.value = "";
                          if (r.url) URL.revokeObjectURL(r.url);
                          set(r.key, { file: f, url: f && f.type.startsWith("image/") ? URL.createObjectURL(f) : null });
                        }} />
                      </label>
                    </div>
                  )}
                  {r.reading && <p className="mt-1 text-slate-500">Reading the proof…</p>}
                  {!r.manual && !r.reading && r.read && needsRef && (
                    <p className={cx("mt-1 rounded px-1.5 py-0.5",
                      r.read.status === "found" ? "bg-emerald-50 text-emerald-800" : r.read.status === "none" ? "bg-amber-50 text-amber-900" : "bg-slate-100 text-slate-600")}>
                      {r.read.status === "found" && <>Read: <b>{r.read.reference}</b>{r.read.amount ? <> · ₹{r.read.amount.toLocaleString("en-IN")}</> : null} — check below.</>}
                      {r.read.status === "none" && <>No UTR / reference found — saved like this it counts as <b>without proof</b>.</>}
                      {r.read.status === "failed" && <>{r.read.message ?? "Couldn't read it."} Type the number.</>}
                    </p>
                  )}
                  {dupRef(r) && <p className="mt-1 font-medium text-red-700">Same UTR as another screenshot here — remove the duplicate.</p>}
                  {r.error && <p className="mt-1 font-medium text-red-700">Not saved: {r.error}</p>}
                </div>
                <button type="button" onClick={() => remove(r.key)} aria-label={`Remove screenshot ${i + 1}`}
                  className="rounded-md p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-700"><Trash2 className="h-4 w-4" aria-hidden /></button>
              </div>
              <div className="grid gap-2 sm:grid-cols-4">
                <Field label="Amount (₹) *" name={`${idPrefix}-amt-${i}`} type="number" min={1} step="0.01" value={r.amount}
                  onChange={(e) => set(r.key, { amount: e.target.value })}
                  hint={amountDiffers ? `Proof shows ₹${r.read!.amount!.toLocaleString("en-IN")}` : undefined} />
                <SelectField label="Paid by *" name={`${idPrefix}-mode-${i}`} value={r.mode} onChange={(v) => set(r.key, { mode: v })}
                  options={PAYMENT_MODES.map(([k, l]) => ({ value: k, label: l }))} />
                <Field label="Date *" name={`${idPrefix}-date-${i}`} type="date" max={todayISO()} value={r.paid_on} onChange={(e) => set(r.key, { paid_on: e.target.value })} />
                <Field label={r.manual ? (r.mode === "cheque" ? "Cheque no. (optional)" : "Receipt / ref no. (optional)") : !needsRef ? "Receipt no." : r.mode === "cheque" ? "Cheque no." : "UTR / UPI Ref"} name={`${idPrefix}-ref-${i}`}
                  value={r.reference} maxLength={80} onChange={(e) => set(r.key, { reference: e.target.value })} />
              </div>
              {r.manual && (
                <div className="mt-2">
                  <Field label={r.mode === "cash" ? "Note (optional — e.g. who received the cash)" : "Why no screenshot? *"} name={`${idPrefix}-note-${i}`}
                    value={r.note ?? ""} maxLength={500} onChange={(e) => set(r.key, { note: e.target.value })} />
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** v2.43: the Boss says which payment this is (advance / 2nd / final). */
const CHECKPOINT_CHOICES = [{ value: "advance", label: "Advance" }, { value: "second", label: "2nd payment (50%)" }, { value: "final", label: "Final payment" }];

function AddPayment({ orderId, balance, choose, onClose, onSaved, manual = false }: {
  orderId: number; balance: string | number | null; choose: string | null; onClose: () => void; onSaved: (s: PaymentSummary) => void;
  manual?: boolean; // v2.115: start with a cash / no-screenshot row
}) {
  const [rows, setRows] = useState<PayRow[]>(() => (manual ? [manualRow()] : []));
  const [cp, setCp] = useState(choose && ["advance", "second", "final"].includes(choose) ? choose : "advance");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedSome, setSavedSome] = useState<PaymentSummary | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    const { failed, summary } = await saveRows(orderId, rows, { note: note.trim() || undefined, checkpoint: choose !== null ? cp : undefined });
    setBusy(false);
    if (!failed.length && summary) { onSaved(summary); return; }
    if (summary) setSavedSome(summary);
    setRows(failed);
    setError(`${rows.length - failed.length} saved, ${failed.length} not saved — fix or remove the ones marked in red.`);
  }

  const total = rowsTotal(rows);
  const bal = balance === null || balance === undefined ? null : Number(balance);
  return (
    <Modal open onClose={() => (savedSome ? onSaved(savedSome) : onClose())} title="Add payment(s)"
      footer={<>
        <Button variant="ghost" onClick={() => (savedSome ? onSaved(savedSome) : onClose())}>{savedSome ? "Close" : "Cancel"}</Button>
        <Button onClick={() => void save()} loading={busy} disabled={!rowsReady(rows)}>
          {rows.length > 1 ? `Save ${rows.length} payments` : "Save proof"}
        </Button>
      </>}>
      {bal !== null && (bal < 0
        ? <p className="mb-3 text-sm text-slate-600">Already received <b>{rupee(String(-bal))}</b> more than the order amount.</p>
        : <p className="mb-3 text-sm text-slate-600">Balance on this order: <b>{rupee(String(bal))}</b> <span className="text-xs text-slate-400">(a bigger amount is allowed)</span></p>)}
      {choose !== null && (
        <div className="mb-3"><SelectField label={rows.length > 1 ? "These payments are" : "This payment is"} name="pay-cp" value={cp} onChange={setCp} options={CHECKPOINT_CHOICES} /></div>
      )}
      <MultiPaymentFields rows={rows} onChange={setRows} idPrefix="pay" />
      {rows.length > 0 && (
        <p className={cx("mt-3 text-right text-sm", bal !== null && bal >= 0 && total > bal + 0.5 ? "font-medium text-amber-700" : "text-slate-700")}>
          Total <b>{rupee(String(total))}</b>{bal !== null && bal >= 0 ? <> of {rupee(String(bal))} balance{total > bal + 0.5 ? " — more than the balance" : ""}</> : null}
        </p>
      )}
      <div className="mt-3">
        <TextAreaField label="Note (optional — goes on every payment)" name="pay-note" value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000} />
      </div>
      <p className="mt-2 text-xs text-slate-500">
        Each screenshot is saved as its own payment with its own UTR / reference number. UPI and bank payments are confirmed
        automatically when the bank statement is uploaded; cheques, cash and proofs without a reference number are checked by
        the Boss or Accounts. A wrong entry can be fixed with Edit, or removed with Delete (a reason is recorded on the order timeline).
      </p>
      {error && <div className="mt-3"><Alert tone={savedSome ? "amber" : "red"}>{error}</Alert></div>}
    </Modal>
  );
}


/** v2.27 (temporary): record a payment with no proof so a stuck order can move on. */
function NoProofPayment({ orderId, balance, choose, onClose, onSaved }: {
  orderId: number; balance: string | null; choose: string | null; onClose: () => void; onSaved: () => void;
}) {
  const [cp, setCp] = useState(choose && ["advance", "second", "final"].includes(choose) ? choose : "advance");
  const [amount, setAmount] = useState(balance && Number(balance) > 0 ? String(Number(balance)) : "");
  const [mode, setMode] = useState("cash");
  const [paidOn, setPaidOn] = useState(todayISO());
  const [reference, setReference] = useState("");
  const [reason, setReason] = useState("");
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await ordersService.addPaymentNoProof(orderId, { amount, mode, paid_on: paidOn, reference: reference.trim(), reason: reason.trim(), checkpoint: choose !== null ? cp : undefined });
      onSaved();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <Modal open title="Record payment without proof" onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button variant="danger" loading={busy} disabled={!sure || !amount || reason.trim().length < 3} onClick={() => void save()}>Pass without proof</Button></>}>
      <div className="space-y-4">
        <Alert tone="amber">
          This payment has <b>no proof</b> and is counted as verified straight away so the order can move on.
          It stays marked &quot;No proof&quot; on the order and in the history with your name.
        </Alert>
        {error && <Alert>{error}</Alert>}
        {choose !== null && <SelectField label="This payment is" name="np-cp" value={cp} onChange={setCp} options={CHECKPOINT_CHOICES} />}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Amount received (₹)" name="np-amount" type="number" min={1} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} voice={false} />
          <Field label="Date paid" name="np-date" type="date" max={todayISO()} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} voice={false} />
          <SelectField label="Paid by" name="np-mode" value={mode} onChange={setMode} options={PAYMENT_MODES.map(([k, l]) => ({ value: k, label: l }))} />
          <Field label="Reference (optional)" name="np-ref" value={reference} onChange={(e) => setReference(e.target.value)} voice={false} />
        </div>
        <TextAreaField label="Why is there no proof? *" name="np-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)}
          placeholder="e.g. Old order, proof not available" maxLength={500} />
        <label className="flex items-start gap-2 text-sm text-slate-700">
          <input type="checkbox" className="mt-0.5" checked={sure} onChange={(e) => setSure(e.target.checked)} />
          I confirm this money was received. I am responsible for passing it without proof.
        </label>
      </div>
    </Modal>
  );
}


/** v2.115 (Boss, 1 Jan 2027): link the client's orders in the ledger — one paid less, another more. Their payments are
 * then checked together, so every linked order can move through all the stages. */
function LinkOrders({ orderId, onClose, onSaved }: { orderId: number; onClose: () => void; onSaved: (s: PaymentSummary) => void }) {
  const [list, setList] = useState<LinkCandidate[] | null>(null);
  const [pick, setPick] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    ordersService.paymentLinkCandidates(orderId).then((r) => setList(r.orders)).catch((e) => setError(errorMessage(e)));
  }, [orderId]);
  const free = (list ?? []).filter((x) => !x.linked);
  return (
    <Modal open onClose={onClose} title="Link with the client's other orders"
      footer={<>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!pick.length} onClick={async () => {
          setBusy(true); setError(null);
          try { onSaved(await ordersService.linkPayments(orderId, pick)); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
        }}>Link {pick.length ? `${pick.length} order${pick.length > 1 ? "s" : ""}` : ""}</Button>
      </>}>
      <p className="mb-3 text-sm text-slate-600">
        Linked orders&apos; payments are checked <b>together</b>: if together they are fully paid, every linked order can move
        on (2nd payment, final payment before dispatch). Extra paid on one order also covers another&apos;s advance / 2nd payment.
        Each order keeps its own amount, payments and bill.
      </p>
      {list === null && !error && <p className="text-sm text-slate-500">Loading…</p>}
      {list !== null && !free.length && <p className="text-sm text-slate-500">No other orders for this client (same phone number or GSTIN).</p>}
      <ul className="max-h-[50vh] divide-y divide-slate-100 overflow-auto">
        {free.map((x) => (
          <li key={x.id} className="py-2">
            <label className="flex cursor-pointer items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={pick.includes(x.id)}
                onChange={(e) => setPick((p) => (e.target.checked ? [...p, x.id] : p.filter((i) => i !== x.id)))} />
              <span className="min-w-0 flex-1">
                <b>{x.order_code}</b> · {x.customer_name} <span className="text-xs text-slate-500">· {x.stage_label}</span>
                <span className="block text-xs text-slate-600">
                  {rupee(x.received)} paid of {rupee(x.amount_total)}
                  {x.amount_total !== null && Number(x.received) > Number(x.amount_total) ? ` — ${rupee(String(Number(x.received) - Number(x.amount_total)))} extra` : ""}
                  {x.other_group ? " · already linked with other orders (they join too)" : ""}
                </span>
              </span>
            </label>
          </li>
        ))}
      </ul>
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
    </Modal>
  );
}
