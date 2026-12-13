"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { rupees } from "@/components/orders/ProductItems";
import { Alert, Badge, Button, Card, Field, PageHeader, SelectField, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { ESTIMATE_TONES, estimatesService, type EstimateMeta, type EstimateRow } from "@/services/estimates";

export function EstimatesList({ base }: { base: string }) {
  const [meta, setMeta] = useState<EstimateMeta | null>(null);
  const [rows, setRows] = useState<EstimateRow[] | null>(null);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [sp, setSp] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    estimatesService.meta().then(setMeta).catch(() => undefined);
  }, []);
  useEffect(() => {
    const t = setTimeout(() => {
      estimatesService.list({ q, status, salesperson_id: sp, page })
        .then((r) => { setRows(r.items); setTotal(r.total); setError(null); })
        .catch((e) => setError(errorMessage(e)));
    }, 250);
    return () => clearTimeout(t);
  }, [q, status, sp, page]);

  return (
    <>
      <PageHeader
        title="Estimates"
        subtitle="Quotations for customers. Download the PDF to send it on WhatsApp or email."
        actions={meta?.can_create ? (
          <Link href={`${base}/estimates/new`}><Button><Plus className="mr-1 h-4 w-4" aria-hidden /> New estimate</Button></Link>
        ) : undefined}
      />
      <Card className="mb-4 p-4">
        <div className={`grid gap-3 sm:grid-cols-2 ${meta?.sees_all ? "lg:grid-cols-3" : ""}`}>
          <Field label="Search" name="eq" placeholder="Estimate no, customer, phone, product" value={q}
            onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          <SelectField label="Status" name="es" value={status} onChange={(v) => { setStatus(v); setPage(1); }}
            options={[
              { value: "", label: "All" }, { value: "open", label: "Open (draft or sent)" }, { value: "draft", label: "Draft" },
              { value: "sent", label: "Sent" }, { value: "accepted", label: "Accepted" }, { value: "rejected", label: "Rejected" },
              { value: "expired", label: "Expired" },
            ]} />
          {meta?.sees_all && (
            <SelectField label="Salesperson" name="esp" value={sp} onChange={(v) => { setSp(v); setPage(1); }}
              options={[{ value: "", label: "Everyone" }, ...meta.salespeople.map((p) => ({ value: String(p.id), label: p.full_name }))]} />
          )}
        </div>
      </Card>
      {error && <Alert>{error}</Alert>}
      {!rows ? (
        <Spinner />
      ) : rows.length === 0 ? (
        <Card className="p-8 text-center text-sm text-slate-500">No estimates yet.</Card>
      ) : (
        <>
          <div className="space-y-2 sm:hidden">
            {rows.map((r) => (
              <Link key={r.id} href={`${base}/estimates/${r.id}`} className="block">
                <Card className="p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-sm text-navy-700">{r.estimate_code}</span>
                    <Badge tone={ESTIMATE_TONES[r.status]}>{r.status_label}</Badge>
                  </div>
                  <p className="mt-1 font-medium text-slate-900">{r.customer_company || r.customer_name}</p>
                  <p className="truncate text-sm text-slate-600">{r.products}</p>
                  <div className="mt-1 flex justify-between text-xs text-slate-500">
                    <span>{formatDate(r.estimate_date)} · valid till {formatDate(r.valid_until)}</span>
                    <b className="text-slate-900">{rupees(r.total)}</b>
                  </div>
                </Card>
              </Link>
            ))}
          </div>
          <Card className="hidden overflow-x-auto sm:block">
            <table className="w-full text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                <tr>
                  <th className="px-4 py-2">Estimate</th>
                  <th className="px-4 py-2">Date</th>
                  <th className="px-4 py-2">Customer</th>
                  <th className="px-4 py-2">Products</th>
                  {meta?.sees_all && <th className="px-4 py-2">Salesperson</th>}
                  <th className="px-4 py-2 text-right">Total</th>
                  <th className="px-4 py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((r) => (
                  <tr key={r.id} className="hover:bg-slate-50">
                    <td className="px-4 py-2"><Link href={`${base}/estimates/${r.id}`} className="font-mono text-navy-700 hover:underline">{r.estimate_code}</Link></td>
                    <td className="whitespace-nowrap px-4 py-2">{formatDate(r.estimate_date)}<div className="text-xs text-slate-400">till {formatDate(r.valid_until)}</div></td>
                    <td className="px-4 py-2">{r.customer_company || r.customer_name}<div className="text-xs text-slate-400">{r.customer_phone}</div></td>
                    <td className="max-w-[16rem] truncate px-4 py-2">{r.products}</td>
                    {meta?.sees_all && <td className="px-4 py-2">{r.salesperson?.full_name ?? "—"}</td>}
                    <td className="px-4 py-2 text-right tabular-nums">{rupees(r.total)}</td>
                    <td className="px-4 py-2">
                      <Badge tone={ESTIMATE_TONES[r.status]}>{r.status_label}</Badge>
                      {r.order_code && <div className="mt-0.5 font-mono text-xs text-slate-500">→ {r.order_code}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 px-1 text-xs text-slate-500">
            <span>{total} estimate{total === 1 ? "" : "s"}</span>
            <div className="flex gap-2">
              <Button variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
              <Button variant="ghost" disabled={page * 25 >= total} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          </div>
        </>
      )}
    </>
  );
}
