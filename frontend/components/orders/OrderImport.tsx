"use client";

import { ArrowLeft, CheckCircle2, FileUp, Pencil, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { ImportEditModal, type CheckOut, type Draft } from "@/components/orders/ImportEditModal";
import { Alert, Badge, Button, Card, cx, PageHeader } from "@/components/ui";
import { api, apiUpload, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";

interface Row {
  index: number;
  filename: string;
  errors: string[];
  warnings: string[];
  old_order_no?: string | null;
  old_order_date?: string | null;
  due_date?: string | null;
  customer_name?: string | null;
  customer_phone?: string | null;
  order_by?: string | null;
  salesperson_id?: number | null;
  salesperson?: string | null;
  product?: string | null;
  quantity?: number | null;
  unit?: string | null;
  items?: number;
  amount_total?: string | number | null;
  advance?: string | number | null;
  lamination?: string | null;
  duplicate?: boolean;
  draft?: Draft; // v2.20: what the edit form starts from
}

interface Batch {
  token: string;
  rows: Row[];
}

interface Preview {
  token: string;
  rows: Row[];
  salespeople: { id: number; name: string }[];
}

const BATCH = 40; // files per upload (Cloudflare allows 100 MB per request)

const rs = (v: string | number | null | undefined) =>
  v === null || v === undefined || v === "" ? "—" : "₹" + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 });

