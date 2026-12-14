"use client";

import { CheckCircle2, FileSpreadsheet, Landmark, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { bankService, type BankOverview, type ReconPayment, type UploadResult } from "@/services/bank";
import { rupee } from "@/services/orders";

/** v2.10: upload the day's bank statement; payment proofs are matched by reference number + amount + date. */
export function BankReconcile({ base }: { base: "/admin" | "/employee" }) {
  const [data, setData] = useState<BankOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<UploadResult | null>(null);

  const load = useCallback(() => {
    bankService.overview().then(setData).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  async function upload(f: File | undefined) {
    if (!f) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await bankService.upload(f));
      load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Bank reconciliation" subtitle="Upload the day's bank statement. Payment proofs are matched by reference number, amount and date." />

      <Card className="mb-5 p-5">
        <div className="flex flex-wrap items-center gap-4">
          <label className={cx("inline-flex cursor-pointer items-center gap-2 rounded-lg bg-navy-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-navy-800", busy && "pointer-events-none opacity-60")}>
            <FileSpreadsheet className="h-4 w-4" aria-hidden /> {busy ? "Reading statement…" : "Upload bank statement"}
            <input type="file" accept=".xls,.xlsx,.csv" className="sr-only" onChange={(e) => { void upload(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
          <div className="text-sm text-slate-600">
            Two accounts: <b>YCE Industries</b> - the AU Bank statement from net banking (.xls / .xlsx / CSV); <b>Suraj Rai Chopra</b> - the
            Paytm UPI statement (Paytm app → Balance &amp; History → Download statement → Excel). Upload both. Uploading the same period
            again is fine: lines already read are skipped.
          </div>
        </div>
        {data && !data.uploaded_today && (
          <p className="mt-3 text-sm text-amber-700">No statement uploaded today yet.</p>
        )}
        {data?.covered_until && <p className="mt-1 text-xs text-slate-500">Statements cover up to {formatDate(data.covered_until)} for every account.</p>}
      </Card>

      {error && <div className="mb-4"><Alert>{error}</Alert></div>}

      {result && (
        <Card className="mb-5 p-5">
          <p className="text-base font-semibold text-slate-900">
            {result.statement.bank ?? "Bank"} ··· {result.statement.account_tail}: {result.statement.lines_read} credits ({rupee(result.statement.credits_total)}),
            {" "}{result.statement.lines_new} new
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Badge tone="green">{result.matched.length} payments confirmed</Badge>
            {result.flagged.length > 0 && <Badge tone="red">{result.flagged.length} not found in bank</Badge>}
          </div>
          {result.matched.length > 0 && <PaymentList title="Confirmed now" rows={result.matched} base={base} tone="green" />}
          {result.flagged.length > 0 && (
            <PaymentList title="Not found — the Boss, Satish, Lallan Sir and the salesperson were notified" rows={result.flagged} base={base} tone="red" />
          )}
        </Card>
      )}

      {!data ? (
        !error && <Spinner />
      ) : (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card className="p-5">
            <h2 className="mb-1 flex items-center gap-2 text-base font-semibold text-slate-900">
              <TriangleAlert className="h-4 w-4 text-red-600" aria-hidden /> Payments not found in bank <Badge tone="red">{data.flagged.length}</Badge>
            </h2>
            <p className="mb-2 text-xs text-slate-500">Proofs whose reference number and amount aren&apos;t in the statements. They stay unverified.</p>
            {data.flagged.length === 0 ? <p className="text-sm text-slate-500">None.</p> : <PaymentList rows={data.flagged} base={base} tone="red" />}
          </Card>

          <Card className="p-5">
            <h2 className="mb-1 flex items-center gap-2 text-base font-semibold text-slate-900">
              <Landmark className="h-4 w-4 text-slate-400" aria-hidden /> Money received with no proof <Badge tone="amber">{data.unclaimed.length}</Badge>
            </h2>
            <p className="mb-2 text-xs text-slate-500">Last 30 days · {rupee(data.unclaimed_total)}. No salesperson has added a proof with these references yet.</p>
            {data.unclaimed.length === 0 ? (
              <p className="text-sm text-slate-500">None.</p>
            ) : (
              <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto text-sm">
                {data.unclaimed.map((l) => (
                  <li key={l.id} className="py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold tabular-nums">{rupee(l.amount)}</span>
                      <span className="text-xs text-slate-500">{formatDate(l.txn_date)} · ···{l.account_tail}</span>
                    </div>
                    <div className="font-mono text-xs text-slate-600">{l.ref_no ?? "—"} · {l.kind.toUpperCase()}</div>
                    <div className="truncate text-xs text-slate-400" title={l.narration}>{l.narration}</div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="p-5 lg:col-span-2">
            <h2 className="mb-2 text-base font-semibold text-slate-900">Uploaded statements</h2>
            {data.statements.length === 0 ? (
              <p className="text-sm text-slate-500">No statements yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-slate-500">
                    <tr><th className="py-1 pr-3">Uploaded</th><th className="pr-3">Account</th><th className="pr-3">Period</th><th className="pr-3 text-right">Credits</th><th className="pr-3">New</th><th className="pr-3">Matched</th><th>Flagged</th></tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.statements.map((s) => (
                      <tr key={s.id}>
                        <td className="py-1.5 pr-3 whitespace-nowrap">{formatDateTime(s.uploaded_at)}<div className="text-xs text-slate-500">{s.uploaded_by}</div></td>
                        <td className="pr-3">{s.bank ?? "Bank"} ···{s.account_tail}</td>
                        <td className="pr-3 whitespace-nowrap">{s.period_from ? formatDate(s.period_from) : "—"}{s.period_to && s.period_to !== s.period_from ? ` – ${formatDate(s.period_to)}` : ""}</td>
                        <td className="pr-3 text-right tabular-nums">{s.lines_read} · {rupee(s.credits_total)}</td>
                        <td className="pr-3">{s.lines_new}</td>
                        <td className="pr-3 text-emerald-700">{s.matched}</td>
                        <td className={s.flagged ? "text-red-600" : ""}>{s.flagged}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

function PaymentList({ title, rows, base, tone }: { title?: string; rows: ReconPayment[]; base: string; tone: "green" | "red" }) {
  return (
    <div className="mt-3">
      {title && <div className="mb-1 text-xs font-medium text-slate-500">{title}</div>}
      <ul className="divide-y divide-slate-100 text-sm">
        {rows.map((p) => (
          <li key={p.payment_id} className="flex flex-wrap items-center gap-2 py-2">
            {tone === "green" ? <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden /> : <TriangleAlert className="h-4 w-4 text-red-600" aria-hidden />}
            <Link href={`${base}/orders/${p.order_id}`} className="font-mono text-xs text-navy-700 hover:underline">{p.order_code}</Link>
            <span className="font-semibold tabular-nums">{rupee(p.amount)}</span>
            <span className="text-xs text-slate-500">
              {p.customer_name} · {p.mode} · {p.bank_status === "no_reference" ? "no reference no." : `ref ${p.reference}`} · paid {formatDate(p.paid_on)}
              {p.salesperson ? ` · ${p.salesperson}` : ""}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
