"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Badge, Card, cx } from "@/components/ui";
import { formatDate } from "@/lib/taskMeta";

type Money = string | number | null;
const rs = (v: Money | undefined) =>
  v === null || v === undefined ? "—" : "₹" + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 });
const n = (v: number | null | undefined) => (v ?? 0).toLocaleString("en-IN");

export interface SalesReport {
  totals: {
    orders: number; new_orders: number; old_orders: number; value: Money; avg_value: Money; received: Money; balance: Money;
    completed: number; cancelled: number; open_now: number; on_time: number;
  };
  by_salesperson: { name: string; orders: number; value: Money; received: Money; balance: Money; returned: number; completed: number; cancelled: number }[];
  by_product: { product: string; orders: number; quantity: number; value: Money }[];
  open_by_stage: { stage: string; orders: number }[];
  orders: { order_id: number; order_code: string; customer_name: string; product: string; quantity: number; salesperson: string | null; amount: Money; received: Money; stage: string; submitted: string; is_old: boolean }[];
  completed: { order_id: number; order_code: string; customer_name: string; salesperson: string | null; delivered_on: string | null; delivery_date: string | null; on_time: boolean; amount: Money }[];
  cancelled: { order_id: number; order_code: string; customer_name: string; salesperson: string | null; cancelled_on: string | null; reason: string | null }[];
}

export interface PaymentsReport {
  totals: { received: Money; count: number; verified: Money; pending: Money; rejected: Money; rejected_count: number; not_in_bank: Money };
  by_mode: { name: string; count: number; amount: Money }[];
  by_checkpoint: { name: string; count: number; amount: Money }[];
  by_status: { name: string; count: number; amount: Money }[];
  by_bank: { name: string; count: number; amount: Money }[];
  by_salesperson: { name: string; count: number; collected: Money; verified: Money; pending: Money; balance_due: Money }[];
  outstanding: { order_id: number; order_code: string; customer_name: string; salesperson: string | null; amount: Money; received: Money; balance: Money; stage: string; days: number; is_old: boolean }[];
  outstanding_total: Money;
  payments: { order_id: number; order_code: string; customer_name: string; salesperson: string | null; paid_on: string; amount: Money; mode: string; checkpoint: string; reference: string | null; status: string; bank: string }[];
  unclaimed: { txn_date: string; amount: Money; ref_no: string | null; narration: string; account_tail: string }[];
  unclaimed_total: Money;
}

function Kpi({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "red" | "amber" | "green" }) {
  return (
    <Card className="p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cx("mt-1 text-2xl font-semibold tabular-nums", tone === "red" ? "text-red-600" : tone === "amber" ? "text-amber-700" : tone === "green" ? "text-emerald-700" : "text-slate-900")}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-slate-500">{sub}</div>}
    </Card>
  );
}

