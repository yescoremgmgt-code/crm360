"use client";

import { Download, Truck } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert, Badge, Card, cx, Field, PageHeader, SelectField, Spinner } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";

/** v2.96 (Boss, 27 Dec 2026): transport / courier charges per dispatched order, who owes whom, per-client totals. */
type Row = {
  order_id: number; order_code: string; customer: string; company: string | null; phone: string | null;
  dispatch_date: string | null; transporter: string | null; lr_number: string | null; status: "pending" | "settled" | "nothing_due";
  link: string; amount: string | number; delivery_charges_label: string | null; paid_by_label: string | null;
  our_share: string | number | null; client_share: string | number | null; direction: string | null;
  balance: string | number; balance_label: string | null; settled_on: string | null; settle_mode: string | null; settle_ref: string | null;
};
type Data = {
  rows: Row[];
  clients: { customer: string; phone: string | null; orders: number; we_owe: string | number; they_owe: string | number }[];
  totals: { freight: string | number; ours: string | number; we_owe: string | number; they_owe: string | number; settled: string | number };
};

const rs = (v: unknown) => `₹${Number(v ?? 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;

export function FreightRegister() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("pending");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [q, setQ] = useState("");
  const qs = () => new URLSearchParams(Object.entries({ status, start, end, q: q.trim() }).filter(([, v]) => v)).toString();
  useEffect(() => {
    setError(null);
    const t = window.setTimeout(() => {
      api<Data>(`/freight?${qs()}`).then(setData).catch((e) => setError(errorMessage(e)));
    }, 250);
    return () => window.clearTimeout(t);
  }, [status, start, end, q]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <PageHeader title="Transport charges" subtitle="Freight entered at dispatch, split by each order's delivery charges (50% OFF · 100% OFF · Client side). Open an order to settle."
        actions={<a href={`/api/freight/export?${qs()}`} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"><Download className="h-4 w-4" aria-hidden /> Excel</a>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-4">
        <SelectField label="Status" name="fs" value={status} onChange={setStatus}
          options={[{ value: "pending", label: "Pending" }, { value: "settled", label: "Settled" }, { value: "nothing_due", label: "Nothing due" }, { value: "", label: "All" }]} />
        <Field label="Dispatched from" name="ff" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        <Field label="Dispatched to" name="ft" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
        <Field label="Search" name="fq" value={q} placeholder="Order, client, transporter, LR" onChange={(e) => setQ(e.target.value)} />
      </div>
      {error && <Alert>{error}</Alert>}
      {!data ? (!error && <Spinner />) : (
        <>
          <div className="mb-4 grid gap-3 sm:grid-cols-4">
            <Card className="p-4"><p className="text-xs text-slate-500">Freight (shown)</p><p className="text-xl font-bold text-slate-900">{rs(data.totals.freight)}</p><p className="text-xs text-slate-500">our share {rs(data.totals.ours)}</p></Card>
            <Card className="p-4"><p className="text-xs text-slate-500">We owe clients (pending)</p><p className="text-xl font-bold text-amber-700">{rs(data.totals.we_owe)}</p></Card>
            <Card className="p-4"><p className="text-xs text-slate-500">Clients owe us (pending)</p><p className="text-xl font-bold text-red-700">{rs(data.totals.they_owe)}</p></Card>
            <Card className="p-4"><p className="text-xs text-slate-500">Settled</p><p className="text-xl font-bold text-emerald-700">{rs(data.totals.settled)}</p></Card>
          </div>
          {data.clients.length > 0 && (
            <Card className="mb-4 overflow-x-auto">
              <h2 className="border-b border-slate-100 px-4 py-3 text-sm font-semibold text-slate-900">Pending by client</h2>
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr><th className="px-4 py-2">Client</th><th className="px-4 py-2">Orders</th><th className="px-4 py-2 text-right">We owe client</th><th className="px-4 py-2 text-right">Client owes us</th></tr></thead>
                <tbody>{data.clients.map((c) => (
                  <tr key={`${c.customer}-${c.phone}`} className="border-t border-slate-100">
                    <td className="px-4 py-2"><b className="text-slate-900">{c.customer}</b>{c.phone && <span className="ml-2 text-xs text-slate-500">{c.phone}</span>}</td>
                    <td className="px-4 py-2">{c.orders}</td>
                    <td className="px-4 py-2 text-right font-semibold text-amber-700">{Number(c.we_owe) ? rs(c.we_owe) : "—"}</td>
                    <td className="px-4 py-2 text-right font-semibold text-red-700">{Number(c.they_owe) ? rs(c.they_owe) : "—"}</td>
                  </tr>
                ))}</tbody>
              </table>
            </Card>
          )}
          <Card className="overflow-x-auto">
            {data.rows.length === 0 ? <p className="flex items-center gap-2 p-6 text-sm text-slate-500"><Truck className="h-4 w-4" aria-hidden /> Nothing here.</p> : (
              <table className="w-full min-w-[960px] text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500">
                  <tr><th className="px-3 py-2">Dispatched</th><th className="px-3 py-2">Order · client</th><th className="px-3 py-2">Transporter · LR</th>
                    <th className="px-3 py-2 text-right">Freight</th><th className="px-3 py-2">Delivery charges</th><th className="px-3 py-2">Paid by</th>
                    <th className="px-3 py-2 text-right">Our share</th><th className="px-3 py-2">Balance</th><th className="px-3 py-2">Status</th></tr>
                </thead>
                <tbody>{data.rows.map((r) => (
                  <tr key={r.order_id} className="border-t border-slate-100 align-top">
                    <td className="whitespace-nowrap px-3 py-2">{r.dispatch_date ? formatDate(r.dispatch_date) : "—"}</td>
                    <td className="px-3 py-2"><Link href={r.link} className="font-mono text-xs font-semibold text-navy-700 hover:underline">{r.order_code}</Link><div className="text-slate-900">{r.customer}</div></td>
                    <td className="px-3 py-2 text-slate-600">{r.transporter ?? "—"}{r.lr_number && <div className="text-xs">LR {r.lr_number}</div>}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{rs(r.amount)}</td>
                    <td className="px-3 py-2">{r.delivery_charges_label ?? "—"}</td>
                    <td className="px-3 py-2 text-xs">{r.paid_by_label ?? "—"}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{rs(r.our_share)}</td>
                    <td className={cx("px-3 py-2 font-medium", r.status === "pending" ? (r.direction === "we_pay_client" ? "text-amber-700" : "text-red-700") : "text-slate-600")}>{r.balance_label}</td>
                    <td className="px-3 py-2">
                      <Badge tone={r.status === "pending" ? "amber" : r.status === "settled" ? "green" : "slate"}>{r.status === "pending" ? "Pending" : r.status === "settled" ? "Settled" : "Nothing due"}</Badge>
                      {r.settled_on && <div className="mt-0.5 text-xs text-slate-500">{formatDate(r.settled_on)} · {r.settle_mode}</div>}
                    </td>
                  </tr>
                ))}</tbody>
              </table>
            )}
          </Card>
        </>
      )}
    </>
  );
}
