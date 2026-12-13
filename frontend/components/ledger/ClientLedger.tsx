"use client";

import { Download, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert, Badge, Card, PageHeader, Spinner, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";

/** v2.54: client ledger — every order, bill and payment of a client (same phone / GSTIN), with the balance. */
interface Entry {
  date: string; kind: "order" | "bill" | "payment"; ref: string; details: string; status: string;
  debit: string; credit: string; balance: string; order_id?: number | null; bill_id?: number | null; note?: string | null;
}
interface LedgerData {
  client: { name: string; phone: string | null; gstin: string | null; address: string | null; city: string | null; other_phones: string[] };
  entries: Entry[];
  orders: { order_id: number; order_code: string; date: string; type: string; product: string; stage: string;
    amount: string | null; received: string; balance: string | null; bill_no: string | null; bill_id: number | null }[];
  totals: { orders: string; bills_without_order: string; debit: string; received: string; verified: string; waiting_check: string;
    outstanding: string; outstanding_verified: string; order_count: number; bill_count: number };
  as_of: string;
}
interface Hit { phone: string; name: string; gstin: string | null; city: string | null; orders: number; last_order: string | null }

const rs = (v: string | number | null | undefined) =>
  v == null ? "—" : `${Number(v) < 0 ? "-" : ""}₹${Math.abs(Number(v)).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;

export function ClientLedger({ base }: { base: "/admin" | "/employee" }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [phone, setPhone] = useState<string | null>(null);
  const [data, setData] = useState<LedgerData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const p = new URLSearchParams(window.location.search).get("phone");
    if (p) setPhone(p);
  }, []);
  useEffect(() => {
    if (!phone) return;
    setData(null); setError(null);
    api<LedgerData>(`/ledger?phone=${encodeURIComponent(phone)}`).then(setData).catch((e) => setError(errorMessage(e)));
  }, [phone]);
  useEffect(() => {
    if (q.trim().length < 2) { setHits(null); return; }
    const t = setTimeout(() => {
      api<Hit[]>(`/ledger/clients?q=${encodeURIComponent(q.trim())}`).then(setHits).catch((e) => setError(errorMessage(e)));
    }, 300);
    return () => clearTimeout(t);
  }, [q]);

  const open = (p: string) => {
    setPhone(p); setHits(null); setQ("");
    window.history.replaceState(null, "", `?phone=${encodeURIComponent(p)}`);
  };
  const dl = (ext: "xlsx" | "pdf") => `/api/ledger.${ext}?phone=${encodeURIComponent(phone ?? "")}`;
  const btn = "inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm hover:bg-slate-50";

  return (
    <>
      <PageHeader title="Client ledger" subtitle="Every order, bill and payment of a client, with what is still due"
        actions={phone && data ? (
          <div className="flex gap-2">
            <a href={dl("xlsx")} className={btn}><Download className="h-4 w-4" />Excel</a>
            <a href={dl("pdf")} className={btn}><Download className="h-4 w-4" />PDF</a>
          </div>
        ) : undefined} />

      <div className="relative mb-4 max-w-xl">
        <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a client: name, phone or GSTIN"
          className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm" aria-label="Search a client" />
        {hits && (
          <Card className="absolute z-20 mt-1 max-h-80 w-full overflow-auto p-0">
            {hits.length === 0 ? <p className="px-3 py-2 text-sm text-slate-500">No client found.</p> : hits.map((h) => (
              <button key={h.phone} onClick={() => open(h.phone)} className="block w-full border-b border-slate-100 px-3 py-2 text-left text-sm hover:bg-slate-50">
                <b className="text-slate-900">{h.name}</b> <span className="text-slate-500">· {h.phone}{h.city ? ` · ${h.city}` : ""}</span>
                <span className="block text-xs text-slate-500">
                  {h.orders} order{h.orders === 1 ? "" : "s"}{h.last_order ? ` · last ${formatDate(h.last_order)}` : ""}{h.gstin ? ` · ${h.gstin}` : ""}
                </span>
              </button>
            ))}
          </Card>
        )}
      </div>

      {error && <Alert>{error}</Alert>}
      {!phone && !error && <p className="text-sm text-slate-500">Search a client above, or open a sales order and press Ledger.</p>}
      {phone && !data && !error && <Spinner />}
      {data && (
        <div className="space-y-4">
          <Card className="p-4">
            <div className="text-lg font-semibold text-slate-900">{data.client.name}</div>
            <div className="text-sm text-slate-600">
              {[data.client.phone, ...data.client.other_phones].filter(Boolean).join(" · ")}
              {data.client.gstin && <> · GSTIN {data.client.gstin}</>}
              {data.client.city && <> · {data.client.city}</>}
            </div>
            <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-5">
              <Tile label={`Orders (${data.totals.order_count})`} value={rs(data.totals.orders)} />
              <Tile label="Bills without an order" value={rs(data.totals.bills_without_order)} />
              <Tile label="Received" value={rs(data.totals.received)}
                hint={Number(data.totals.waiting_check) > 0 ? `${rs(data.totals.waiting_check)} waiting for check` : "all verified"} />
              <Tile label="Outstanding" value={rs(data.totals.outstanding)} strong={Number(data.totals.outstanding) > 0}
                hint={`${rs(data.totals.outstanding_verified)} counting verified payments only`} />
              <Tile label={`Bills (${data.totals.bill_count})`} value={`as of ${formatDate(data.as_of)}`} />
            </div>
          </Card>

          <Card className="overflow-x-auto p-0">
            <h2 className="px-4 pt-3 text-base font-semibold text-slate-900">Orders</h2>
            <table className="mt-2 w-full min-w-[760px] text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
                <tr>{["Order", "Date", "Type", "Products", "Stage", "Amount", "Received", "Balance", "Bill"].map((h, i) => (
                  <th key={h} className={cx("px-3 py-2 font-medium", i >= 5 && i <= 7 && "text-right")}>{h}</th>))}</tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.orders.map((o) => (
                  <tr key={o.order_id}>
                    <td className="px-3 py-2"><Link className="font-medium text-navy-700 underline" href={`${base}/orders/${o.order_id}`}>{o.order_code}</Link></td>
                    <td className="px-3 py-2 whitespace-nowrap">{formatDate(o.date)}</td>
                    <td className="px-3 py-2">{o.type}</td>
                    <td className="px-3 py-2">{o.product}</td>
                    <td className="px-3 py-2">{o.stage}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{rs(o.amount)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{rs(o.received)}</td>
                    <td className={cx("px-3 py-2 text-right tabular-nums", Number(o.balance) > 0 && "font-semibold text-amber-700")}>{rs(o.balance)}</td>
                    <td className="px-3 py-2">{o.bill_id ? <Link className="text-navy-700 underline" href={`${base}/bills/${o.bill_id}`}>{o.bill_no}</Link> : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>

          <Card className="overflow-x-auto p-0">
            <h2 className="px-4 pt-3 text-base font-semibold text-slate-900">Ledger</h2>
            <table className="mt-2 w-full min-w-[760px] text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
                <tr>{["Date", "Reference", "Details", "Status", "Debit", "Credit", "Balance"].map((h, i) => (
                  <th key={h} className={cx("px-3 py-2 font-medium", i >= 4 && "text-right")}>{h}</th>))}</tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.entries.map((e, i) => (
                  <tr key={i} className={cx(e.kind === "bill" && Number(e.debit) === 0 && "text-slate-500")}>
                    <td className="px-3 py-2 whitespace-nowrap">{formatDate(e.date)}</td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {e.kind === "bill" && e.bill_id ? <Link className="text-navy-700 underline" href={`${base}/bills/${e.bill_id}`}>{e.ref}</Link>
                        : e.order_id ? <Link className="text-navy-700 underline" href={`${base}/orders/${e.order_id}`}>{e.ref}</Link> : e.ref}
                    </td>
                    <td className="px-3 py-2">{e.details}{e.note && <span className="text-xs text-amber-700"> ({e.note})</span>}</td>
                    <td className="px-3 py-2">
                      <Badge tone={e.status === "Cancelled" ? "red" : e.status === "Waiting for check" ? "amber" : "slate"}>{e.status}</Badge>
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{Number(e.debit) ? rs(e.debit) : ""}</td>
                    <td className="px-3 py-2 text-right tabular-nums text-emerald-700">{Number(e.credit) ? rs(e.credit) : ""}</td>
                    <td className="px-3 py-2 text-right font-medium tabular-nums">{rs(e.balance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="px-4 py-2 text-xs text-slate-500">
              Orders are the amounts due; a bill made for an order is shown for reference. Bills made without an order count as due.
              Rejected payments and draft orders are left out.
            </p>
          </Card>
        </div>
      )}
    </>
  );
}

function Tile({ label, value, hint, strong }: { label: string; value: string; hint?: string; strong?: boolean }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cx("text-base font-semibold tabular-nums", strong ? "text-amber-700" : "text-slate-900")}>{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </div>
  );
}