/** Boss / management: import old "Sale Order" PDFs as old orders waiting for management review. */
export function OrderImport({ base }: { base: "/admin/orders" | "/employee/orders" }) {
  const [batches, setBatches] = useState<Batch[]>([]);
  const [people, setPeople] = useState<{ id: number; name: string }[]>([]);
  const [choice, setChoice] = useState<Record<string, number>>({}); // `${token}:${index}` → salesperson id
  const [skip, setSkip] = useState<Record<string, boolean>>({});
  const [reading, setReading] = useState<{ done: number; total: number } | null>(null);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ created: number; skipped: { filename: string; reason: string }[] } | null>(null);
  const [show, setShow] = useState<"all" | "problems">("all");
  // v2.20: corrections made before import (`${token}:${index}` → corrected values + what they look like)
  const [edits, setEdits] = useState<Record<string, { draft: Draft; summary: CheckOut }>>({});
  const [editing, setEditing] = useState<string | null>(null);

  async function choose(list: FileList | null) {
    if (!list || list.length === 0) return;
    const files = Array.from(list);
    setError(null);
    setResult(null);
    setBatches([]);
    setChoice({});
    setSkip({});
    setEdits({});
    // Zips go on their own; PDFs in groups.
    const groups: File[][] = [];
    let cur: File[] = [];
    for (const f of files) {
      if (f.name.toLowerCase().endsWith(".zip")) {
        groups.push([f]);
        continue;
      }
      cur.push(f);
      if (cur.length >= BATCH) {
        groups.push(cur);
        cur = [];
      }
    }
    if (cur.length) groups.push(cur);
    setReading({ done: 0, total: files.length });
    const out: Batch[] = [];
    let done = 0;
    try {
      for (const g of groups) {
        const form = new FormData();
        g.forEach((f) => form.append("files", f, f.name));
        const p = await apiUpload<Preview>("/orders/import/preview", form);
        out.push({ token: p.token, rows: p.rows });
        setPeople(p.salespeople);
        done += g.length;
        setReading({ done, total: files.length });
        setBatches([...out]);
      }
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setReading(null);
    }
  }

  const all = useMemo(() => batches.flatMap((b) => b.rows.map((r) => {
    const key = `${b.token}:${r.index}`;
    const ed = edits[key];
    // An edited row shows the corrected values and its reading problems are cleared.
    return ed
      ? { ...r, ...ed.summary, errors: [], warnings: [], edited: true, key, token: b.token }
      : { ...r, edited: false, key, token: b.token };
  })), [batches, edits]);
  const canEdit = (r: (typeof all)[number]) => !!r.draft && !r.errors.some((m) => m.startsWith("Not a PDF"));
  const spFor = (r: (typeof all)[number]) => choice[r.key] ?? r.salesperson_id ?? null;
  const willImport = all.filter((r) => r.errors.length === 0 && !skip[r.key] && spFor(r));
  const problems = all.filter((r) => r.errors.length > 0);
  const needSp = all.filter((r) => r.errors.length === 0 && !skip[r.key] && !spFor(r));
  const shown = show === "problems" ? all.filter((r) => r.errors.length > 0 || !spFor(r)) : all;
  const totalAmount = willImport.reduce((a, r) => a + Number(r.amount_total ?? 0), 0);

  async function doImport() {
    setImporting(true);
    setError(null);
    let created = 0;
    const skipped: { filename: string; reason: string }[] = [];
    try {
      for (const b of batches) {
        const salespeople: Record<number, number> = {};
        const sk: number[] = [];
        const ed: Record<number, Draft> = {};
        for (const r of b.rows) {
          const k = `${b.token}:${r.index}`;
          if (skip[k]) sk.push(r.index);
          else {
            if (choice[k]) salespeople[r.index] = choice[k];
            if (edits[k]) ed[r.index] = edits[k].draft;
          }
        }
        const res = await api<{ created: number; skipped: { filename: string; reason: string }[] }>("/orders/import/commit", {
          method: "POST",
          body: { token: b.token, salespeople, skip: sk, edits: ed },
        });
        created += res.created;
        skipped.push(...res.skipped);
      }
      setResult({ created, skipped });
      setBatches([]);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setImporting(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Import old orders"
        subtitle="From the billing software's Sale Order PDFs. Each one becomes an old order in its salesperson's account, waiting for management review."
        actions={
          <Link href={base} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            <ArrowLeft className="h-4 w-4" aria-hidden /> Sales orders
          </Link>
        }
      />

      <Card className="mb-4 p-5">
        <ul className="mb-4 list-disc space-y-1 pl-5 text-sm text-slate-600">
          <li>Old orders follow the normal steps (Satish / Lallan Sir assign the designer, then plate, production…), but get <b>no 30-minute call timer, no delay alerts</b> and are left out of performance reports.</li>
          <li>The salesperson comes from <b>&quot;Order By&quot;</b> on the PDF. The original PDF is attached to each order.</li>
          <li>Nothing is saved until you click <b>Import</b>. An order number that was already imported is skipped.</li>
          <li>If something was read wrongly (or a PDF couldn&apos;t be read), click <b>Edit</b> on that row to correct it, with the original PDF beside the form. Corrections are kept until you import or leave this page.</li>
        </ul>
        <label className={cx("inline-flex cursor-pointer items-center gap-2 rounded-lg bg-navy-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-navy-800", (reading || importing) && "pointer-events-none opacity-60")}>
          <FileUp className="h-4 w-4" aria-hidden /> Choose PDFs (or a zip)
          <input type="file" multiple accept=".pdf,.zip,application/pdf,application/zip" className="sr-only"
            onChange={(e) => { void choose(e.target.files); e.target.value = ""; }} />
        </label>
        {reading && <p className="mt-3 text-sm text-slate-600">Reading {reading.done} of {reading.total} files…</p>}
      </Card>

      {error && <div className="mb-4"><Alert>{error}</Alert></div>}

      {result && (
        <Card className="mb-4 p-5">
          <p className="flex items-center gap-2 text-base font-semibold text-emerald-700">
            <CheckCircle2 className="h-5 w-5" aria-hidden /> {result.created} old orders imported
          </p>
          <p className="mt-1 text-sm text-slate-600">
            They are waiting under <Link className="font-medium text-navy-700 underline" href={`${base}?scope=review&old=only`}>Needs review → Old orders</Link>.
          </p>
          {result.skipped.length > 0 && (
            <details className="mt-3 text-sm">
              <summary className="cursor-pointer text-amber-700">{result.skipped.length} skipped</summary>
              <ul className="mt-2 space-y-1 text-slate-600">
                {result.skipped.map((s, i) => <li key={i}><b>{s.filename}</b>: {s.reason}</li>)}
              </ul>
            </details>
          )}
        </Card>
      )}

      {all.length > 0 && (
        <Card>
          <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-4 py-3">
            <Badge tone="green">{willImport.length} ready</Badge>
            {needSp.length > 0 && <Badge tone="amber">{needSp.length} need a salesperson</Badge>}
            {problems.length > 0 && <Badge tone="red">{problems.length} can&apos;t be imported</Badge>}
            <span className="text-sm text-slate-500">Total {rs(totalAmount)}</span>
            <select value={show} onChange={(e) => setShow(e.target.value as "all" | "problems")} className="ml-auto rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm" aria-label="Show">
              <option value="all">Show all</option>
              <option value="problems">Show only ones to fix</option>
            </select>
            <Button onClick={() => void doImport()} loading={importing} disabled={willImport.length === 0 || !!reading}>
              Import {willImport.length} orders
            </Button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr>
                  <th className="px-3 py-2">Import</th>
                  <th className="px-3 py-2">Old no. / date</th>
                  <th className="px-3 py-2">Customer</th>
                  <th className="px-3 py-2">Product</th>
                  <th className="px-3 py-2 text-right">Amount / advance</th>
                  <th className="px-3 py-2">Salesperson</th>
                  <th className="px-3 py-2">Notes</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {shown.map((r) => {
                  const bad = r.errors.length > 0;
                  return (
                    <tr key={r.key} className={cx(bad ? "bg-red-50/50" : skip[r.key] ? "opacity-50" : r.edited ? "bg-emerald-50/60" : "")}>
                      <td className="px-3 py-2">
                        <input type="checkbox" disabled={bad} checked={!bad && !skip[r.key]} aria-label={`Import ${r.filename}`}
                          onChange={(e) => setSkip({ ...skip, [r.key]: !e.target.checked })} />
                      </td>
                      <td className="whitespace-nowrap px-3 py-2">
                        <div className="font-mono">{r.old_order_no ?? "—"}</div>
                        <div className="text-xs text-slate-500">{r.old_order_date ? formatDate(r.old_order_date) : ""}{r.due_date ? ` · due ${formatDate(r.due_date)}` : ""}</div>
                      </td>
                      <td className="px-3 py-2">
                        <div className="font-medium text-slate-900">{r.customer_name ?? "—"}</div>
                        <div className="text-xs text-slate-500">{r.customer_phone ?? "no phone"}</div>
                      </td>
                      <td className="px-3 py-2">
                        <div>{r.product ?? "—"}</div>
                        <div className="text-xs text-slate-500">
                          {r.quantity ? `${r.quantity.toLocaleString("en-IN")} ${r.unit ?? ""}` : ""}
                          {r.items && r.items > 1 ? ` · ${r.items} items` : ""}
                          {r.lamination ? ` · ${r.lamination} lamination` : ""}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                        <div>{rs(r.amount_total)}</div>
                        <div className="text-xs text-slate-500">adv {rs(r.advance)}</div>
                      </td>
                      <td className="px-3 py-2">
                        {bad ? (
                          <span className="text-xs text-slate-500">{r.order_by ?? ""}</span>
                        ) : (
                          <select
                            value={spFor(r) ?? ""}
                            onChange={(e) => setChoice({ ...choice, [r.key]: Number(e.target.value) })}
                            className={cx("rounded-lg border px-2 py-1 text-sm", spFor(r) ? "border-slate-300 bg-white" : "border-amber-400 bg-amber-50")}
                            aria-label={`Salesperson for ${r.filename}`}
                          >
                            <option value="">{`Order By: ${r.order_by ?? "?"} — choose`}</option>
                            {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                          </select>
                        )}
                      </td>
                      <td className="px-3 py-2 text-xs">
                        {r.edited && <div className="mb-0.5"><Badge tone="green">Edited</Badge></div>}
                        {r.errors.map((m, i) => <div key={i} className="text-red-700"><TriangleAlert className="mr-1 inline h-3 w-3" aria-hidden />{m}</div>)}
                        {r.warnings.map((m, i) => <div key={i} className="text-amber-700">{m}</div>)}
                        <div className="truncate text-slate-400" title={r.filename}>{r.filename}</div>
                      </td>
                      <td className="px-3 py-2 text-right">
                        {canEdit(r) && (
                          <button type="button" onClick={() => setEditing(r.key)}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50">
                            <Pencil className="h-3.5 w-3.5" aria-hidden /> {r.edited ? "Edit again" : bad ? "Fix" : "Edit"}
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {editing && (() => {
        const r = all.find((x) => x.key === editing);
        if (!r || !r.draft) return null;
        const start = edits[r.key]?.draft ?? r.draft;
        const otherNos = all.filter((x) => x.key !== r.key && !skip[x.key] && x.errors.length === 0 && x.old_order_no)
          .map((x) => String(x.old_order_no));
        return (
          <ImportEditModal token={r.token} index={r.index} filename={r.filename} draft={start} otherNos={otherNos}
            salesperson={spFor(r)} people={people} onSalesperson={(id) => setChoice((c) => ({ ...c, [r.key]: id }))}
            onClose={() => setEditing(null)}
            onSaved={(d, summary) => {
              setEdits((e) => ({ ...e, [r.key]: { draft: d, summary } }));
              setSkip((sk) => ({ ...sk, [r.key]: false }));
              setEditing(null);
            }} />
        );
      })()}
    </>
  );
}
