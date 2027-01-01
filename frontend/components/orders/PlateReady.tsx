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
  const [progress, setProgress] = useState<string | null>(null); // v2.105
  // v2.109: "Direct to printer" — no-plate jobs, the e-mail goes to the printer
  const [direct, setDirect] = useState(false);
  const [plates, setPlates] = useState(""); // v2.112: one total for the whole e-mail
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("direct") === "1") setDirect(true);
  }, []);

  const load = useCallback(() => {
    ordersService.plateReady(direct).then((js) => {
      setJobs(js);
      // v2.78: opened from an order's "Send plate by e-mail" — tick that job
      const want = Number(new URLSearchParams(window.location.search).get("order"));
      if (want && js.some((j) => j.id === want)) setTicked((t) => (t.includes(want) ? t : [...t, want]));
    }).catch((e) => setErr(errorMessage(e)));
  }, [direct]);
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
  const groupOf = (id: number) => jobs?.find((j) => j.id === id)?.group_id ?? null; // v2.109: one file per print group
  const groupHasFile = (id: number) => !!groupOf(id) && ticked.some((x) => x !== id && groupOf(x) === groupOf(id) && (picked[x] ?? []).length);
  const missing = ticked.filter((id) => !(picked[id] ?? []).length
    && !(pairOf(id) && ticked.includes(pairOf(id)!) && (picked[pairOf(id)!] ?? []).length) && !groupHasFile(id));
  const printersWithEmail = printers.filter((v) => !!v.email);
  const toggle = (id: number) => setTicked((t) => (t.includes(id) ? t.filter((x) => x !== id) : [...t, id]));

  async function send() {
    setErr(null);
    setDone(null);
    if (!ticked.length) { setErr("Tick at least one job."); return; }
    if (missing.length) { setErr(`Attach the ${direct ? "print" : "CDR"} file for every ticked job.`); return; }
    if (!direct && !vendorId) { setErr("Choose the plate vendor."); return; }
    if (!direct && !(Number(plates) >= 1)) { setErr("Enter the number of plates for this e-mail."); return; }
    if (!printerId) { setErr("Choose the printer."); return; }
    if (ticked.some((id) => (picked[id] ?? []).some((f) => f.size > 500 * 1024 * 1024))) { setErr("A file is over 500 MB — share it by Drive instead."); return; }
    const v = vendors.find((x) => String(x.id) === vendorId);
    const pr = vendors.find((x) => String(x.id) === printerId);
    if (!window.confirm(direct ? `E-mail ${ticked.length} job(s) straight to the printer ${pr?.name} (${pr?.email})?`
      : `E-mail ${ticked.length} job(s) to ${v?.name} (${v?.email})?\nPrinter: ${pr?.name}\nTotal plates: ${plates}`)) return;
    setBusy(true);
    try {
      // v2.105: 1. upload every file in 4 MB pieces (each piece retried up to 4 times), with progress
      const files: Record<number, string[]> = {};
      let sent = 0;
      for (const id of ticked) {
        for (const f of picked[id] ?? []) {
          const start = await ordersService.plateUploadStart(f.name, f.size);
          const step = start.chunk || 4 * 1024 * 1024;
          let off = 0;
          while (off < f.size) {
            const piece = f.slice(off, Math.min(off + step, f.size));
            let tries = 0;
            for (;;) {
              try {
                const r = await ordersService.plateUploadChunk(start.id, off, piece);
                off = r.received;
                break;
              } catch (e) {
                if (++tries >= 4) throw e;
                await new Promise((res) => setTimeout(res, 1500 * tries));
              }
            }
            setProgress(`Uploading ${f.name}: ${Math.round((off / f.size) * 100)}% · ${mb(sent + off)} of ${mb(total)}`);
          }
          sent += f.size;
          (files[id] ??= []).push(start.id);
        }
      }
      // 2. send in the background (big files go to Google Drive), check every 2 seconds
      setProgress("Sending the e-mail… big files are being put on Google Drive (this can take a minute).");
      const { job_id } = await ordersService.plateSendUploaded({
        order_ids: ticked, vendor_id: direct ? 0 : Number(vendorId), printer_id: Number(printerId), note: note.trim() || null, files,
        direct, plates: direct ? null : Number(plates),
      });
      const began = Date.now();
      for (;;) {
        await new Promise((res) => setTimeout(res, 2000));
        let j;
        try { j = await ordersService.plateSendJob(job_id); } catch { continue; }
        if (j.status === "done" && j.result) {
          const r = j.result;
          setDone(`Sent ${r.sent} job(s) to ${r.to} · printer ${r.printer}` + (r.drive_links ? ` · ${r.drive_links} big file(s) shared by Google Drive link` : "") + ".");
          break;
        }
        if (j.status === "error") throw new Error(j.message || "Sending failed.");
        if (Date.now() - began > 20 * 60 * 1000) throw new Error("Still sending after 20 minutes — check the order timeline before trying again.");
      }
      setTicked([]);
      setPlates("");
      setPicked({});
      setNote("");
      load();
    } catch (e) {
      setErr(e instanceof TypeError ? "The connection dropped while uploading — press Send again (nothing was sent)."
        : e instanceof Error && !(e as { status?: number }).status && e.message ? e.message : errorMessage(e));
    } finally {
      setBusy(false);
      setProgress(null);
    }
  }

  return (
    <>
      <PageHeader title="Ready to send plate" subtitle={direct
        ? "No-plate jobs whose final copy Lallan Sir approved. Tick the jobs, attach their print files, choose the printer and send — the e-mail goes straight to the printer."
        : "Final copies approved by Lallan Sir. Tick the jobs, attach their CDR files, choose the plate vendor and the printer, and send."} />
      <div className="mb-3 inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm" role="tablist" aria-label="Send to">
        {([[false, "Plate vendor"], [true, "Direct to printer (no plate)"]] as const).map(([d, l]) => (
          <button key={String(d)} type="button" role="tab" aria-selected={direct === d}
            onClick={() => { setDirect(d); setTicked([]); setPicked({}); setJobs(null); setErr(null); setDone(null); }}
            className={cx("rounded-md px-3 py-1.5 font-medium", direct === d ? (d ? "bg-teal-700 text-white" : "bg-navy-900 text-white") : "text-slate-600 hover:bg-slate-50")}>{l}</button>
        ))}
      </div>
      {err && <div className="mb-3"><Alert>{err}</Alert></div>}
      {done && <div className="mb-3"><Alert tone="green">{done}</Alert></div>}
      {progress && <div className="mb-3"><Alert tone="amber">{progress}</Alert></div>}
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
                      {j.second_ok === false && (
                        <p className="mt-0.5 text-[11px] font-semibold text-amber-700">
                          No 2nd payment proof — can&apos;t be sent yet.{" "}
                          {j.can_waive_second ? (
                            <button type="button" className="underline" onClick={async () => {
                              const why = window.prompt(`Allow ${j.order_code} without a 2nd payment proof? Why (e.g. client paid 50% with the advance):`);
                              if (!why || why.trim().length < 3) return;
                              try { await ordersService.waiveSecond(j.id, why.trim()); load(); } catch (e) { setErr(errorMessage(e)); }
                            }}>Allow without 2nd payment</button>
                          ) : "Ask the Boss or Lallan Sir to allow it."}
                        </p>
                      )}
                      {j.group_id && <p className="mt-0.5 text-[11px] font-semibold text-teal-700">One print job with {jobs?.filter((x) => x.group_id === j.group_id && x.id !== j.id).map((x) => x.order_code).join(", ") || "its group"} — one file set is enough for the group</p>}
                    </div>
                    {on && (
                      <label className={cx("flex cursor-pointer items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs",
                        files.length ? "border-emerald-300 bg-emerald-50 text-emerald-800" : "border-amber-300 bg-amber-50 text-amber-800")}>
                        <Paperclip className="h-3.5 w-3.5" aria-hidden />
                        {files.length ? `${files.length} file(s) · ${mb(files.reduce((a, f) => a + f.size, 0))}` : direct ? "Attach print file" : "Attach CDR"}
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
            {direct ? (
              <label className="block text-sm">
                <span className="mb-1 block font-medium text-slate-700">Printer (gets the e-mail)</span>
                <select value={printerId} onChange={(e) => setPrinterId(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="">Choose…</option>
                  {printersWithEmail.map((v) => <option key={v.id} value={v.id}>{v.name} — {v.email}</option>)}
                </select>
                {printers.length > printersWithEmail.length && (
                  <span className="mt-1 block text-xs text-slate-500">
                    {printers.length - printersWithEmail.length} printer(s) have no e-mail and are hidden — add it in Vendors.
                  </span>
                )}
                <span className="mt-1 block text-xs text-slate-500">After sending, each job goes to Production with no plate, and this printer is set for printing.</span>
              </label>
            ) : (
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
              {/* v2.112 */}
              <label className="block text-sm">
                <span className="mb-1 block font-medium text-slate-700">No. of plates (total for this e-mail) *</span>
                <input type="number" min={1} max={1000} step={1} inputMode="numeric" value={plates} onChange={(e) => setPlates(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" placeholder="e.g. 8" />
                <span className="mt-1 block text-xs text-slate-500">For the internal record and the Plates report — not in the e-mail.</span>
              </label>
            </div>
            )}
            <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000}
              placeholder="Note for the printer (optional)" className="w-full rounded-lg border border-slate-300 p-2 text-sm" />
            <p className="flex items-start gap-1.5 text-xs text-slate-500">
              <Mail className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
              Sent from the company Gmail. Files that don&apos;t fit Gmail&apos;s 25 MB limit go to the company Google Drive and
              the e-mail carries their link. CDR files are not saved in the CRM. Big files upload in pieces with a progress bar; up to 500 MB per file.
            </p>
            <Button loading={busy} onClick={() => void send()} disabled={!ticked.length || (!direct && !(Number(plates) >= 1))}>
              <Send className="mr-1 h-4 w-4" aria-hidden /> {direct ? "Send to printer" : "Send to plate vendor"}
            </Button>
          </Card>
        </>
      )}
    </>
  );
}
