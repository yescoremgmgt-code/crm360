"use client";

/** v2.76: "Ready to send plate" — tick jobs, attach their CDR files, choose the plate vendor (gets the e-mail)
 * and the printer (v2.77: recorded in the CRM only, one for all ticked jobs), send one e-mail. */
import { Mail, Paperclip, RefreshCw, Send } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Alert, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { ordersService, vendorsService, type PlateReadyJob, type Vendor } from "@/services/orders";

const mb = (n: number) => `${(n / 1024 / 1024).toFixed(1)} MB`;

export function PlateReady({ base }: { base: "/admin" | "/employee" }) {
  const [jobs, setJobs] = useState<PlateReadyJob[] | null>(null);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [picked, setPicked] = useState<Record<number, File[]>>({});
  const [ticked, setTicked] = useState<number[]>([]);
  const [vendorId, setVendorId] = useState("");
  const [printerId, setPrinterId] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const load = useCallback(() => {
    ordersService.plateReady().then((js) => {
      setJobs(js);
      // v2.78: opened from an order's "Send plate by e-mail" — tick that job
      const want = Number(new URLSearchParams(window.location.search).get("order"));
      if (want && js.some((j) => j.id === want)) setTicked((t) => (t.includes(want) ? t : [...t, want]));
    }).catch((e) => setErr(errorMessage(e)));
  }, []);
  useEffect(() => {
    load();
    vendorsService.list().then((v) => setVendors(v.filter((x) => x.is_active).sort((a, b) => a.name.localeCompare(b.name))))
      .catch(() => undefined);
  }, [load]);

  const plateVendors = vendors.filter((v) => v.services.includes("plate"));
  const withEmail = plateVendors.filter((v) => !!v.email);
  const printers = vendors.filter((v) => v.services.includes("printing"));
  const total = useMemo(() => ticked.reduce((a, id) => a + (picked[id] ?? []).reduce((b, f) => b + f.size, 0), 0), [ticked, picked]);
  // v2.97: a linked pair shares one CDR — enough when its partner is ticked with a file
  const pairOf = (id: number) => jobs?.find((j) => j.id === id)?.pair_id ?? null;
  const missing = ticked.filter((id) => !(picked[id] ?? []).length
    && !(pairOf(id) && ticked.includes(pairOf(id)!) && (picked[pairOf(id)!] ?? []).length));
  const toggle = (id: number) => setTicked((t) => (t.includes(id) ? t.filter((x) => x !== id) : [...t, id]));

  async function send() {
    setErr(null);
    setDone(null);
    if (!ticked.length) { setErr("Tick at least one job."); return; }
    if (missing.length) { setErr("Attach the CDR file for every ticked job."); return; }
    if (!vendorId) { setErr("Choose the plate vendor."); return; }
    if (!printerId) { setErr("Choose the printer."); return; }
    if (total > 195 * 1024 * 1024) { setErr("Over 200 MB in one send — send fewer jobs at a time."); return; }
    const v = vendors.find((x) => String(x.id) === vendorId);
    const pr = vendors.find((x) => String(x.id) === printerId);
    if (!window.confirm(`E-mail ${ticked.length} job(s) to ${v?.name} (${v?.email})?\nPrinter: ${pr?.name}`)) return;
    const form = new FormData();
    form.append("order_ids", ticked.join(","));
    form.append("vendor_id", vendorId);
    form.append("printer_id", printerId);
    if (note.trim()) form.append("note", note.trim());
    ticked.forEach((id) => (picked[id] ?? []).forEach((f) => form.append(`cdr_${id}`, f)));
    setBusy(true);
    try {
      const r = await ordersService.plateSend(form);
      setDone(`Sent ${r.sent} job(s) to ${r.to} · printer ${r.printer}` + (r.drive_links ? ` · ${r.drive_links} big file(s) shared by Google Drive link` : "") + ".");
      setTicked([]);
      setPicked({});
      setNote("");
      load();
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Ready to send plate" subtitle="Final copies approved by Lallan Sir. Tick the jobs, attach their CDR files, choose the plate vendor and the printer, and send." />
      {err && <div className="mb-3"><Alert>{err}</Alert></div>}
      {done && <div className="mb-3"><Alert tone="green">{done}</Alert></div>}
      {!jobs ? <Spinner /> : jobs.length === 0 ? (
        <Card className="p-6 text-center text-sm text-slate-500">No jobs waiting. Approved final copies appear here.</Card>
      ) : (
        <>
          <Card>
            <ul className="divide-y divide-slate-100">
              {jobs.map((j) => {
                const on = ticked.includes(j.id);
                const files = picked[j.id] ?? [];
                return (
                  <li key={j.id} className={cx("flex flex-wrap items-start gap-3 px-4 py-3", on && "bg-navy-50/50")}>
                    <input type="checkbox" checked={on} onChange={() => toggle(j.id)} className="mt-1 h-4 w-4" aria-label={`Select ${j.order_code}`} />
                    <div className="min-w-[220px] flex-1">
                      <div className="text-sm">
                        <Link href={`${base}/orders/${j.id}`} className="font-mono font-semibold text-navy-700 hover:underline">{j.order_code}</Link>
                        <span className="ml-2 text-slate-700">{j.customer_company || j.customer_name}</span>
                      </div>
                      <ul className="mt-0.5 text-xs text-slate-600">{j.products.map((p, i) => <li key={i}>{p}</li>)}</ul>
                      {j.pair_id && <p className="mt-0.5 text-[11px] font-semibold text-indigo-700">One plate with {jobs?.find((x) => x.id === j.pair_id)?.order_code ?? "its linked order"} — one CDR is enough for both</p>}
                    </div>
                    {on && (
                      <label className={cx("flex cursor-pointer items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs",
                        files.length ? "border-emerald-300 bg-emerald-50 text-emerald-800" : "border-amber-300 bg-amber-50 text-amber-800")}>
                        <Paperclip className="h-3.5 w-3.5" aria-hidden />
                        {files.length ? `${files.length} file(s) · ${mb(files.reduce((a, f) => a + f.size, 0))}` : "Attach CDR"}
                        <input type="file" multiple className="hidden"
                          onChange={(e) => setPicked((p) => ({ ...p, [j.id]: Array.from(e.target.files ?? []) }))} />
                      </label>
                    )}
                  </li>
                );
              })}
            </ul>
          </Card>

          <Card className="mt-3 space-y-3 p-4">
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span><b>{ticked.length}</b> job(s) ticked · files {mb(total)}</span>
              <button type="button" onClick={load} className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800">
                <RefreshCw className="h-3.5 w-3.5" /> Refresh
              </button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-sm">
                <span className="mb-1 block font-medium text-slate-700">Plate vendor (gets the e-mail)</span>
                <select value={vendorId} onChange={(e) => setVendorId(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="">Choose…</option>
                  {withEmail.map((v) => <option key={v.id} value={v.id}>{v.name} — {v.email}</option>)}
                </select>
                {plateVendors.length > withEmail.length && (
                  <span className="mt-1 block text-xs text-slate-500">
                    {plateVendors.length - withEmail.length} plate vendor(s) have no e-mail and are hidden — add it in Vendors.
                  </span>
                )}
              </label>
              <label className="block text-sm">
                <span className="mb-1 block font-medium text-slate-700">Printer (for all ticked jobs)</span>
                <select value={printerId} onChange={(e) => setPrinterId(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="">Choose…</option>
                  {printers.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
                </select>
                <span className="mt-1 block text-xs text-slate-500">Recorded in the CRM as the printing vendor; not in the e-mail. Different printers → separate sends.</span>
              </label>
            </div>
            <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000}
              placeholder="Note for the printer (optional)" className="w-full rounded-lg border border-slate-300 p-2 text-sm" />
            <p className="flex items-start gap-1.5 text-xs text-slate-500">
              <Mail className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
              Sent from the company Gmail. Files that don&apos;t fit Gmail&apos;s 25 MB limit go to the company Google Drive and
              the e-mail carries their link. CDR files are not saved in the CRM. Up to 200 MB per send.
            </p>
            <Button loading={busy} onClick={() => void send()} disabled={!ticked.length}>
              <Send className="mr-1 h-4 w-4" aria-hidden /> Send to plate vendor
            </Button>
          </Card>
        </>
      )}
    </>
  );
}
