"use client";

import { Pencil } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, cx, Field, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { ordersService, type PlateReport as Report } from "@/services/orders";

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
function month(offset: number): [string, string] {
  const n = new Date();
  const a = new Date(n.getFullYear(), n.getMonth() + offset, 1);
  const b = offset === 0 ? n : new Date(n.getFullYear(), n.getMonth() + offset + 1, 0);
  return [iso(a), iso(b)];
}

/** v2.112: plates made per plate vendor — from the plate e-mails (one total per e-mail) and plates marked sent by hand. */
export function PlateReport({ base }: { base: "/admin" | "/employee" }) {
  const [[start, end], setRange] = useState<[string, string]>(month(0));
  const [r, setR] = useState<Report | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [edit, setEdit] = useState<{ id: number; v: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    setErr(null);
    ordersService.plateReport(start, end).then(setR).catch((e) => setErr(errorMessage(e)));
  }, [start, end]);
  useEffect(() => { if (start && end) load(); }, [load, start, end]);

  async function save() {
    if (!edit) return;
    setBusy(true);
    try {
      await ordersService.fixPlates(edit.id, Number(edit.v));
      setEdit(null);
      load();
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const pill = "rounded-full border border-slate-300 bg-white px-3 py-1 text-sm text-slate-700 hover:bg-slate-50";
  return (
    <>
      <PageHeader title="Plates report" subtitle="Plates made by each plate vendor — the number the designer entered for each plate e-mail, and plates marked sent by hand. Use it to check the plate vendor's bill." />
      <Card className="mb-4 flex flex-wrap items-end gap-3 p-3">
        <div className="flex flex-wrap gap-1.5">
          <button type="button" className={pill} onClick={() => setRange(month(0))}>This month</button>
          <button type="button" className={pill} onClick={() => setRange(month(-1))}>Previous month</button>
        </div>
        <Field label="From" name="pr-start" type="date" value={start} max={end} onChange={(e) => setRange([e.target.value, end])} />
        <Field label="To" name="pr-end" type="date" value={end} min={start} onChange={(e) => setRange([start, e.target.value])} />
      </Card>
      {err && <div className="mb-3"><Alert>{err}</Alert></div>}
      {!r ? <Spinner /> : (
        <>
          <div className="mb-4 grid gap-3 sm:grid-cols-3">
            <Card className="p-4">
              <div className="text-xs text-slate-500">Total plates</div>
              <div className="text-3xl font-bold tabular-nums text-slate-900">{r.total_plates}</div>
              <div className="text-xs text-slate-500">{r.total_sends} e-mail(s) / entries</div>
            </Card>
            <Card className="p-4 sm:col-span-2">
              <div className="mb-1 text-xs text-slate-500">By plate vendor</div>
              {r.vendors.length === 0 ? <p className="text-sm text-slate-400">No plates in these dates.</p> : (
                <table className="w-full text-sm">
                  <tbody>
                    {r.vendors.map((v) => (
                      <tr key={v.vendor} className="border-t border-slate-100 first:border-0">
                        <td className="py-1 pr-2 font-medium text-slate-900">{v.vendor}</td>
                        <td className="py-1 pr-2 text-right text-xs text-slate-500">{v.sends} e-mail(s) · {v.jobs} job(s)</td>
                        <td className="py-1 text-right text-lg font-bold tabular-nums text-slate-900">{v.plates}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>
          <Card className="overflow-x-auto p-0">
            <table className="w-full min-w-[760px] text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                  <th className="px-3 py-2 font-medium">Sent</th>
                  <th className="px-3 py-2 font-medium">Plate vendor</th>
                  <th className="px-3 py-2 font-medium">Jobs</th>
                  <th className="px-3 py-2 font-medium">By</th>
                  <th className="px-3 py-2 text-right font-medium">Plates</th>
                </tr>
              </thead>
              <tbody>
                {r.sends.map((s) => (
                  <tr key={s.id} className={cx("border-b border-slate-100", s.failed && "opacity-50")}>
                    <td className="px-3 py-2 text-xs text-slate-600">{formatDateTime(s.sent_at)}</td>
                    <td className="px-3 py-2">{s.vendor}{s.manual && <span className="ml-1"><Badge tone="slate">by hand</Badge></span>}{s.failed && <span className="ml-1"><Badge tone="red">e-mail failed — not counted</Badge></span>}</td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap gap-x-2">
                        {s.orders.split(", ").map((c, i) => (
                          <Link key={c} href={`${base}/orders/${s.order_ids[i]}`} className="font-mono text-xs text-navy-700 hover:underline">{c}</Link>
                        ))}
                      </div>
                      {s.customers && <div className="text-xs text-slate-500">{s.customers}</div>}
                    </td>
                    <td className="px-3 py-2 text-xs text-slate-600">{s.by ?? "—"}</td>
                    <td className="px-3 py-2 text-right">
                      {edit?.id === s.id ? (
                        <span className="inline-flex items-center gap-1">
                          <input type="number" min={1} max={1000} value={edit.v} onChange={(e) => setEdit({ id: s.id, v: e.target.value })}
                            aria-label="Number of plates" className="w-20 rounded border border-slate-300 px-2 py-1 text-right" />
                          <Button loading={busy} disabled={!(Number(edit.v) >= 1)} onClick={() => void save()}>Save</Button>
                          <Button variant="ghost" onClick={() => setEdit(null)}>✕</Button>
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1">
                          <b className="tabular-nums">{s.plates}</b>
                          {!s.failed && (
                            <button type="button" aria-label="Correct the number of plates" title="Correct" onClick={() => setEdit({ id: s.id, v: String(s.plates) })}
                              className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"><Pencil className="h-3.5 w-3.5" aria-hidden /></button>
                          )}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
                {r.sends.length === 0 && <tr><td colSpan={5} className="px-3 py-6 text-center text-slate-400">Nothing in these dates.</td></tr>}
              </tbody>
            </table>
          </Card>
        </>
      )}
    </>
  );
}
