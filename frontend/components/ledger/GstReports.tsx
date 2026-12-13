"use client";

import { Download, FileJson, FileSpreadsheet } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Alert, Card, PageHeader, SelectField, Spinner, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

/** v2.54: GST reports from the bills — the Boss, Satish and Lalan. */
interface Options { businesses: { key: string; label: string; gstin: string | null }[]; reports: { key: string; label: string }[] }
interface Summary {
  business: string; gstin: string | null; bills: number; cancelled: number; taxable: string; cgst: string; sgst: string;
  igst: string; tax: string; value: string; no_hsn: number;
  groups: Record<"b2b" | "b2cl" | "b2cs", { count: number; taxable: string; value: string }>;
}

const iso = (d: Date) => d.toLocaleDateString("en-CA");
const rs = (v: string | number) => `₹${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const HINTS: Record<string, string> = {
  gstr1: "All GSTR-1 tables in one Excel file — for your CA or the offline tool.",
  gstr1_json: "Upload file for the GST portal / offline tool. One month only. Check it in the offline tool before filing.",
  gstr3b: "Totals for GSTR-3B: outward taxable supplies and inter-state sales to unregistered buyers.",
};

export function GstReports() {
  const now = new Date();
  const [opts, setOpts] = useState<Options | null>(null);
  const [business, setBusiness] = useState("yes_print");
  const [month, setMonth] = useState(iso(new Date(now.getFullYear(), now.getMonth() - 1, 1)).slice(0, 7));
  const [custom, setCustom] = useState(false);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [sum, setSum] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api<Options>("/gst-reports/options").then(setOpts).catch((e) => setError(errorMessage(e))); }, []);
  const range = useMemo(() => {
    if (custom && start && end) return { start, end };
    const [y, m] = month.split("-").map(Number);
    return { start: iso(new Date(y, m - 1, 1)), end: iso(new Date(y, m, 0)) };
  }, [custom, start, end, month]);
  useEffect(() => {
    setSum(null); setError(null);
    api<Summary>(`/gst-reports/summary?business=${business}&start=${range.start}&end=${range.end}`)
      .then(setSum).catch((e) => setError(errorMessage(e)));
  }, [business, range]);

  const href = (r: string) => `/api/gst-reports/download?business=${business}&start=${range.start}&end=${range.end}&report=${r}`;
  const oneMonth = range.start.slice(0, 7) === range.end.slice(0, 7);

  return (
    <>
      <PageHeader title="GST reports" subtitle="Made from the bills in the CRM. Cancelled bills are left out of the totals." />
      {!opts && !error ? <Spinner /> : (
        <Card className="mb-4 p-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <SelectField label="Business (GSTIN)" name="gst-business" value={business} onChange={setBusiness}
              options={(opts?.businesses ?? []).map((b) => ({ value: b.key, label: `${b.label}${b.gstin ? ` · ${b.gstin}` : ""}` }))} />
            {!custom ? (
              <div>
                <label htmlFor="gst-month" className="mb-1.5 block text-sm font-medium text-slate-700">Month</label>
                <input id="gst-month" type="month" value={month} onChange={(e) => setMonth(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label htmlFor="gst-start" className="mb-1.5 block text-sm font-medium text-slate-700">From</label>
                  <input id="gst-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} className="w-full rounded-lg border border-slate-300 px-2 py-2 text-sm" />
                </div>
                <div>
                  <label htmlFor="gst-end" className="mb-1.5 block text-sm font-medium text-slate-700">To</label>
                  <input id="gst-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} className="w-full rounded-lg border border-slate-300 px-2 py-2 text-sm" />
                </div>
              </div>
            )}
            <label className="flex items-end gap-2 pb-2 text-sm text-slate-700">
              <input type="checkbox" checked={custom} onChange={(e) => {
                setCustom(e.target.checked);
                if (e.target.checked) { setStart(range.start); setEnd(range.end); }
              }} />
              Choose dates (quarter, year…)
            </label>
          </div>
        </Card>
      )}
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}
      {sum && (
        <Card className="mb-4 p-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Tile label={`Bills${sum.cancelled ? ` (+${sum.cancelled} cancelled)` : ""}`} value={String(sum.bills)} />
            <Tile label="Taxable value" value={rs(sum.taxable)} />
            <Tile label="GST" value={rs(sum.tax)} hint={`CGST ${rs(sum.cgst)} · SGST ${rs(sum.sgst)} · IGST ${rs(sum.igst)}`} />
            <Tile label="Total value" value={rs(sum.value)} />
            <Tile label="B2B (with GSTIN)" value={`${sum.groups.b2b.count} · ${rs(sum.groups.b2b.taxable)}`} />
            <Tile label="B2C large" value={`${sum.groups.b2cl.count} · ${rs(sum.groups.b2cl.taxable)}`} />
            <Tile label="B2C small" value={`${sum.groups.b2cs.count} · ${rs(sum.groups.b2cs.taxable)}`} />
          </div>
          {sum.no_hsn > 0 && (
            <p className="mt-3 text-sm text-amber-700">{sum.no_hsn} bill line{sum.no_hsn === 1 ? " has" : "s have"} no HSN/SAC code — the HSN summary needs it. Edit those bills or set the default HSN in the billing details.</p>
          )}
        </Card>
      )}
      <Card className="divide-y divide-slate-100 p-0">
        {(opts?.reports ?? []).map((r) => {
          const json = r.key === "gstr1_json";
          const off = json && !oneMonth;
          return (
            <div key={r.key} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
              <div>
                <div className="text-sm font-medium text-slate-900">{r.label}</div>
                {(HINTS[r.key] || off) && <div className="text-xs text-slate-500">{off ? "Choose a single month for the JSON." : HINTS[r.key]}</div>}
              </div>
              <a href={off ? undefined : href(r.key)} aria-disabled={off}
                className={cx("inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm hover:bg-slate-50",
                  off && "pointer-events-none opacity-40")}>
                {json ? <FileJson className="h-4 w-4" /> : <FileSpreadsheet className="h-4 w-4" />}
                <Download className="h-3.5 w-3.5" /> {json ? "JSON" : "Excel"}
              </a>
            </div>
          );
        })}
      </Card>
      <p className="mt-3 text-xs text-slate-500">
        B2B = customer has a GSTIN. B2C large = no GSTIN, other state, bill above ₹1,00,000. B2C small = all other bills without a GSTIN.
        The HSN summary is split into B2B and B2C. Please have your CA check the reports before filing.
      </p>
    </>
  );
}

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="text-base font-semibold tabular-nums text-slate-900">{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </div>
  );
}