function Table({ title, head, rows, empty = "Nothing in this period.", right = [] }: {
  title: string; head: string[]; rows: ReactNode[][]; empty?: string; right?: number[];
}) {
  return (
    <Card className="p-4">
      <h3 className="mb-2 text-sm font-semibold text-slate-900">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-sm text-slate-500">{empty}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead className="text-left text-xs text-slate-500">
              <tr className="border-b border-slate-200">
                {head.map((h, i) => <th key={h} className={cx("py-1.5 pr-3", right.includes(i) && "text-right")}>{h}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r, i) => (
                <tr key={i}>{r.map((c, j) => <td key={j} className={cx("py-1.5 pr-3 align-top", right.includes(j) && "text-right tabular-nums")}>{c}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

const orderLink = (id: number, code: string) => (
  <Link href={`/admin/orders/${id}`} className="font-mono text-xs text-navy-700 hover:underline">{code}</Link>
);

export function SalesSection({ r }: { r: SalesReport }) {
  const t = r.totals;
  return (
    <section className="mb-10 break-inside-avoid">
      <h2 className="mb-3 text-lg font-semibold text-slate-900">Sales report</h2>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Orders" value={n(t.orders)} sub={t.old_orders ? `${t.new_orders} new · ${t.old_orders} old` : undefined} />
        <Kpi label="Order value" value={rs(t.value)} sub={t.avg_value ? `average ${rs(t.avg_value)}` : undefined} />
        <Kpi label="Received on these orders" value={rs(t.received)} sub={`balance ${rs(t.balance)}`} tone="green" />
        <Kpi label="Completed" value={n(t.completed)} sub={t.completed ? `${t.on_time} on time · ${t.cancelled} cancelled` : `${t.cancelled} cancelled`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Table title="By salesperson" head={["Salesperson", "Orders", "Value", "Received", "Balance", "Returned", "Completed"]} right={[1, 2, 3, 4, 5, 6]}
          rows={r.by_salesperson.map((x) => [x.name, n(x.orders), rs(x.value), rs(x.received), rs(x.balance), n(x.returned), n(x.completed)])} />
        <Table title="By product" head={["Product", "Orders", "Quantity", "Value"]} right={[1, 2, 3]}
          rows={r.by_product.map((x) => [x.product, n(x.orders), n(x.quantity), rs(x.value)])} />
        <Table title={`Open orders now (${n(t.open_now)}) — by stage`} head={["Stage", "Orders"]} right={[1]}
          rows={r.open_by_stage.map((x) => [x.stage, n(x.orders)])} empty="No open orders." />
        <Table title="Completed in the period" head={["Order", "Customer", "Salesperson", "Delivered", "On time", "Amount"]} right={[5]}
          rows={r.completed.map((x) => [orderLink(x.order_id, x.order_code), x.customer_name, x.salesperson ?? "—",
            x.delivered_on ? formatDate(x.delivered_on) : "—", x.on_time ? <Badge tone="green">Yes</Badge> : <Badge tone="amber">Late</Badge>, rs(x.amount)])} />
      </div>
      <div className="mt-4 grid gap-4">
        <Table title={`Orders in the period (${r.orders.length})`} head={["Order", "Date", "Customer", "Product", "Qty", "Salesperson", "Amount", "Received", "Stage now"]} right={[4, 6, 7]}
          rows={r.orders.map((x) => [<span key="c">{orderLink(x.order_id, x.order_code)}{x.is_old && <span className="ml-1 text-[10px] text-slate-500">OLD</span>}</span>,
            formatDate(x.submitted), x.customer_name, x.product, n(x.quantity), x.salesperson ?? "—", rs(x.amount), rs(x.received), x.stage])} />
        {r.cancelled.length > 0 && (
          <Table title="Cancelled in the period" head={["Order", "Customer", "Salesperson", "Cancelled", "Reason"]}
            rows={r.cancelled.map((x) => [orderLink(x.order_id, x.order_code), x.customer_name, x.salesperson ?? "—",
              x.cancelled_on ? formatDate(x.cancelled_on) : "—", x.reason ?? ""])} />
        )}
      </div>
    </section>
  );
}

export function PaymentsSection({ r }: { r: PaymentsReport }) {
  const t = r.totals;
  return (
    <section className="mb-10 break-inside-avoid">
      <h2 className="mb-3 text-lg font-semibold text-slate-900">Payments report</h2>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Received" value={rs(t.received)} sub={`${n(t.count)} payments`} tone="green" />
        <Kpi label="Verified" value={rs(t.verified)} sub={`waiting for check ${rs(t.pending)}`} />
        <Kpi label="Not found in bank" value={rs(t.not_in_bank)} tone={Number(t.not_in_bank) > 0 ? "red" : undefined}
          sub={t.rejected_count ? `${t.rejected_count} rejected (${rs(t.rejected)})` : undefined} />
        <Kpi label="Outstanding balance (now)" value={rs(r.outstanding_total)} tone={Number(r.outstanding_total) > 0 ? "amber" : undefined}
          sub={`${r.outstanding.length} orders`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Table title="By salesperson" head={["Salesperson", "Payments", "Collected", "Verified", "Waiting", "Balance due now"]} right={[1, 2, 3, 4, 5]}
          rows={r.by_salesperson.map((x) => [x.name, n(x.count), rs(x.collected), rs(x.verified), rs(x.pending), rs(x.balance_due)])} />
        <Table title="By mode" head={["Mode", "Payments", "Amount"]} right={[1, 2]} rows={r.by_mode.map((x) => [x.name, n(x.count), rs(x.amount)])} />
        <Table title="By checkpoint" head={["Checkpoint", "Payments", "Amount"]} right={[1, 2]} rows={r.by_checkpoint.map((x) => [x.name, n(x.count), rs(x.amount)])} />
        <Table title="Bank check" head={["Result", "Payments", "Amount"]} right={[1, 2]}
          rows={r.by_bank.map((x) => [<span key="b" className={x.name.startsWith("Not found") || x.name.startsWith("No ref") ? "font-medium text-red-600" : ""}>{x.name}</span>, n(x.count), rs(x.amount)])} />
      </div>
      <div className="mt-4 grid gap-4">
        <Table title={`Outstanding balances now (${r.outstanding.length}) — oldest first`} head={["Order", "Customer", "Salesperson", "Amount", "Received", "Balance", "Stage", "Days"]} right={[3, 4, 5, 7]}
          rows={r.outstanding.map((x) => [orderLink(x.order_id, x.order_code), x.customer_name, x.salesperson ?? "—", rs(x.amount), rs(x.received),
            <b key="b">{rs(x.balance)}</b>, x.stage, n(x.days)])} empty="No balances due." />
        <Table title={`Payments in the period (${r.payments.length})`} head={["Paid on", "Order", "Customer", "Salesperson", "Amount", "Mode", "Step", "Reference", "Status", "Bank"]} right={[4]}
          rows={r.payments.map((x) => [formatDate(x.paid_on), orderLink(x.order_id, x.order_code), x.customer_name, x.salesperson ?? "—", rs(x.amount),
            x.mode.toUpperCase(), x.checkpoint, x.reference ?? "—",
            <Badge key="s" tone={x.status === "verified" ? "green" : x.status === "rejected" ? "red" : "amber"}>{x.status}</Badge>, x.bank])} />
        {r.unclaimed.length > 0 && (
          <Table title={`Money in the bank with no proof (${rs(r.unclaimed_total)})`} head={["Date", "Amount", "Reference", "Account", "Narration"]} right={[1]}
            rows={r.unclaimed.map((x) => [formatDate(x.txn_date), rs(x.amount), x.ref_no ?? "—", `···${x.account_tail}`,
              <span key="n" className="text-xs text-slate-500">{x.narration}</span>])} />
        )}
      </div>
    </section>
  );
}

// ----------------------------------------------------------------------------- v2.12: estimates

export interface EstimatesReport {
  totals: { estimates: number; value: Money; open: number; accepted: number; accepted_value: Money; rejected: number;
    expired: number; converted: number; win_rate: number | null };
  by_salesperson: { name: string; estimates: number; value: Money; open: number; accepted: number; rejected: number;
    expired: number; converted: number; converted_value: Money; win_rate: number | null }[];
  estimates: { id: number; estimate_code: string; date: string; valid_until: string; customer_name: string; products: string;
    salesperson: string | null; total: Money; status: string; reject_reason: string | null; order_code: string | null }[];
}

const STATUS_TONE: Record<string, "slate" | "blue" | "green" | "red" | "amber"> = {
  Draft: "slate", Sent: "blue", Accepted: "green", Rejected: "red", Expired: "amber",
};

export function EstimatesSection({ r }: { r: EstimatesReport }) {
  const t = r.totals;
  return (
    <section className="mb-10 break-inside-avoid">
      <h2 className="mb-3 text-lg font-semibold text-slate-900">Estimates report</h2>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Estimates made" value={n(t.estimates)} sub={`value ${rs(t.value)}`} />
        <Kpi label="Accepted" value={n(t.accepted)} sub={`${rs(t.accepted_value)} · ${n(t.converted)} made into orders`} tone="green" />
        <Kpi label="Win rate" value={t.win_rate === null ? "—" : `${t.win_rate}%`} sub="accepted out of accepted + rejected" />
        <Kpi label="Open / expired" value={`${n(t.open)} / ${n(t.expired)}`} sub={`${n(t.rejected)} rejected`} tone={t.expired ? "amber" : undefined} />
      </div>
      <div className="grid gap-4">
        <Table title="By salesperson" head={["Salesperson", "Estimates", "Value", "Open", "Accepted", "Rejected", "Expired", "Made into orders", "Win rate"]}
          right={[1, 2, 3, 4, 5, 6, 7, 8]}
          rows={r.by_salesperson.map((x) => [x.name, n(x.estimates), rs(x.value), n(x.open), n(x.accepted), n(x.rejected), n(x.expired),
            n(x.converted), x.win_rate === null ? "—" : `${x.win_rate}%`])} />
        <Table title={`Estimates in the period (${r.estimates.length})`} head={["Estimate", "Date", "Customer", "Products", "Salesperson", "Total", "Status", "Order"]}
          right={[5]}
          rows={r.estimates.map((x) => [
            <Link key="e" href={`/admin/estimates/${x.id}`} className="font-mono text-xs text-navy-700 hover:underline">{x.estimate_code}</Link>,
            formatDate(x.date), x.customer_name, x.products, x.salesperson ?? "—", rs(x.total),
            <span key="s"><Badge tone={STATUS_TONE[x.status] ?? "slate"}>{x.status}</Badge>{x.reject_reason && <span className="block text-xs text-slate-500">{x.reject_reason}</span>}</span>,
            x.order_code ?? "—",
          ])} />
      </div>
    </section>
  );
}
