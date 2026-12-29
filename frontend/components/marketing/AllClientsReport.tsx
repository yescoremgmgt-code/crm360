"use client";

/* v2.66: one marketing report for all clients, for chosen dates (ad spend, funds, deliverables). */

import { Download } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Button, Modal, Spinner, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type Row = {
  client_id: number; client: string; handlers: string[];
  spend_meta: string; spend_google: string; spend_other: string; spend: string; added: string; fees: string; service: string; budget: string; left: string; to_collect: string;
  balance: string | null; low?: boolean; post: number; reel: number; blog: number; shoot: number; seo: number; campaigns: number;
};
type Report = { start: string; end: string; rows: Row[]; totals: Omit<Row, "client_id" | "client" | "handlers"> & { clients: number } };

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const money = (v: string | null | undefined) =>
  v == null ? "—" : `₹${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;

function presets() {
  const t = new Date();
  const first = new Date(t.getFullYear(), t.getMonth(), 1);
  const lastStart = new Date(t.getFullYear(), t.getMonth() - 1, 1);
  const lastEnd = new Date(t.getFullYear(), t.getMonth(), 0);
  const week = new Date(t);
  week.setDate(t.getDate() - 6);
  return [
    { label: "This month", start: iso(first), end: iso(t) },
    { label: "Last month", start: iso(lastStart), end: iso(lastEnd) },
    { label: "Last 7 days", start: iso(week), end: iso(t) },
  ];
}

export function AllClientsReport({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [start, setStart] = useState(presets()[0].start);
  const [end, setEnd] = useState(presets()[0].end);
  const [data, setData] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !start || !end) return;
    setLoading(true);
    setError(null);
    api<Report>(`/marketing/all-report?start=${start}&end=${end}`)
      .then(setData)
      .catch((e) => { setData(null); setError(errorMessage(e)); })
      .finally(() => setLoading(false));
  }, [open, start, end]);

  const qs = `?start=${start}&end=${end}`;
  const t = data?.totals;
  return (
    <Modal open={open} onClose={onClose} title="Marketing report — all clients" size="xl"
      footer={
        <div className="flex flex-wrap justify-end gap-2">
          <a href={`/api/marketing/all-report.xlsx${qs}`}><Button variant="secondary"><Download className="mr-1 h-4 w-4" />Excel</Button></a>
          <a href={`/api/marketing/all-report.pdf${qs}`}><Button variant="secondary"><Download className="mr-1 h-4 w-4" />PDF</Button></a>
          <Button onClick={onClose}>Close</Button>
        </div>
      }>
      <div className="mb-3 flex flex-wrap items-end gap-2">
        <label className="text-sm text-slate-600">From
          <input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)}
            className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
        </label>
        <label className="text-sm text-slate-600">To
          <input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)}
            className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
        </label>
        {presets().map((p) => (
          <button key={p.label} onClick={() => { setStart(p.start); setEnd(p.end); }}
            className={cx("rounded-full border px-3 py-1 text-xs", start === p.start && end === p.end
              ? "border-navy-700 bg-navy-700 text-white" : "border-slate-300 text-slate-600 hover:bg-slate-50")}>
            {p.label}
          </button>
        ))}
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {loading && !data ? <Spinner /> : data && (
        <>
          {t && (
            <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {[["Ad budget", money(t.budget)], ["Ad spend", money(t.spend)], ["Ad funds received", money(t.added)],
                ["To collect (these dates)", money(t.to_collect)], ["To collect till date", money(t.balance)],
                ["Service payments received", money(t.service)], ["Posts + reels", String(t.post + t.reel)], ["Clients", String(t.clients)]].map(([k, v]) => (
                <div key={k} className="rounded-lg border border-slate-200 px-3 py-2">
                  <div className="text-xs text-slate-500">{k}</div><div className="text-lg font-semibold text-slate-900">{v}</div>
                </div>
              ))}
            </div>
          )}
          <div className="max-h-[55vh] overflow-auto rounded-lg border border-slate-200">
            <table className="w-full min-w-[1250px] text-sm">
              <thead className="sticky top-0 bg-slate-50 text-xs text-slate-600">
                <tr>
                  {["Client", "Budget", "Meta", "Google", "Spend total", "Left to spend", "Ad funds received", "To collect", "Till date", "Our fee", "Service payments", "Posts", "Reels", "Blogs", "Shoots", "SEO", "Campaigns"]
                    .map((h, i) => <th key={h} className={cx("px-2 py-2 font-medium", i ? "text-right" : "text-left")}>{h}</th>)}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((r) => (
                  <tr key={r.client_id} className="border-t border-slate-100">
                    <td className="px-2 py-1.5">
                      <div className="font-medium text-slate-900">{r.client}</div>
                      {r.handlers.length > 0 && <div className="text-xs text-slate-500">{r.handlers.join(", ")}</div>}
                    </td>
                    <td className="px-2 text-right">{money(r.budget)}</td>
                    <td className="px-2 text-right">{money(r.spend_meta)}</td>
                    <td className="px-2 text-right">{money(r.spend_google)}</td>
                    <td className="px-2 text-right font-semibold">{money(r.spend)}</td>
                    <td className={cx("px-2 text-right", Number(r.left) < 0 && "text-red-600")}>{money(r.left)}</td>
                    <td className="px-2 text-right">{money(r.added)}</td>
                    <td className={cx("px-2 text-right", Number(r.to_collect) > 0 && "text-red-600")}>{money(r.to_collect)}</td>
                    <td className={cx("px-2 text-right font-semibold", r.balance != null && Number(r.balance) > 0 && "text-red-600")}>{money(r.balance)}</td>
                    <td className="px-2 text-right">{money(r.fees)}</td>
                    <td className="px-2 text-right">{money(r.service)}</td>
                    {[r.post, r.reel, r.blog, r.shoot, r.seo, r.campaigns].map((n, i) => <td key={i} className="px-2 text-right">{n || "—"}</td>)}
                  </tr>
                ))}
                {t && (
                  <tr className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
                    <td className="px-2 py-2">Total ({t.clients} clients)</td>
                    <td className="px-2 text-right">{money(t.budget)}</td>
                    <td className="px-2 text-right">{money(t.spend_meta)}</td>
                    <td className="px-2 text-right">{money(t.spend_google)}</td>
                    <td className="px-2 text-right">{money(t.spend)}</td>
                    <td className="px-2 text-right">{money(t.left)}</td>
                    <td className="px-2 text-right">{money(t.added)}</td>
                    <td className="px-2 text-right">{money(t.to_collect)}</td>
                    <td className="px-2 text-right">{money(t.balance)}</td>
                    <td className="px-2 text-right">{money(t.fees)}</td>
                    <td className="px-2 text-right">{money(t.service)}</td>
                    {[t.post, t.reel, t.blog, t.shoot, t.seo, t.campaigns].map((n, i) => <td key={i} className="px-2 text-right">{n}</td>)}
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Budget, spend, left to spend, ad funds received, to collect (spend − received), our fee and service payments (their Digital Marketing bills, matched by phone) are for the chosen dates; "Till date" is everything to collect so far (red = client owes). Each carousel slide counts as one post.
            {Number(t?.spend_other ?? 0) > 0 && <> Other-platform spend: {money(t?.spend_other)}.</>}
          </p>
        </>
      )}
    </Modal>
  );
}
