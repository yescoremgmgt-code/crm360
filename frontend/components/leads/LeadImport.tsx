"use client";

import { ArrowLeft, Download, Upload } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Alert, Badge, Button, Card, PageHeader } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { cplText, leadReportsService, rupees, type ImportPreview } from "@/services/leadReports";

/** Hitesh adds older lead records in one go: fill the Excel template, upload, check, import. */
export function LeadImport({ base }: { base: "/employee/lead-reports" }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function check(f: File) {
    setFile(f);
    setBusy("check");
    setError(null);
    setDone(null);
    setPreview(null);
    try {
      setPreview(await leadReportsService.importPreview(f));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  async function commit() {
    if (!preview) return;
    setBusy("save");
    setError(null);
    try {
      const days = preview.days.filter((d) => !d.exists).map((d) => ({ report_date: d.report_date, rows: d.data }));
      const r = await leadReportsService.importCommit(days);
      setDone(`Added ${r.saved_days} day${r.saved_days === 1 ? "" : "s"} of past records${r.skipped_days ? ` (${r.skipped_days} already existed and were skipped)` : ""}. The Boss has been notified.`);
      setPreview(null);
      setFile(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <>
      <PageHeader
        title="Add past lead records"
        subtitle="Enter older days in one go. They're saved as past records, not late reports."
        actions={
          <Link href={base} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            <ArrowLeft className="h-4 w-4" aria-hidden /> All reports
          </Link>
        }
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="mb-2 text-base font-semibold text-slate-900">1. Download the template</h2>
          <p className="mb-3 text-sm text-slate-600">
            One row per business and platform per 24-hour window. <b>From date</b> is the day the window starts: for 5 Nov 10 am to
            6 Nov 10 am, write 05-11-2026. Then <b>Business</b>, <b>Platform</b>
            (Meta, Google or Website, chosen from the list), <b>Leads</b>, <b>Amount spent</b>, and an optional campaign note. Delete
            the two example rows.
          </p>
          <a href={leadReportsService.templateUrl()} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            <Download className="h-4 w-4" aria-hidden /> Download Excel template
          </a>
          <p className="mt-3 text-xs text-slate-500">
            You can also paste numbers from Ads Manager exports into it. &quot;Facebook&quot; and &quot;Instagram&quot; are read as Meta.
          </p>
        </Card>
        <Card className="p-5">
          <h2 className="mb-2 text-base font-semibold text-slate-900">2. Upload the filled file</h2>
          <p className="mb-3 text-sm text-slate-600">
            Excel (.xlsx) or .csv, up to 5,000 rows. Nothing is saved until you check it and click Import.
          </p>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-navy-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-navy-800">
            <Upload className="h-4 w-4" aria-hidden /> {busy === "check" ? "Checking…" : file ? "Choose another file" : "Choose file"}
            <input type="file" accept=".xlsx,.csv" className="sr-only" onChange={(e) => e.target.files?.[0] && void check(e.target.files[0])} />
          </label>
          {file && <p className="mt-2 text-xs text-slate-500">{file.name}</p>}
        </Card>
      </div>

      {error && <div className="mt-4"><Alert>{error}</Alert></div>}
      {done && <div className="mt-4"><Alert tone="green">{done}</Alert></div>}

      {preview && (
        <Card className="mt-4 p-5">
          <h2 className="mb-2 text-base font-semibold text-slate-900">3. Check and import</h2>
          <p className="mb-3 text-sm text-slate-700">
            <b>{preview.new_days}</b> new day{preview.new_days === 1 ? "" : "s"} · Leads <b>{preview.totals.leads}</b> · Spent{" "}
            <b>{rupees(preview.totals.spend)}</b> · CPL <b>{cplText(preview.totals.spend, preview.totals.leads, preview.totals.cpl)}</b>
            {preview.skipped_days > 0 && <> · {preview.skipped_days} day{preview.skipped_days === 1 ? "" : "s"} already in Yes Print CRM 360 will be skipped</>}
          </p>
          {preview.error_count > 0 && (
            <div className="mb-3">
              <Alert tone="amber">
                {preview.error_count} row{preview.error_count === 1 ? "" : "s"} can&apos;t be imported and will be left out. Fix them in the file and upload again,
                or import the rest now:
                <ul className="mt-1 list-disc pl-5 text-xs">
                  {preview.errors.slice(0, 15).map((e) => <li key={e}>{e}</li>)}
                  {preview.errors.length > 15 && <li>…and {preview.error_count - 15} more</li>}
                </ul>
              </Alert>
            </div>
          )}
          <div className="max-h-96 overflow-auto rounded-lg border border-slate-200">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-slate-50">
                <tr className="text-left text-xs text-slate-500">
                  <th className="px-3 py-2 font-medium">Period (24 hours)</th>
                  <th className="px-3 py-2 text-right font-medium">Rows</th>
                  <th className="px-3 py-2 text-right font-medium">Leads</th>
                  <th className="px-3 py-2 text-right font-medium">Spent</th>
                  <th className="px-3 py-2 text-right font-medium">CPL</th>
                  <th className="px-3 py-2 font-medium" />
                </tr>
              </thead>
              <tbody>
                {preview.days.map((d) => (
                  <tr key={d.report_date} className="border-t border-slate-100">
                    <td className="whitespace-nowrap px-3 py-1.5">{d.period_label}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{d.rows}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{d.leads}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{rupees(d.spend)}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{cplText(d.spend, d.leads, d.cpl)}</td>
                    <td className="px-3 py-1.5">{d.exists ? <Badge tone="slate">Already exists: skipped</Badge> : <Badge tone="navy">New</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex justify-end">
            <Button loading={busy === "save"} disabled={!!busy || preview.new_days === 0} onClick={() => void commit()}>
              Import {preview.new_days} day{preview.new_days === 1 ? "" : "s"}
            </Button>
          </div>
        </Card>
      )}
    </>
  );
}
