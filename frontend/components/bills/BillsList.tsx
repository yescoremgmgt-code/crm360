"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { UnbilledBox } from "@/components/orders/DashboardBoxes";
import { Alert, Badge, Button, Card, Field, PageHeader, SelectField, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { billsService, rupees, type BillMeta, type BillRow } from "@/services/bills";

export function BillsList({ base }: { base: string }) {
  const [meta, setMeta] = useState<BillMeta | null>(null);
  const [rows, setRows] = useState<BillRow[] | null>(null);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [business, setBusiness] = useState("");
  const [status, setStatus] = useState("");
  const [btype, setBtype] = useState(""); // v2.88
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    billsService.meta().then(setMeta).catch(() => undefined);
  }, []);
  useEffect(() => {
    const t = setTimeout(() => {
      billsService.list({ q, business, status, start, end, page, bill_type: btype })
        .then((r) => { setRows(r.items); setTotal(r.total); setError(null); })
        .catch((e) => setError(errorMessage(e)));
    }, 250);
    return () => clearTimeout(t);
  }, [q, business, status, start, end, page, btype]);

  const shownTotal = (rows ?? []).filter((r) => r.status === "issued").reduce((a, r) => a + Number(r.grand_total), 0);

  return (
    <>
      <PageHeader
        title="Bills"
        subtitle="GST tax invoices made in Yes Print CRM 360"
        actions={meta?.can_make ? (
          <div className="flex flex-wrap gap-2">
            {meta.is_manager && (
              <Link href={`${base}/bills/other`}><Button variant="secondary">Record bill from other software</Button></Link>
            )}
            <Link href={`${base}/bills/new`}><Button><Plus className="mr-1 h-4 w-4" aria-hidden /> New bill</Button></Link>
          </div>
        ) : undefined}
      />
      <UnbilledBox />
      <Card className="mb-4 p-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <Field label="Search" name="bq" placeholder="Bill no (new or old), customer, GSTIN" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          <SelectField label="Business" name="bb" value={business} onChange={(v) => { setBusiness(v); setPage(1); }}
            options={[{ value: "", label: "All" }, ...(meta?.businesses ?? []).map((b) => ({ value: b.key, label: b.label }))]} />
          <SelectField label="Type" name="bty" value={btype} onChange={(v) => { setBtype(v); setPage(1); }}
            options={[{ value: "", label: "All" }, { value: "printing", label: "Printing" }, { value: "digital", label: "Digital Marketing" }]} />
          <SelectField label="Status" name="bs" value={status} onChange={(v) => { setStatus(v); setPage(1); }}
            options={[{ value: "", label: "All" }, { value: "issued", label: "Issued" }, { value: "cancelled", label: "Cancelled" }]} />
          <Field label="From" name="bf" type="date" value={start} onChange={(e) => { setStart(e.target.value); setPage(1); }} />
          <Field label="To" name="bt" type="date" value={end} onChange={(e) => { setEnd(e.target.value); setPage(1); }} />
        </div>
      </Card>
      {error && <Alert>{error}</Alert>}
      {!rows ? (
        <Spinner />
      ) : rows.length === 0 ? (
        <Card className="p-8 text-center text-sm text-slate-500">No bills yet.</Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-4 py-2">Bill no</th>
                <th className="px-4 py-2">Date</th>
                <th className="px-4 py-2">Customer</th>
                <th className="px-4 py-2">Business · type</th>
                <th className="px-4 py-2">Order</th>
                <th className="px-4 py-2 text-right">Amount</th>
                <th className="px-4 py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50">
                  <td className="px-4 py-2"><Link href={`${base}/bills/${r.id}`} className="font-mono text-navy-700 hover:underline">{r.invoice_no}</Link>
                    {r.old_invoice_no && <span className="block text-[11px] text-slate-400">was {r.old_invoice_no}</span>}
                    {r.source === "other" && <span className="block text-[11px] text-amber-700">other software</span>}</td>
                  <td className="px-4 py-2 whitespace-nowrap">{formatDate(r.invoice_date)}</td>
                  <td className="px-4 py-2">{r.customer_company || r.customer_name}</td>
                  <td className="px-4 py-2">{r.business_label}
                    <span className={`block text-[11px] ${r.bill_type === "digital" ? "text-violet-600" : "text-slate-400"}`}>{r.bill_type === "digital" ? "Digital Marketing" : "Printing"}</span></td>
                  <td className="px-4 py-2">{r.order_id ? <Link href={`${base}/orders/${r.order_id}`} className="font-mono text-xs text-navy-700 hover:underline">{r.order_code}</Link> : "—"}</td>
                  <td className={`px-4 py-2 text-right tabular-nums ${r.status === "cancelled" ? "text-slate-400 line-through" : ""}`}>{rupees(r.grand_total)}</td>
                  <td className="px-4 py-2"><Badge tone={r.status === "issued" ? "green" : "red"}>{r.status === "issued" ? "Issued" : "Cancelled"}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-4 py-2 text-xs text-slate-500">
            <span>{total} bill{total === 1 ? "" : "s"} · issued on this page: {rupees(shownTotal)}</span>
            <div className="flex gap-2">
              <Button variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
              <Button variant="ghost" disabled={page * 25 >= total} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          </div>
        </Card>
      )}
    </>
  );
}
