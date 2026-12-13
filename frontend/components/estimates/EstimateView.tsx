"use client";

import { ArrowLeft, CheckCircle2, Download, FileText, Pencil, Send, Share2, ShoppingCart, Trash2, XCircle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ProductList, rupees } from "@/components/orders/ProductItems";
import { Alert, Badge, Button, Card, Modal, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { ESTIMATE_TONES, estimatesService, type Estimate } from "@/services/estimates";

export function EstimateView({ id, base }: { id: number; base: string }) {
  const router = useRouter();
  const [e, setE] = useState<Estimate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [confirm, setConfirm] = useState<"" | "convert" | "delete">("");
  const [canShare, setCanShare] = useState(false);

  const load = useCallback(() => {
    estimatesService.get(id).then(setE).catch((err) => setError(errorMessage(err)));
  }, [id]);
  useEffect(load, [load]);
  useEffect(() => {
    try {
      const probe = new File([new Blob(["x"], { type: "application/pdf" })], "x.pdf", { type: "application/pdf" });
      setCanShare(typeof navigator !== "undefined" && !!navigator.canShare && navigator.canShare({ files: [probe] }));
    } catch {
      setCanShare(false);
    }
  }, []);

  async function run(key: string, fn: () => Promise<unknown>) {
    setBusy(key);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy("");
    }
  }

  const status = (s: "draft" | "sent" | "accepted" | "rejected", why?: string) =>
    run(s, async () => setE(await estimatesService.setStatus(id, s, why)));

  async function share() {
    if (!e) return;
    await run("share", async () => {
      const res = await fetch(estimatesService.pdfUrl(id), { credentials: "same-origin" });
      if (!res.ok) throw new Error("Could not make the PDF.");
      const blob = await res.blob();
      const file = new File([blob], `${e.estimate_code}.pdf`, { type: "application/pdf" });
      try {
        await navigator.share({ files: [file], title: `Estimate ${e.estimate_code}`, text: `Estimate ${e.estimate_code} from Yes Print` });
      } catch (err) {
        if ((err as Error).name === "AbortError") return; // closed the share sheet
        throw err;
      }
      if (e.status === "draft" && e.can.edit) setE(await estimatesService.setStatus(id, "sent"));
    });
  }

  if (error && !e) return <Alert>{error}</Alert>;
  if (!e) return <Spinner />;

  const open = e.status === "draft" || e.status === "sent" || e.status === "expired";

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <Link href={`${base}/estimates`} className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-700">
            <ArrowLeft className="h-4 w-4" aria-hidden /> Estimates
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-mono text-xl font-semibold text-slate-900">{e.estimate_code}</h1>
            <Badge tone={ESTIMATE_TONES[e.status]}>{e.status_label}</Badge>
          </div>
          <p className="mt-1 text-lg font-semibold text-slate-800">
            {e.customer_name}
            {e.customer_company && <span className="font-normal text-slate-500"> · {e.customer_company}</span>}
          </p>
          <p className="text-sm text-slate-500">
            {formatDate(e.estimate_date)} · valid until <b className="text-slate-700">{formatDate(e.valid_until)}</b>
            {e.salesperson && <> · by {e.salesperson.full_name}</>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a href={estimatesService.pdfUrl(id)} download>
            <Button type="button"><Download className="mr-1 h-4 w-4" aria-hidden /> Download PDF</Button>
          </a>
          {canShare && (
            <Button type="button" variant="secondary" loading={busy === "share"} onClick={share}>
              <Share2 className="mr-1 h-4 w-4" aria-hidden /> Share (WhatsApp…)
            </Button>
          )}
          <a href={estimatesService.pdfUrl(id, false)} target="_blank" rel="noreferrer">
            <Button type="button" variant="ghost"><FileText className="mr-1 h-4 w-4" aria-hidden /> View</Button>
          </a>
        </div>
      </div>

      {error && <Alert>{error}</Alert>}

      {e.order_id ? (
        <Alert tone="green">
          Made into sales order{" "}
          <Link href={`${base}/orders/${e.order_id}`} className="font-mono font-semibold underline">{e.order_code}</Link>
          {e.converted_at && <> on {formatDateTime(e.converted_at)}</>}.
        </Alert>
      ) : e.status === "expired" ? (
        <Alert tone="amber">This estimate's validity is over. Edit it to give a new date, or mark what the customer decided.</Alert>
      ) : e.status === "rejected" && e.reject_reason ? (
        <Alert tone="red">Customer said no: {e.reject_reason}</Alert>
      ) : null}

      {e.can.edit && (
        <Card className="flex flex-wrap items-center gap-2 p-4">
          <span className="mr-1 text-sm font-medium text-slate-700">Customer's answer:</span>
          {open && e.status !== "sent" && (
            <Button type="button" variant="secondary" loading={busy === "sent"} onClick={() => status("sent")}>
              <Send className="mr-1 h-4 w-4" aria-hidden /> Mark as sent
            </Button>
          )}
          {e.status !== "accepted" && (
            <Button type="button" variant="secondary" loading={busy === "accepted"} onClick={() => status("accepted")}>
              <CheckCircle2 className="mr-1 h-4 w-4 text-green-600" aria-hidden /> Accepted
            </Button>
          )}
          {e.status !== "rejected" && (
            <Button type="button" variant="secondary" onClick={() => { setReason(""); setRejecting(true); }}>
              <XCircle className="mr-1 h-4 w-4 text-red-600" aria-hidden /> Rejected
            </Button>
          )}
          {(e.status === "accepted" || e.status === "rejected") && (
            <Button type="button" variant="ghost" loading={busy === "draft"} onClick={() => status(e.sent_at ? "sent" : "draft")}>
              Undo
            </Button>
          )}
          <span className="flex-1" />
          {e.can.convert && (
            <Button type="button" onClick={() => setConfirm("convert")}>
              <ShoppingCart className="mr-1 h-4 w-4" aria-hidden /> Make sales order
            </Button>
          )}
        </Card>
      )}

      <div className="grid gap-5 lg:grid-cols-[1fr_20rem]">
        <div className="space-y-5">
          <Card className="p-5">
            <h2 className="mb-3 text-base font-semibold text-slate-900">Products ({e.items.length})</h2>
            <ProductList items={e.items} />
            <div className="ml-auto mt-3 max-w-xs space-y-0.5 text-sm">
              <div className="flex justify-between"><span className="text-slate-500">Subtotal{e.tax_mode ? " (before GST)" : ""}</span><span className="tabular-nums">{rupees(e.subtotal)}</span></div>
              {Number(e.discount) > 0 && (
                <div className="flex justify-between"><span className="text-slate-500">Discount</span><span className="tabular-nums">- {rupees(e.discount)}</span></div>
              )}
              {/* v2.55: GST like a bill — CGST + SGST in Punjab, IGST outside */}
              {e.tax_mode && Number(e.discount) > 0 && e.taxable_total != null && (
                <div className="flex justify-between"><span className="text-slate-500">Taxable value</span><span className="tabular-nums">{rupees(e.taxable_total)}</span></div>
              )}
              {e.gst_split?.rates.filter((r) => Number(r.gst) > 0).map((r) => e.gst_split!.intra ? (
                <div key={r.rate} className="text-slate-600">
                  <div className="flex justify-between"><span>CGST @ {Number(r.rate) / 2}%</span><span className="tabular-nums">{rupees(r.cgst)}</span></div>
                  <div className="flex justify-between"><span>SGST @ {Number(r.rate) / 2}%</span><span className="tabular-nums">{rupees(r.sgst)}</span></div>
                </div>
              ) : (
                <div key={r.rate} className="flex justify-between text-slate-600"><span>IGST @ {Number(r.rate)}%</span><span className="tabular-nums">{rupees(r.igst)}</span></div>
              ))}
              {!e.tax_mode && (
                <p className="text-xs text-slate-500">Older estimate — no GST.</p>
              )}
              <div className="flex justify-between border-t border-slate-200 pt-1 text-base font-semibold"><span>Total</span><span className="tabular-nums">{rupees(e.total)}</span></div>
              <p className="text-right text-xs text-slate-400">{e.tax_mode ? (e.tax_mode === "inclusive" ? "Prices included GST" : "GST added on top") : "No GST"}</p>
            </div>
          </Card>
          {(e.terms || e.notes) && (
            <Card className="space-y-3 p-5 text-sm">
              {e.notes && <div><h3 className="font-semibold text-slate-900">Notes</h3><p className="whitespace-pre-line text-slate-700">{e.notes}</p></div>}
              {e.terms && <div><h3 className="font-semibold text-slate-900">Terms & conditions</h3><p className="whitespace-pre-line text-slate-700">{e.terms}</p></div>}
            </Card>
          )}
        </div>
        <div className="space-y-5">
          <Card className="space-y-1 p-5 text-sm">
            <h2 className="mb-2 text-base font-semibold text-slate-900">Customer</h2>
            <p className="font-medium text-slate-900">{e.customer_name}</p>
            {e.customer_company && <p>{e.customer_company}</p>}
            <p><a href={`tel:${e.customer_phone}`} className="text-navy-700 underline">{e.customer_phone}</a></p>
            {e.customer_email && <p>{e.customer_email}</p>}
            {e.address && <p className="whitespace-pre-line text-slate-600">{e.address}</p>}
            {(e.city || e.state) && <p className="text-slate-600">{[e.city, e.state].filter(Boolean).join(", ")}</p>}
          </Card>
          <Card className="space-y-1 p-5 text-sm text-slate-600">
            <p>Made by {e.created_by?.full_name ?? "—"} · {formatDateTime(e.created_at)}</p>
            {e.sent_at && <p>Sent {formatDateTime(e.sent_at)}</p>}
            {e.decided_at && <p>{e.status === "rejected" ? "Rejected" : "Accepted"} {formatDateTime(e.decided_at)}</p>}
          </Card>
          {e.can.edit && (
            <div className="flex gap-2">
              <Link href={`${base}/estimates/${id}/edit`} className="flex-1">
                <Button type="button" variant="secondary" className="w-full"><Pencil className="mr-1 h-4 w-4" aria-hidden /> Edit</Button>
              </Link>
              {e.can.delete && (
                <Button type="button" variant="ghost" onClick={() => setConfirm("delete")}>
                  <Trash2 className="mr-1 h-4 w-4 text-red-600" aria-hidden /> Delete
                </Button>
              )}
            </div>
          )}
        </div>
      </div>

      <Modal open={rejecting} title="Customer said no" onClose={() => setRejecting(false)}
        footer={<>
          <Button variant="ghost" onClick={() => setRejecting(false)}>Cancel</Button>
          <Button variant="danger" loading={busy === "rejected"} disabled={reason.trim().length < 2}
            onClick={async () => { await status("rejected", reason.trim()); setRejecting(false); }}>Mark rejected</Button>
        </>}>
        <TextAreaField label="Why? *" name="est-reason" value={reason} onChange={(ev) => setReason(ev.target.value)} rows={3}
          maxLength={1000} placeholder="e.g. Price too high, went with another printer, order postponed" />
      </Modal>

      <Modal open={confirm === "convert"} title="Make a sales order from this estimate?" onClose={() => setConfirm("")}
        footer={<>
          <Button variant="ghost" onClick={() => setConfirm("")}>Cancel</Button>
          <Button loading={busy === "convert"} onClick={() => run("convert", async () => {
            const r = await estimatesService.convert(id);
            router.push(`${base}/orders/${r.order_id}`);
          })}>Make sales order</Button>
        </>}>
        <p className="text-sm text-slate-700">
          A draft sales order is made with this customer and all {e.items.length} product{e.items.length === 1 ? "" : "s"} (total{" "}
          {rupees(e.total)}). Then add the delivery date and design details, attach the advance payment proof and submit it as usual.
          The estimate is marked Accepted.
        </p>
      </Modal>

      <Modal open={confirm === "delete"} title="Delete this estimate?" onClose={() => setConfirm("")}
        footer={<>
          <Button variant="ghost" onClick={() => setConfirm("")}>Cancel</Button>
          <Button variant="danger" loading={busy === "delete"} onClick={() => run("delete", async () => {
            await estimatesService.remove(id);
            router.push(`${base}/estimates`);
          })}>Delete</Button>
        </>}>
        <p className="text-sm text-slate-700">{e.estimate_code} for {e.customer_name} will be removed. This can't be undone.</p>
      </Modal>
    </div>
  );
}
