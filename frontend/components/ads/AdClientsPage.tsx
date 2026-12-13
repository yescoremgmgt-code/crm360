"use client";

import { Plus, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { ClientFormModal } from "@/components/ads/ClientFormModal";
import { Alert, Badge, Button, Card, PageHeader, Spinner, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { DATE_PRESETS, presetRange, type DatePreset } from "@/lib/dateRanges";
import { adsService, balanceText, balanceTone, inr, type AdClient, type AdOptions, type AdSummary } from "@/services/adAccounts";

/** v2.18: Ad Accounts — summary of all ad clients, then the client list with each balance. */
export function AdClientsPage({ base }: { base: "/admin" | "/employee" }) {
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [clients, setClients] = useState<AdClient[] | null>(null);
  const [summary, setSummary] = useState<AdSummary | null>(null);
  const [opts, setOpts] = useState<AdOptions | null>(null);
  const [q, setQ] = useState("");
  const [show, setShow] = useState<"all" | "owes" | "advance">("all");
  const [inactive, setInactive] = useState(false);
  const [preset, setPreset] = useState<DatePreset>("month");
  const [range, setRange] = useState(presetRange("month"));
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    adsService.me().then((m) => setAllowed(m.allowed)).catch((e) => setError(errorMessage(e)));
  }, []);

  useEffect(() => {
    if (!allowed) return;
    adsService.options().then(setOpts).catch(() => undefined);
  }, [allowed]);

  useEffect(() => {
    if (!allowed) return;
    const t = setTimeout(() => {
      adsService.clients(q.trim() || undefined, inactive).then(setClients).catch((e) => setError(errorMessage(e)));
    }, 250);
    return () => clearTimeout(t);
  }, [allowed, q, inactive, reload]);

  useEffect(() => {
    if (!allowed) return;
    adsService.summary(range.start || undefined, range.end || undefined).then(setSummary).catch((e) => setError(errorMessage(e)));
  }, [allowed, range.start, range.end, reload]);

  if (error && allowed === null) return <Alert>{error}</Alert>;
  if (allowed === null) return <Spinner />;
  if (!allowed) return <Alert tone="amber">Ad Accounts is not switched on for you. Ask the Boss.</Alert>;

  const shown = (clients ?? []).filter((c) => show === "all" || c.balance_status === show);
  const periodName = DATE_PRESETS.find(([k]) => k === preset)?.[1] ?? "";

  return (
    <>
      <PageHeader title="Ad Accounts"
        subtitle="YCE Network clients whose ads we run: ad spend, payments received, our fee and each client's balance."
        actions={<Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" aria-hidden /> Add client</Button>} />

      {error && <div className="mb-3"><Alert>{error}</Alert></div>}

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="text-sm text-slate-600">Period</span>
        <select value={preset} aria-label="Period"
          onChange={(e) => {
            const p = e.target.value as DatePreset;
            setPreset(p);
            if (p !== "custom") setRange(presetRange(p));
          }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
          {DATE_PRESETS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
        {preset === "custom" && (
          <>
            <label className="text-xs text-slate-600">From
              <input type="date" className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" value={range.start}
                max={range.end || undefined} onChange={(e) => setRange((r) => ({ ...r, start: e.target.value }))} />
            </label>
            <label className="text-xs text-slate-600">To
              <input type="date" className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" value={range.end}
                min={range.start || undefined} onChange={(e) => setRange((r) => ({ ...r, end: e.target.value }))} />
            </label>
          </>
        )}
      </div>

      {summary && (
        <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Card className="p-4">
            <p className="text-xs text-slate-500">Ad spend · {periodName}</p>
            <p className="mt-1 text-xl font-semibold tabular-nums text-slate-900">{inr(summary.spend)}</p>
            <div className="mt-1 space-y-0.5 text-xs text-slate-600">
              {summary.by_platform.map((p) => (
                <div key={p.platform} className="flex justify-between gap-2"><span className="truncate">{p.label}</span><span className="tabular-nums">{inr(p.amount)}</span></div>
              ))}
            </div>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-slate-500">Received from clients · {periodName}</p>
            <p className="mt-1 text-xl font-semibold tabular-nums text-slate-900">{inr(summary.paid)}</p>
            <p className="mt-1 text-xs text-slate-600">Our fee charged: <b className="tabular-nums">{inr(summary.fee)}</b></p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-slate-500">Clients owe us (now)</p>
            <p className="mt-1 text-xl font-semibold tabular-nums text-red-700">{inr(summary.clients_owe_total)}</p>
            <p className="mt-1 text-xs text-slate-600">{summary.clients_owe_count} client{summary.clients_owe_count === 1 ? "" : "s"}</p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-slate-500">Advance we hold (now)</p>
            <p className="mt-1 text-xl font-semibold tabular-nums text-emerald-700">{inr(summary.advance_total)}</p>
            <p className="mt-1 text-xs text-slate-600">{summary.advance_count} client{summary.advance_count === 1 ? "" : "s"}</p>
          </Card>
        </div>
      )}

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, clinic, phone, city"
            className="w-64 rounded-lg border border-slate-300 py-2 pl-8 pr-3 text-sm" aria-label="Search clients" />
        </div>
        {(["all", "owes", "advance"] as const).map((k) => (
          <button key={k} type="button" onClick={() => setShow(k)}
            className={cx("rounded-full border px-3 py-1 text-sm", show === k ? "border-navy-700 bg-navy-50 text-navy-900" : "border-slate-300 text-slate-600")}>
            {k === "all" ? "All" : k === "owes" ? "Owe us" : "Have advance"}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-1.5 text-sm text-slate-600">
          <input type="checkbox" checked={inactive} onChange={(e) => setInactive(e.target.checked)} /> Show stopped clients
        </label>
      </div>

      {!clients ? <Spinner /> : shown.length === 0 ? (
        <Card className="p-6 text-center text-sm text-slate-500">
          {clients.length === 0 && !q ? "No ad clients yet. Click “Add client” to start." : "No clients match."}
        </Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="px-4 py-2">Client</th>
                <th className="px-4 py-2">Handled by</th>
                <th className="px-4 py-2 text-right">Total spend</th>
                <th className="px-4 py-2 text-right">Our fee</th>
                <th className="px-4 py-2 text-right">Received</th>
                <th className="px-4 py-2 text-right">Balance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {shown.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50">
                  <td className="px-4 py-2">
                    <Link href={`${base}/ads/${c.id}`} className="font-medium text-navy-800 hover:underline">{c.name}</Link>
                    {!c.is_active && <span className="ml-2"><Badge>Stopped</Badge></span>}
                    <p className="text-xs text-slate-500">{[c.business_name, c.business_type, c.city].filter(Boolean).join(" · ")}</p>
                  </td>
                  <td className="px-4 py-2 text-slate-600">{c.handled_by ?? "—"}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{inr(c.total_spend)}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{inr(c.total_fee)}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{inr(c.total_paid)}</td>
                  <td className="px-4 py-2 text-right"><Badge tone={balanceTone(c.balance)}>{c.balance_status === "owes" ? `Owes us ${inr(c.balance)}` : balanceText(c.balance)}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <p className="mt-3 text-xs text-slate-500">
        Balance = opening balance + payments received − ad spend − our fee. Green = client has advance with us; red = client owes us.
        Summary boxes for spend and received follow the period; the owe/advance boxes are as of today.
      </p>

      {adding && opts && (
        <ClientFormModal opts={opts} onClose={() => setAdding(false)}
          onSaved={() => { setAdding(false); setReload((n) => n + 1); }} />
      )}
    </>
  );
}
