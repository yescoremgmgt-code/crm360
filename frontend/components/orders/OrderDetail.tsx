"use client";

import { ArrowLeft, Ban, BookOpen, CheckCircle2, FastForward, MessageCircle, Repeat, PauseCircle, PlayCircle, Download, Eye, FileUp, Pencil, ReceiptText, Send, Trash2, XCircle } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { formatSize } from "@/components/AttachmentsSection";
import { DateTimeInput } from "@/components/orders/DateTimeInput";
import { OrderPdfButtons } from "@/components/orders/OrderPdfButtons";
import { ProductList } from "@/components/orders/ProductItems";
import { formatQty, OrderStatusBadge, PriorityTag, StageTracker } from "@/components/orders/OrderBits";
import { Alert, Avatar, Badge, Button, Card, cx, Modal, SelectField, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import {
  DELIVERY_CHARGES,
  fileOptionLabels,
  ordersService,
  rupee,
  type Order,
  type OrderEvent,
  type OrderFile,
  type OrderMeta,
  type InactiveInfo,
  type StageOptions,
} from "@/services/orders";

// v2.119 (Boss, 2 Jan 2027 — the CRM was getting heavy on phones): the big sections of the order page are loaded only when
// the page shows them, instead of all at once with the page.
function SectionLoading() {
  return <div className="my-4 flex h-24 items-center justify-center rounded-xl bg-white text-sm text-slate-400 ring-1 ring-slate-200">Loading…</div>;
}
const DesignPanel = dynamic(() => import("@/components/orders/DesignPanel").then((m) => m.DesignPanel), { loading: SectionLoading });
const PaymentsPanel = dynamic(() => import("@/components/orders/PaymentsPanel").then((m) => m.PaymentsPanel), { loading: SectionLoading });
const ProductionPanel = dynamic(() => import("@/components/orders/ProductionPanel").then((m) => m.ProductionPanel), { loading: SectionLoading });
const FulfilmentPanel = dynamic(() => import("@/components/orders/FulfilmentPanel").then((m) => m.FulfilmentPanel), { loading: SectionLoading });

const FILE_LABELS: Record<string, string> = {
  order: "Order document",
  customer_matter: "Customer matter",
  payment: "Payment proof",
  design_proof: "Design proof",
  bill: "Bill",
  challan: "Vendor challan",
  dispatch: "Dispatch document",
  other: "Other",
};

const DESIGN_LABELS: Record<string, string> = {
  new_design: "New design",
  customer_artwork: "Customer gives artwork",
  repeat_order: "Repeat order",
};

export function OrderDetail({ orderId, base }: { orderId: number; base: "/admin/orders" | "/employee/orders" }) {
  const [order, setOrder] = useState<Order | null>(null);
  const [meta, setMeta] = useState<OrderMeta | null>(null);
  const [events, setEvents] = useState<OrderEvent[]>([]);
  const [files, setFiles] = useState<OrderFile[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"" | "approve" | "reject" | "cancel" | "salesperson" | "assigndate" | "setstage" | "askmodify" | "rejectmodify" | "inactive" | "active" | "responded">("");

  const load = useCallback(async () => {
    try {
      const [o, ev, fl] = await Promise.all([
        ordersService.get(orderId),
        ordersService.events(orderId),
        ordersService.files(orderId),
      ]);
      setOrder(o);
      setEvents(ev);
      setFiles(fl);
    } catch (e) {
      setError(errorMessage(e));
    }
  }, [orderId]);

  useEffect(() => {
    void load();
    ordersService.meta().then(setMeta).catch(() => undefined);
    // From the new-order form: saved as a draft, but the payment proof or submit failed.
    const msg = new URLSearchParams(window.location.search).get("error");
    if (msg) setError(`Saved as a draft. ${msg}`);
  }, [load]);

  async function act(fn: () => Promise<Order>) {
    setError(null);
    try {
      setOrder(await fn());
      setDialog("");
      const [ev, fl] = await Promise.all([ordersService.events(orderId), ordersService.files(orderId)]);
      setEvents(ev);
      setFiles(fl);
    } catch (e) {
      setError(errorMessage(e));
      throw e;
    }
  }

  if (!order) return error ? <Alert>{error}</Alert> : <Spinner />;
  const o = order;

  return (
    <>
      <Link href={base} className="mb-3 inline-flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-800">
        <ArrowLeft className="h-4 w-4" aria-hidden /> Sales orders
      </Link>

      <Card className="mb-3 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-mono text-xl font-bold text-slate-900">{o.order_code}</h1>
              <OrderStatusBadge order={o} />
              <PriorityTag priority={o.priority} />
              {o.was_modified && <Badge tone="amber">Modified</Badge>}
              {o.is_old && (
                <Badge tone="slate">
                  Old order{o.old_order_no ? ` · no. ${o.old_order_no}` : ""}{o.old_order_date ? ` · ${formatDate(o.old_order_date)}` : ""}
                </Badge>
              )}
              {o.is_old && !o.customer_phone && <Badge tone="amber">Phone needed</Badge>}
            </div>
            <p className="mt-1 text-lg font-semibold text-slate-800">
              {o.customer_name}
              {o.customer_company && <span className="font-normal text-slate-500"> · {o.customer_company}</span>}
            </p>
            <p className="text-sm text-slate-500">
              {o.product} · {formatQty(o.quantity, o.unit)}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {o.can.edit && (
              <Link href={`${base}/${o.id}/edit`} className={btnSecondary}>
                <Pencil className="h-4 w-4" aria-hidden /> Edit
              </Link>
            )}
            {o.can.submit && (
              <Button onClick={() => act(() => ordersService.submit(o.id)).catch(() => undefined)}>
                <Send className="h-4 w-4" aria-hidden /> {o.stage_status === "returned" ? "Resubmit" : "Submit for approval"}
              </Button>
            )}
            {o.can.modify && (
              <Link href={`${base}/${o.id}/modify`} className={btnSecondary}>
                <Pencil className="h-4 w-4" aria-hidden /> {o.can.modify_review ? "Edit order (Sales review)" : o.can.modify_by_request ? "Edit order (allowed)" : o.can.modify_free ? "Modify (1 free change)" : "Modify"}
              </Link>
            )}
            {o.can.request_modify && (
              <Button variant="secondary" onClick={() => setDialog("askmodify")}>
                <Pencil className="h-4 w-4" aria-hidden /> Modify
              </Button>
            )}
            {o.can.reject && (
              <Button variant="secondary" onClick={() => setDialog("reject")}>
                <XCircle className="h-4 w-4 text-red-600" aria-hidden /> Reject
              </Button>
            )}
            {o.can.approve && (
              <Button onClick={() => setDialog("approve")}>
                <CheckCircle2 className="h-4 w-4" aria-hidden /> {o.can.reject ? "Approve & assign designer" : "Assign designer"}
              </Button>
            )}
            {o.can.pdf && <OrderPdfButtons orderId={o.id} code={o.order_code} className={btnSecondary} />}
            {o.bill ? (
              <Link href={`${base.replace(/\/orders$/, "")}/bills/${o.bill.id}`} className={btnSecondary}
                title="The bill is a separate record; it can differ from the order amount.">
                <ReceiptText className="h-4 w-4" aria-hidden /> Bill {o.bill.invoice_no} · ₹{Number(o.bill.grand_total).toLocaleString("en-IN")}
              </Link>
            ) : o.can.make_bill && (o.amount_total != null && (o.can.bill_any_time || Number(o.paid_received ?? 0) >= Number(o.amount_total)) ? (
              <Link href={`${base.replace(/\/orders$/, "")}/bills/new?order=${o.id}`} className={btnSecondary}>
                <ReceiptText className="h-4 w-4" aria-hidden /> Make bill
              </Link>
            ) : (
              <span
                className={cx(btnSecondary, "cursor-not-allowed opacity-50")}
                title={o.amount_total == null ? "The order has no amount yet."
                  : `The bill can be made once the final payment is entered. Still due: ₹${(Number(o.amount_total) - Number(o.paid_received ?? 0)).toLocaleString("en-IN")}.`}
                aria-disabled
              >
                <ReceiptText className="h-4 w-4" aria-hidden /> Make bill · after the final payment is entered
              </span>
            ))}
            {/* v2.54: Repeat Order (client details carried over) and the client's ledger */}
            {o.can.repeat && (
              <Link href={`${base}/new?repeat=${o.id}`} className={btnSecondary}>
                <Repeat className="h-4 w-4" aria-hidden /> Repeat order
              </Link>
            )}
            {o.can.ledger && o.customer_phone && (
              <Link href={`${base.replace(/\/orders$/, "")}/ledger?phone=${encodeURIComponent(o.customer_phone)}`} className={btnSecondary}>
                <BookOpen className="h-4 w-4" aria-hidden /> Ledger
              </Link>
            )}
            {o.can.set_stage && (
              <Button variant="secondary" onClick={() => setDialog("setstage")}>
                <FastForward className="h-4 w-4" aria-hidden /> Set stage
              </Button>
            )}
            {o.can.cancel && (
              <Button variant="ghost" onClick={() => setDialog("cancel")}>
                <Ban className="h-4 w-4" aria-hidden /> Cancel order
              </Button>
            )}
          </div>
        </div>
        {o.order_type === "digital" ? (
          <p className="mt-4 border-t border-slate-100 pt-3 text-sm text-slate-600">
            <b>Digital Marketing order</b> (YCE Network) — no printing stages. It is completed once it has a bill and the
            verified payments cover the amount.
          </p>
        ) : (
          <div className="mt-3 border-t border-slate-100 pt-3">
            <StageTracker stage={o.stage} />
          </div>
        )}
        {o.repeat_of && (
          <p className="mt-2 text-sm text-slate-600">
            Repeat of <Link className="font-medium text-navy-700 underline" href={`${base}/${o.repeat_of.id}`}>{o.repeat_of.order_code}</Link>
          </p>
        )}
      </Card>

      {error && <div className="mb-4"><Alert>{error}</Alert></div>}

      {/* v2.108: product-wise work — main order and its parts */}
      {o.parts_info?.is_part && <PartsBox info={o.parts_info} current={o.id} base={base} />}

      {/* v2.51: inactive in design (client not responding) */}
      {o.inactive_info && (o.inactive_info.inactive || o.inactive_info.can_mark || o.inactive_info.can_respond) && (
        <InactiveBox info={o.inactive_info} onMark={() => setDialog("inactive")} onActivate={() => setDialog("active")}
          onResponded={() => setDialog("responded")} />
      )}
      {dialog === "inactive" && (
        <TextDialog title={`Mark ${o.order_code} inactive`} label="Reason *" min={3}
          hint="It moves to the designer's Inactive tab on the Designers board. The designer and the salesperson are told."
          button="Mark inactive" onClose={() => setDialog("")}
          onSave={(t) => act(() => ordersService.markInactive(o.id, t))} />
      )}
      {dialog === "active" && (
        <TextDialog title={`Make ${o.order_code} active again`} label="Remark (optional)" min={0}
          hint="It goes back to the Active tab and the 5-working-day count starts again."
          button="Make active" onClose={() => setDialog("")}
          onSave={(t) => act(() => ordersService.markActive(o.id, t))} />
      )}
      {dialog === "responded" && (
        <TextDialog title="Client responded" label="What did the client say? (optional)" min={0}
          hint="Use this when the client replied on WhatsApp or phone. The 5-working-day count starts again."
          button="Save" onClose={() => setDialog("")}
          onSave={(t) => act(() => ordersService.clientResponded(o.id, t))} />
      )}

      {/* v2.45: the salesperson's modify request */}
      {(o.sp_modify_state === "pending" || o.can.decide_modify) && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="text-sm text-amber-900">
              <b>{o.salesperson.full_name} asked to modify this order</b>{o.sp_modify_at && <> · {formatDateTime(o.sp_modify_at)}</>}
              <div className="mt-0.5">Reason: {o.sp_modify_reason}</div>
              {!o.can.decide_modify && <div className="mt-1 text-xs text-amber-700">Waiting for the Boss, Satish Sir or Lalan Sir.</div>}
            </div>
            {o.can.decide_modify && (
              <div className="flex gap-2">
                <Button variant="secondary" onClick={() => setDialog("rejectmodify")}><XCircle className="h-4 w-4 text-red-600" aria-hidden /> Reject</Button>
                <Button onClick={() => act(() => ordersService.modifyDecision(o.id, true)).catch(() => undefined)}>
                  <CheckCircle2 className="h-4 w-4" aria-hidden /> Allow
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
      {o.can.modify_by_request && (
        <div className="mb-4"><Alert tone="amber">You are allowed to modify this order today (one save). Click <b>Edit order (allowed)</b>.</Alert></div>
      )}
      {dialog === "askmodify" && (
        <TextDialog title={`Ask to modify ${o.order_code}`} label="Why does the order need to be changed? * (at least 10 characters)" min={10}
          hint="You have already used your one change without approval on this order. The Boss, Satish Sir and Lalan Sir are notified; you can edit once one of them allows it."
          button="Send request" onClose={() => setDialog("")}
          onSave={(t) => act(() => ordersService.modifyRequest(o.id, t))} />
      )}
      {dialog === "rejectmodify" && (
        <TextDialog title="Reject the modify request" label="Reply to the salesperson (optional)" min={0}
          button="Reject" onClose={() => setDialog("")}
          onSave={(t) => act(() => ordersService.modifyDecision(o.id, false, t))} />
      )}

      {o.stage_status === "returned" && o.review_remarks && (
        <div className="mb-4">
          <Alert>
            <b>Returned by {o.reviewed_by?.full_name}:</b> {o.review_remarks}
          </Alert>
        </div>
      )}
      {o.stage === "cancelled" && (
        <div className="mb-4"><Alert>Cancelled {formatDateTime(o.cancelled_at)} — {o.cancel_reason}</Alert></div>
      )}

      {/* v2.59: compact view — the main details on one screen, the long parts in tabs */}
      <div className="mb-4 grid gap-3 lg:grid-cols-3">
        <Card className="p-4">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Client</h2>
          <dl className="space-y-1 text-sm">
            <Mini k="Party" v={<b className="text-slate-900">{o.customer_name}{o.customer_company ? ` · ${o.customer_company}` : ""}</b>} />
            <Mini k="Phone" v={o.customer_phone ? <a href={`tel:${o.customer_phone}`} className="text-navy-700 underline">{o.customer_phone}</a> : null} />
            <Mini k="Alt. phone" v={o.customer_alt_phone} />
            <Mini k="Email" v={o.customer_email} />
            <Mini k="GSTIN" v={o.gstin} />
            <Mini k="Address" v={o.billing_address || o.shipping_address} clamp />
            <Mini k="City" v={[o.city, o.state, o.pincode].filter(Boolean).join(", ") || null} />
          </dl>
        </Card>
        <Card className="p-4">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            {o.order_type === "digital" ? "Services" : (o.items?.length ?? 0) > 1 ? `Products (${o.items!.length})` : "Product"}
          </h2>
          <ul className="mb-2 space-y-1 text-sm">
            {(o.items && o.items.length ? o.items : [{ product: o.product, quantity: o.quantity, unit: o.unit, amount: o.amount_total, product_details: o.product_details } as unknown as NonNullable<Order["items"]>[number]]).map((it, i) => (
              <li key={i} className="flex items-baseline justify-between gap-2">
                <span className="min-w-0">
                  <span className="font-medium text-slate-900">{it.product}</span>
                  {o.order_type !== "digital" && <span className="text-slate-500"> · {formatQty(it.quantity, it.unit)}</span>}
                  {it.product_details && <span className="block truncate text-xs text-slate-500" title={it.product_details}>{it.product_details}</span>}
                </span>
                {it.amount != null && <span className="shrink-0 tabular-nums text-slate-700">₹{Number(it.amount).toLocaleString("en-IN")}</span>}
              </li>
            ))}
          </ul>
          <dl className="space-y-1 border-t border-slate-100 pt-2 text-sm">
            <Mini k="Order date" v={o.order_date ? formatDate(o.order_date) : null} />
            {o.order_type !== "digital" && <Mini k="Design" v={DESIGN_LABELS[o.design_type]} />}
            <Mini k="Delivery" v={[o.delivery_date ? formatDate(o.delivery_date) : null, o.delivery_mode].filter(Boolean).join(" · ") || null} />
            <Mini k="Instructions" v={o.special_instructions || o.design_requirements} clamp />
          </dl>
        </Card>
        <Card className="p-4">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Money & people</h2>
          <dl className="space-y-1 text-sm">
            <Mini k="Order amount" v={o.amount_total != null ? <b className="text-slate-900">₹{Number(o.amount_total).toLocaleString("en-IN")}</b> : null} />
            <Mini k="GST" v={o.tax_mode ? `${o.tax_mode === "inclusive" ? "Inclusive" : "Exclusive"}${o.gst_total != null ? ` · ₹${Number(o.gst_total).toLocaleString("en-IN")}` : ""}` : null} />
            {/* v2.73: the same numbers as the Payments tab */}
            <Mini k="Received" v={o.paid_received != null ? <>₹{Number(o.paid_received).toLocaleString("en-IN")}
              <span className="text-xs text-slate-500"> · verified ₹{Number(o.paid_verified ?? 0).toLocaleString("en-IN")}</span></> : null} />
            <Mini k="Balance" v={o.balance != null ? (Number(o.balance) > 0
              ? <span className="font-semibold text-amber-700">₹{Number(o.balance).toLocaleString("en-IN")} due</span>
              : <span className="font-semibold text-emerald-700">Paid in full</span>) : null} />
            {Number(o.paid_excess ?? 0) > 0 && <Mini k="Extra received" v={<span className="text-amber-700">₹{Number(o.paid_excess).toLocaleString("en-IN")}</span>} />}
            <Mini k="Salesperson" v={<>{o.salesperson.full_name}{o.can.change_salesperson && (
              <button type="button" onClick={() => setDialog("salesperson")} className="ml-1.5 text-xs text-navy-700 underline">change</button>)}</>} />
            <Mini k="Designer" v={o.designer ? <>{o.designer.full_name}<span className="text-xs text-slate-500"> · {formatDateTime(o.designer_assigned_at)}</span>
              {o.can.set_assign_date && <button type="button" onClick={() => setDialog("assigndate")} className="ml-1.5 text-xs text-navy-700 underline">change date</button>}</> : null} />
            <Mini k="Sales review" v={o.sales_reviewed_by ? `${o.sales_reviewed_by.full_name} · ${formatDateTime(o.sales_reviewed_at)}` : null} />
            {o.created_by.id !== o.salesperson.id && <Mini k="Entered by" v={o.created_by.full_name} />}
          </dl>
        </Card>
      </div>

      {/* v2.68: credit order box above the tabs, so it's visible whichever tab is open */}
      {(o.pay_later || o.can.set_pay_later) && <CreditOrderBox o={o} onSaved={(x) => setOrder(x)} />}

      <OrderTabs
        stage={o.stage}
        counts={{ files: files.length, timeline: events.length }}
        tabs={{
          design: o.order_type === "digital" ? null : (
            <DesignPanel
              order={o}
              meta={meta}
              onOrder={(next) => {
                setOrder(next);
                ordersService.events(orderId).then(setEvents).catch(() => undefined);
                ordersService.files(orderId).then(setFiles).catch(() => undefined);
              }}
            />
          ),
          payments: (
            <div className="space-y-4">
              {o.stage !== "sales" || o.stage_status !== "draft" || o.can.submit ? (
                <PaymentsPanel
                  order={o}
                  onChanged={() => {
                    ordersService.events(orderId).then(setEvents).catch(() => undefined);
                    ordersService.files(orderId).then(setFiles).catch(() => undefined);
                  }}
                />
              ) : <p className="text-sm text-slate-500">Payments are added when the order is submitted.</p>}
            </div>
          ),
          production: o.order_type === "digital" ? null : (
            <div className="space-y-4">
              {["sales", "management", "design", "designing", "sales_review"].includes(o.stage) && (
                <p className="text-sm text-slate-500">Plate, production, packaging and dispatch start after the sales review.</p>
              )}
              <ProductionPanel
                order={o}
                onOrder={(next) => {
                  setOrder(next);
                  ordersService.events(orderId).then(setEvents).catch(() => undefined);
                }}
              />
              <FulfilmentPanel
                order={o}
                onOrder={(next) => {
                  setOrder(next);
                  ordersService.events(orderId).then(setEvents).catch(() => undefined);
                }}
              />
            </div>
          ),
          details: (
            <div className="space-y-4">
          <Details title="Customer">
            <Row k="Name" v={o.customer_name} />
            <Row k="Company / clinic" v={o.customer_company} />
            <Row k="Phone" v={<a href={`tel:${o.customer_phone}`} className="text-navy-700 underline">{o.customer_phone}</a>} />
            <Row k="Alternate phone" v={o.customer_alt_phone} />
            <Row k="Email" v={o.customer_email} />
            <Row k="GSTIN" v={o.gstin} />
            <Row k="Billing address" v={o.billing_address} wide />
            <Row k="Shipping address" v={o.shipping_address || (o.billing_address ? "Same as billing" : null)} wide />
            <Row k="City / State / PIN" v={[o.city, o.state, o.pincode].filter(Boolean).join(", ") || null} />
          </Details>
          {o.items && (o.items.length > 1 || o.items.some((it) => it.line_total != null)) ? (
            <Card className="p-5">
              <h2 className="mb-3 text-base font-semibold text-slate-900">
                {o.items.length > 1 ? `Products (${o.items.length})` : "Product"}
                {o.tax_mode && <span className="ml-2 text-xs font-normal text-slate-500">· prices {o.tax_mode === "inclusive" ? "include GST" : "+ GST"}</span>}
              </h2>
              <ProductList items={o.items} />
            </Card>
          ) : (
          <Details title="Product & specifications">
            <Row k="Product" v={o.product} />
            <Row k="Quantity" v={formatQty(o.quantity, o.unit)} />
            <Row k="Details" v={o.product_details} wide />
            <Row k="Size" v={o.finished_size} />
            <Row k="Paper" v={[o.paper_type, o.gsm && `${o.gsm} GSM`, o.paper_size].filter(Boolean).join(" · ") || null} />
            <Row k="Printing" v={[o.printing_colours, o.printing_sides].filter(Boolean).join(" · ") || null} />
            <Row k="Lamination" v={o.lamination ? [o.lamination, o.lamination_sides].filter(Boolean).join(", ") : o.lamination} />
            <Row
              k="File cover options"
              v={fileOptionLabels(o.file_options).join(", ") || "None"}
            />
            <Row k="Other finishing" v={o.finishing} wide />
          </Details>
          )}
          <Details title="Design & delivery">
            <Row k="Order date" v={o.order_date ? formatDate(o.order_date) : null} />
            <Row k="Design" v={o.design_type === "new_design" ? null : DESIGN_LABELS[o.design_type]} />
            <Row k="Earlier order" v={o.reference_order_code} />
            <Row k="Requirements" v={o.design_requirements} wide />
            <Row k="Delivery mode" v={o.delivery_mode} />
            <Row k="Delivery charges" v={DELIVERY_CHARGES.find(([k]) => k === o.delivery_charges)?.[1] ?? null} />
            <Row k="Delivery instructions" v={o.delivery_instructions} wide />
            <Row k="Special instructions" v={o.special_instructions} wide />
          </Details>
          {(o.amount_total != null || o.rate != null) && (
            <Details title="Amount">
              <Row k="Rate per unit" v={o.rate != null && (o.items?.length ?? 1) <= 1 ? `₹${Number(o.rate).toLocaleString("en-IN")}` : null} />
              <Row k="GST" v={o.tax_mode ? (o.tax_mode === "inclusive" ? "Inclusive of tax" : "Exclusive of tax (added on top)") : "Not chosen yet"} />
              <Row k="Amount before GST" v={o.taxable_total != null ? `₹${Number(o.taxable_total).toLocaleString("en-IN")}` : null} />
              <Row k="GST amount" v={o.gst_total != null ? `₹${Number(o.gst_total).toLocaleString("en-IN")}` : null} />
              <Row k="Order amount" v={o.amount_total != null ? `₹${Number(o.amount_total).toLocaleString("en-IN")}` : null} />
              <Row k="Payments confirmed" v={o.paid_verified != null ? `₹${Number(o.paid_verified).toLocaleString("en-IN")}` : null} />
              <Row k="Advance received" v={o.advance != null ? `₹${Number(o.advance).toLocaleString("en-IN")}` : null} />
              <Row k="Balance" v={o.balance != null ? `₹${Number(o.balance).toLocaleString("en-IN")}` : null} />
            </Details>
          )}
            </div>
          ),
          files: <FilesCard order={o} files={files} meta={meta} onChanged={load} />,
          timeline: <Timeline events={events} />,
        }}
      />

      {/* v2.108.2: the main order looks as before; one small line says where each product is now */}
      {o.parts_info && !o.parts_info.is_part && (
        <p className="mt-4 text-xs text-slate-500">
          Products now:{" "}
          {o.parts_info.jobs.map((j, i) => (
            <span key={j.id}>
              {i > 0 && " · "}
              {j.products} – {j.stage_label}
              {!j.is_main && <> (<Link href={`${base}/${j.id}`} className="text-navy-700 underline">{j.order_code}</Link>)</>}
            </span>
          ))}
        </p>
      )}

      {dialog === "salesperson" && meta && (
        <SalespersonDialog meta={meta} current={o.salesperson.id} onClose={() => setDialog("")}
          onSave={(id, reason) => act(() => ordersService.changeSalesperson(o.id, id, reason))} />
      )}
      {dialog === "approve" && meta && (
        <ApproveDialog meta={meta} onClose={() => setDialog("")} onApprove={(d, r, at) => act(() => ordersService.approve(o.id, d, r, at))} />
      )}
      {dialog === "setstage" && (
        <SetStageDialog orderId={o.id} code={o.order_code} onClose={() => setDialog("")}
          onSave={(body) => act(() => ordersService.setStage(o.id, body))} />
      )}
      {dialog === "assigndate" && (
        <AssignDateDialog current={o.designer_assigned_at} onClose={() => setDialog("")}
          onSave={(at, reason) => act(() => ordersService.setDesignerDate(o.id, at, reason))} />
      )}
      {dialog === "reject" && (
        <ReasonDialog
          title={`Reject ${o.order_code}`}
          label="Reason (sent to the salesperson) *"
          action="Reject & return to sales"
          onClose={() => setDialog("")}
          onSubmit={(r) => act(() => ordersService.reject(o.id, r))}
        />
      )}
      {dialog === "cancel" && (
        <ReasonDialog
          title={`Cancel ${o.order_code}`}
          label="Why is this order cancelled? *"
          action="Cancel order"
          onClose={() => setDialog("")}
          onSubmit={(r) => act(() => ordersService.cancel(o.id, r))}
        />
      )}
    </>
  );
}

const btnSecondary =
  "inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50";

/** v2.59: one compact label + value line for the order summary. */
function Mini({ k, v, clamp }: { k: string; v: ReactNode; clamp?: boolean }) {
  if (v === null || v === undefined || v === "") return null;
  return (
    <div className="flex gap-2">
      <dt className="w-24 shrink-0 text-xs leading-5 text-slate-500">{k}</dt>
      <dd className={cx("min-w-0 flex-1 text-slate-800", clamp && "line-clamp-2")}>{v}</dd>
    </div>
  );
}

type TabKey = "design" | "payments" | "production" | "details" | "files" | "timeline";
const TAB_LABELS: Record<TabKey, string> = {
  design: "Design", payments: "Payments", production: "Production & dispatch", details: "All details", files: "Files", timeline: "Timeline",
};

/** v2.59: the long parts of an order, one at a time. Opens on the tab that fits the order's stage. */
function OrderTabs({ stage, tabs, counts }: {
  stage: string; tabs: Record<TabKey, ReactNode | null>; counts: { files: number; timeline: number };
}) {
  const keys = (Object.keys(TAB_LABELS) as TabKey[]).filter((k) => tabs[k] !== null);
  const first: TabKey = ["design", "designing", "sales_review"].includes(stage) && tabs.design !== null ? "design"
    : ["plate", "production", "packaging", "dispatch"].includes(stage) && tabs.production !== null ? "production"
    : "payments";
  const [tab, setTab] = useState<TabKey>(first);
  const current = keys.includes(tab) ? tab : keys[0];
  return (
    <div>
      <div className="mb-3 flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
        {keys.map((k) => (
          <button key={k} type="button" role="tab" aria-selected={current === k} onClick={() => setTab(k)}
            className={cx("-mb-px shrink-0 border-b-2 px-3 py-2 text-sm font-medium",
              current === k ? "border-navy-700 text-navy-700" : "border-transparent text-slate-500 hover:text-slate-800")}>
            {TAB_LABELS[k]}
            {k === "files" && counts.files > 0 && <span className="ml-1 text-xs text-slate-400">({counts.files})</span>}
            {k === "timeline" && counts.timeline > 0 && <span className="ml-1 text-xs text-slate-400">({counts.timeline})</span>}
          </button>
        ))}
      </div>
      <div role="tabpanel">{tabs[current]}</div>
    </div>
  );
}

function Details({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card className="p-5">
      <h2 className="mb-3 text-base font-semibold text-slate-900">{title}</h2>
      <dl className="grid gap-x-6 gap-y-2.5 text-sm sm:grid-cols-2">{children}</dl>
    </Card>
  );
}

function Row({ k, v, wide }: { k: string; v: ReactNode; wide?: boolean }) {
  if (v === null || v === undefined || v === "") return null;
  return (
    <div className={wide ? "sm:col-span-2" : undefined}>
      <dt className="text-xs text-slate-500">{k}</dt>
      <dd className="whitespace-pre-line text-slate-900">{v}</dd>
    </div>
  );
}

function Person({ label, user, note }: { label: string; user: Order["salesperson"]; note?: string }) {
  return (
    <div className="flex items-center gap-3 py-1.5">
      <Avatar name={user.full_name} color={user.avatar_color} size="sm" />
      <div className="min-w-0">
        <div className="text-xs text-slate-500">{label}</div>
        <div className="text-sm font-medium text-slate-900">{user.full_name}</div>
        {note && <div className="text-xs text-slate-500">{note}</div>}
      </div>
    </div>
  );
}

function Timeline({ events }: { events: OrderEvent[] }) {
  return (
    <Card className="p-5">
      <h2 className="mb-3 text-base font-semibold text-slate-900">Timeline</h2>
      <ol className="space-y-4">
        {[...events].reverse().map((e) => (
          <li key={e.id} className="border-l-2 border-slate-200 pl-3">
            <div className="text-sm font-medium text-slate-900">{e.label}</div>
            <div className="text-xs text-slate-500">
              {e.actor?.full_name ?? "System"} · {formatDateTime(e.created_at)}
            </div>
            {e.remarks && <p className="mt-1 whitespace-pre-line text-sm text-slate-700">“{e.remarks}”</p>}
            {typeof e.details.designer === "string" && <p className="mt-1 text-sm text-slate-700">Designer: {e.details.designer}</p>}
            {e.action === "order.stage_set" && typeof e.details.to === "string" && (
              <p className="mt-1 text-sm text-slate-700">
                Now at <b>{e.details.to}</b>
                {Array.isArray(e.details.skipped) && e.details.skipped.length > 0 && <> · marked done: {(e.details.skipped as string[]).join(", ")}</>}
              </p>
            )}
            {e.action === "order.stage_moved_back" && typeof e.details.to === "string" && (
              <p className="mt-1 text-sm text-slate-700">
                Back to <b>{e.details.to}</b>
                {Array.isArray(e.details.reopened) && e.details.reopened.length > 0 && <> · reopened: {(e.details.reopened as string[]).join(", ")}</>}
              </p>
            )}
            {e.action === "order.reactivated" && typeof e.details.why === "string" && (
              <p className="mt-1 text-sm text-slate-700">Why: {e.details.why}</p>
            )}
            {typeof e.details.outcome === "string" && (
              <p className="mt-1 text-sm text-slate-700">
                {e.details.outcome}
                {e.details.late === true && <span className="text-amber-700"> · after the 30-minute deadline</span>}
              </p>
            )}
            {typeof e.details.version === "number" && <p className="mt-1 text-sm text-slate-700">Version {e.details.version}</p>}
            {typeof e.details.label === "string" && typeof e.details.status === "string" && (
              <p className="mt-1 text-sm text-slate-700">
                {e.details.label}: <b>{e.details.status}</b>
              </p>
            )}
            {typeof e.details.rejections === "number" && e.action === "order.customer_rejected" && (
              <p className="text-xs text-slate-500">Customer rejections so far: {e.details.rejections}</p>
            )}
            {typeof e.details.from === "string" && typeof e.details.to === "string" && (
              <p className="mt-1 text-sm text-slate-700">{e.details.from} → {e.details.to}</p>
            )}
            {typeof e.details.file === "string" && <p className="mt-1 text-sm text-slate-700">{e.details.file}</p>}
            {e.changes.length > 0 && (
              <table className="mt-1.5 w-full text-xs">
                <tbody>
                  {e.changes.map((c) => (
                    <tr key={c.field} className="align-top">
                      <td className="py-0.5 pr-2 text-slate-500">{c.label}</td>
                      <td className="py-0.5 pr-1 text-red-700 line-through">{c.old ?? "—"}</td>
                      <td className="py-0.5 text-emerald-700">{c.new ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </li>
        ))}
      </ol>
    </Card>
  );
}

function FilesCard({ order, files, meta, onChanged }: { order: Order; files: OrderFile[]; meta: OrderMeta | null; onChanged: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [category, setCategory] = useState("customer_matter");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function upload(list: FileList | null) {
    if (!list?.length) return;
    setBusy(true);
    setError(null);
    try {
      for (const f of Array.from(list)) await ordersService.upload(order.id, f, category);
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  async function remove(id: number) {
    setError(null);
    try {
      await ordersService.deleteFile(id);
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
        <h2 className="text-base font-semibold text-slate-900">Documents</h2>
        {order.can.upload && (
          <div className="flex items-end gap-2">
            <div className="w-44">
              <SelectField
                label="Type"
                name="file-category"
                value={category}
                onChange={setCategory}
                options={(meta?.file_categories ?? Object.keys(FILE_LABELS)).map((c) => ({ value: c, label: FILE_LABELS[c] ?? c }))}
              />
            </div>
            <input ref={input} type="file" multiple className="hidden" onChange={(e) => upload(e.target.files)} />
            <Button variant="secondary" loading={busy} onClick={() => input.current?.click()}>
              <FileUp className="h-4 w-4" aria-hidden /> Add files
            </Button>
          </div>
        )}
      </div>
      {error && <div className="mb-2"><Alert>{error}</Alert></div>}
      {files.length === 0 ? (
        <p className="text-sm text-slate-500">No documents yet.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {files.map((f) => (
            <li key={f.id} className="flex items-center gap-3 py-2 text-sm">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium text-slate-900">{f.original_filename}</div>
                <div className="text-xs text-slate-500">
                  {FILE_LABELS[f.category] ?? f.category} · {formatSize(f.size_bytes)} · {f.uploaded_by.full_name},{" "}
                  {formatDateTime(f.created_at)}
                </div>
              </div>
              {f.view_only ? (
                <span className="inline-flex items-center gap-1 rounded-md px-1.5 text-xs text-slate-500" title="Design files are view-only for you — see the Design section">
                  <Eye className="h-4 w-4" aria-hidden /> View only
                </span>
              ) : (
                <a href={ordersService.fileUrl(f.id)} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Download ${f.original_filename}`}>
                  <Download className="h-4 w-4" />
                </a>
              )}
              {f.can_delete && (
                <button onClick={() => remove(f.id)} className="rounded-md p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Remove ${f.original_filename}`}>
                  <Trash2 className="h-4 w-4" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** v2.22: the Boss and management move an order to another salesperson (any stage). */
function SalespersonDialog({ meta, current, onClose, onSave }: {
  meta: OrderMeta; current: number; onClose: () => void; onSave: (id: number, reason: string) => Promise<void>;
}) {
  const options = meta.salespeople.filter((p) => p.id !== current);
  const [sp, setSp] = useState(options[0] ? String(options[0].id) : "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal open title="Change salesperson" onClose={onClose}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!sp} onClick={async () => {
          setBusy(true);
          try { await onSave(Number(sp), reason.trim()); } catch { setBusy(false); }
        }}>Change</Button>
      </>}>
      <div className="space-y-4">
        {options.length === 0 ? <Alert tone="amber">No other salesperson is set up.</Alert> : (
          <SelectField label="New salesperson" name="new-salesperson" value={sp} onChange={setSp}
            options={options.map((p) => ({ value: String(p.id), label: p.full_name }))} />
        )}
        <TextAreaField label="Reason (optional)" name="sp-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} rows={2} />
        <p className="text-sm text-slate-500">Both salespeople are told. Payments already recorded stay as they are; the order, its bill and reports move to the new salesperson.</p>
      </div>
    </Modal>
  );
}

function ApproveDialog({ meta, onClose, onApprove }: { meta: OrderMeta; onClose: () => void; onApprove: (designerId: number, remarks: string, assignedAt: string | null) => Promise<void> }) {
  const [designer, setDesigner] = useState(meta.designers[0] ? String(meta.designers[0].id) : "");
  const [remarks, setRemarks] = useState("");
  const [assignedAt, setAssignedAt] = useState(""); // v2.34.4: optional back-date
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title="Approve & assign designer"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            loading={busy}
            disabled={!designer}
            onClick={async () => {
              setBusy(true);
              try {
                await onApprove(Number(designer), remarks, assignedAt ? new Date(assignedAt).toISOString() : null);
              } catch {
                setBusy(false);
              }
            }}
          >
            Approve
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {meta.designers.length === 0 ? (
          <Alert tone="amber">
            No one has the Designer work role yet. Ask the Boss to tick “Designer” for someone in Employee Management.
          </Alert>
        ) : (
          <SelectField
            label="Designer *"
            name="designer"
            value={designer}
            onChange={setDesigner}
            options={meta.designers.map((d) => ({ value: String(d.id), label: d.full_name }))}
          />
        )}
        <p className="text-sm text-slate-500">The designer is notified at once and must call the customer within 30 minutes.</p>
        <TextAreaField label="Remarks (optional)" name="approve-remarks" value={remarks} onChange={(e) => setRemarks(e.target.value)} maxLength={2000} />
        <DateTimeInput label="Assigned on (leave empty for now)" value={assignedAt} onChange={setAssignedAt} past />
        <p className="-mt-2 text-xs text-slate-500">For an old job, choose the day it was really given to the designer — it can go back to the order date. A back-dated job gets no 30-minute call timer.</p>
      </div>
    </Modal>
  );
}

/** v2.37: credit order — goes through every step without payment; paid later (Boss, Satish Sir, Lallan Sir). */
function CreditOrderBox({ o, onSaved }: { o: Order; onSaved: (o: Order) => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const due = o.pay_due != null ? Number(o.pay_due) : null;
  async function save(on: boolean) {
    setBusy(true); setErr(null);
    try { onSaved(await ordersService.setPayLater(o.id, on, reason.trim())); setOpen(false); setReason(""); }
    catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }
  if (!o.pay_later) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-dashed border-slate-300 bg-white px-4 py-2.5 text-sm">
        <span className="text-slate-600">Regular / credit customer? Let this order go through without payment.</span>
        <Button variant="secondary" onClick={() => setOpen(true)}>Payment later (credit)</Button>
        {open && (
          <Modal open onClose={() => setOpen(false)} title="Make this a credit order?"
            footer={<>
              <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
              <Button loading={busy} onClick={() => save(true)}>Yes, payment later</Button>
            </>}>
            <div className="space-y-3 text-sm text-slate-700">
              <p>The order can be submitted, approved, given to a designer, printed and dispatched <b>without any payment</b>.
                Payments can be added any time — even after delivery. Until it is fully paid it shows under <b>Payment due</b> in Sales Orders.</p>
              <TextAreaField label="Reason (optional)" name="pay-later-reason" value={reason} onChange={(e) => setReason(e.target.value)}
                rows={2} maxLength={500} placeholder="e.g. Regular customer, pays monthly" />
              {err && <Alert>{err}</Alert>}
            </div>
          </Modal>
        )}
      </div>
    );
  }
  return (
    <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <b>Credit order — payment later.</b>{" "}
          {due != null && (due > 0 ? <>Payment due: <b>{rupee(o.pay_due!)}</b></> : <span className="text-emerald-700">Fully paid.</span>)}
          {o.pay_later_reason && <div className="text-xs text-red-800">Reason: {o.pay_later_reason}</div>}
        </div>
        {o.can.set_pay_later && (
          <Button variant="ghost" loading={busy} onClick={() => { if (window.confirm("Switch off payment later? Normal payment checks apply again from the next step.")) void save(false); }}>
            Switch off
          </Button>
        )}
      </div>
      {err && <div className="mt-2"><Alert>{err}</Alert></div>}
    </div>
  );
}

/** v2.34.4: back-date when the designer was assigned. */
function AssignDateDialog({ current, onClose, onSave }: { current: string | null; onClose: () => void; onSave: (at: string, reason: string) => Promise<void> }) {
  const init = current ? new Date(current) : null;
  const [value, setValue] = useState(init
    ? `${init.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" })}T${init.toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" })}`
    : "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal open title="Change when the designer was assigned" onClose={onClose}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!value} onClick={async () => {
          setBusy(true);
          try { await onSave(new Date(value).toISOString(), reason.trim()); } catch { setBusy(false); }
        }}>Save</Button>
      </>}>
      <div className="space-y-4">
        <DateTimeInput label="Assigned on" value={value} onChange={setValue} past />
        <p className="-mt-2 text-xs text-slate-500">Any day from the order date up to now. The change is recorded on the order timeline.</p>
        <TextAreaField label="Reason (optional)" name="assign-date-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} rows={2}
          placeholder="e.g. Old order — design was given on this day" />
      </div>
    </Modal>
  );
}

function ReasonDialog({ title, label, action, onClose, onSubmit }: { title: string; label: string; action: string; onClose: () => void; onSubmit: (reason: string) => Promise<void> }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Back</Button>
          <Button
            variant="danger"
            loading={busy}
            disabled={reason.trim().length < 5}
            onClick={async () => {
              setBusy(true);
              try {
                await onSubmit(reason.trim());
              } catch {
                setBusy(false);
              }
            }}
          >
            {action}
          </Button>
        </>
      }
    >
      <TextAreaField label={label} name="reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} hint="At least 5 characters." />
    </Modal>
  );
}


/** v2.43: the Boss puts the order straight onto the stage it is really at. Forward only; nobody is notified. */
function SetStageDialog({ orderId, code, onClose, onSave }: {
  orderId: number; code: string; onClose: () => void;
  onSave: (body: { stage: string; designer_id?: number | null; dispatch_date?: string | null; remarks?: string | null }) => Promise<void>;
}) {
  const [opts, setOpts] = useState<StageOptions | null>(null);
  const [stage, setStage] = useState("");
  const [designer, setDesigner] = useState("");
  const [dispatchDate, setDispatchDate] = useState("");
  const [remarks, setRemarks] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    ordersService.stageOptions(orderId).then((r) => { setOpts(r); setDesigner(r.designer_id ? String(r.designer_id) : ""); })
      .catch((e) => setError(errorMessage(e)));
  }, [orderId]);
  const chosen = opts?.options.find((x) => x.stage === stage);
  const order = ["management", "design", "designing", "sales_review", "plate", "production", "packaging", "dispatch", "completed"];
  const pastDesign = !!stage && order.indexOf(stage) >= order.indexOf("design");
  const needDesigner = !!chosen?.needs_designer && !designer;
  const back = chosen?.direction === "back"; // v2.51
  const needReason = back && remarks.trim().length < 10;
  const save = async () => {
    setBusy(true); setError(null);
    try {
      await onSave({ stage, designer_id: designer ? Number(designer) : null, dispatch_date: dispatchDate || null, remarks: remarks.trim() || null });
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open title={`Set stage — ${code}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!stage || needDesigner || needReason} onClick={() => void save()}>{back ? "Move back" : "Set stage"}</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        {!opts ? <Spinner /> : opts.options.length === 0 ? <p className="text-sm text-slate-600">This order can't be moved.</p> : (
          <>
            <SelectField label="The order is now at" name="ss-stage" value={stage} onChange={setStage}
              options={[{ value: "", label: "— Choose stage —" },
                ...opts.options.map((x) => ({ value: x.stage, label: `${x.direction === "back" ? "↩ Back to: " : "→ "}${x.label}` }))]} />
            {pastDesign && (
              <SelectField label={`Designer${chosen?.needs_designer ? " *" : " (optional)"}`} name="ss-designer" value={designer} onChange={setDesigner}
                options={[{ value: "", label: "— Not set —" }, ...opts.designers.map((d) => ({ value: String(d.id), label: d.name }))]} />
            )}
            {(stage === "dispatch" || stage === "completed") && (
              <label className="block text-sm">
                <span className="mb-1 block font-medium text-slate-700">Dispatch date (optional)</span>
                <input type="date" max={new Date().toLocaleDateString("en-CA")} value={dispatchDate} onChange={(e) => setDispatchDate(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              </label>
            )}
            <TextAreaField label={back ? "Why is it going back? * (at least 10 characters)" : "Remark (optional)"} name="ss-remarks" rows={2}
              maxLength={1000} value={remarks} onChange={(e) => setRemarks(e.target.value)}
              placeholder={back ? "e.g. Client wants changes in the design after approval" : "e.g. Old order — already printed"} />
            {back ? (
              <p className="text-xs text-slate-500">
                The order goes back to this stage and the work recorded after it is opened again (approvals, plate, packaging,
                dispatch). Production steps, design proofs, payments and the bill are kept. If it goes back to design, the designer is told.
              </p>
            ) : (
              <p className="text-xs text-slate-500">
                Every stage before this one is marked done. Nobody is notified. Payments are not changed — add them as usual
                and choose whether each is the advance, 2nd or final payment.
              </p>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}


/** v2.51: inactive status of an order in design, with the buttons the user may use. */
function InactiveBox({ info, onMark, onActivate, onResponded }: {
  info: InactiveInfo; onMark: () => void; onActivate: () => void; onResponded: () => void;
}) {
  if (info.inactive) {
    return (
      <div className="mb-4 rounded-xl border border-slate-300 bg-slate-50 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="text-sm text-slate-800">
            <b>Inactive</b> since {formatDateTime(info.inactive_at)} · {info.auto ? "automatic" : `marked by ${info.by ?? "—"}`}
            <div className="mt-0.5 text-slate-600">Reason: {info.reason}</div>
            <div className="mt-1 text-xs text-slate-500">Becomes active again when a proof is uploaded or a payment is received.</div>
          </div>
          {info.can_activate && (
            <Button onClick={onActivate}><PlayCircle className="h-4 w-4" aria-hidden /> Make active</Button>
          )}
        </div>
      </div>
    );
  }
  const q = info.quiet_days ?? 0;
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-2.5">
      <div className={cx("text-sm", q >= 3 ? "text-amber-700" : "text-slate-600")}>
        {q === 0 ? "Client responded recently." : `No client response for ${q} working day${q === 1 ? "" : "s"}`}
        {q > 0 && <span className="text-slate-500"> · inactive automatically at 5</span>}
      </div>
      <div className="flex gap-2">
        {info.can_respond && (
          <Button variant="secondary" onClick={onResponded}><MessageCircle className="h-4 w-4" aria-hidden /> Client responded</Button>
        )}
        {info.can_mark && (
          <Button variant="secondary" onClick={onMark}><PauseCircle className="h-4 w-4" aria-hidden /> Mark inactive</Button>
        )}
      </div>
    </div>
  );
}


/** v2.45: a small box for one line of text (modify request reason / rejection reply). */
function TextDialog({ title, label, hint, min, button, onClose, onSave }: {
  title: string; label: string; hint?: string; min: number; button: string; onClose: () => void; onSave: (text: string) => Promise<void>;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    setBusy(true); setError(null);
    try { await onSave(text.trim()); onClose(); } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open title={title} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={text.trim().length < min} onClick={() => void go()}>{button}</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <TextAreaField label={label} name="td-text" rows={3} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
        {hint && <p className="text-xs text-slate-500">{hint}</p>}
      </div>
    </Modal>
  );
}


/** v2.108: the main order and its parts — where each product is now. Money, bill and dispatch are on the main order. */
function PartsBox({ info, current, base }: { info: NonNullable<Order["parts_info"]>; current: number; base: string }) {
  return (
    <Card className="mb-4 border-sky-200 bg-sky-50/40 p-4">
      <h2 className="mb-1 text-sm font-semibold text-slate-900">
        {info.is_part
          ? <>Part {info.part_no} of order <Link href={`${base}/${info.main_id}`} className="text-navy-700 underline">{info.main_code}</Link></>
          : <>This order is being made in {info.count + 1} parts</>}
      </h2>
      <p className="mb-2 text-xs text-slate-600">
        {info.is_part
          ? "Only these products are made in this part. Payments, the bill and changes to the order are on the main order; everything is dispatched together from the main order."
          : "Products whose design was approved went on ahead. Payments and the bill are on this order; it is dispatched once every part is packed."}
      </p>
      <ul className="divide-y divide-sky-100 text-sm">
        {info.jobs.map((j) => (
          <li key={j.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
            <span>
              {j.id === current
                ? <b>{j.order_code}</b>
                : <Link href={`${base}/${j.id}`} className="font-medium text-navy-700 underline">{j.order_code}</Link>}
              {j.is_main && <span className="ml-1 text-xs text-slate-500">(main)</span>}
              <span className="ml-2 text-slate-700">{j.products}</span>
            </span>
            <span className="text-xs text-slate-600">{j.stage_label} · {j.status_label}</span>
          </li>
        ))}
      </ul>
      {info.is_part && info.main_items.length > 0 && (
        <details className="mt-2 text-xs text-slate-600">
          <summary className="cursor-pointer">Full order: {info.main_items.length} products</summary>
          <ul className="mt-1 list-disc pl-5">
            {info.main_items.map((it, i) => <li key={i}>{it.label}{it.part_code ? ` — ${it.part_code}` : ""}</li>)}
          </ul>
        </details>
      )}
    </Card>
  );
}
