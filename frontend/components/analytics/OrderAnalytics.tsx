"use client";

import {
  BadgeCheck, ClipboardList, CreditCard, Crown, HandCoins, Medal, PackageCheck, Palette, Printer, RefreshCw, Trophy, Truck, Wallet,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { Alert, Spinner, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { presetRange } from "@/lib/dateRanges";

/** v2.25: the Boss's order analytics dashboard. */
interface Row {
  id: number; order_code: string; customer_name: string; salesperson: string | null; stage: string; stage_label: string;
  status_label: string; amount: string | null; received: string; balance: string | null; payment: string; order_date: string;
}
interface Data {
  month: string; month_label: string; include_old: boolean; start?: string; end?: string;
  cards: { key: string; label: string; count: number; orders: Row[] }[];
  pipeline: { stage: string; label: string; count: number }[];
  payment_mix: { key: string; count: number; value: string; received: string }[];
  money: { value: string; received: string; balance: string };
  salespeople: { id: number; name: string; orders: number; value: string; received: string;
    advance: string; second: string; final: string; extra: string; collected: string }[]; // v2.48
  designers?: { id: number; name: string; approved: number; open: number; avg_proofs: number | null }[]; // v2.27
}

const CARD_STYLE: Record<string, { icon: LucideIcon; from: string; to: string; note: string }> = {
  month: { icon: ClipboardList, from: "#7c3aed", to: "#c026d3", note: "received in the period" },
  advance: { icon: HandCoins, from: "#f97316", to: "#ef4444", note: "right now · only the 1st payment in" },
  second: { icon: CreditCard, from: "#f59e0b", to: "#eab308", note: "right now · 2nd payment received" },
  printing: { icon: Printer, from: "#2563eb", to: "#06b6d4", note: "right now · in production" },
  paid_waiting: { icon: PackageCheck, from: "#059669", to: "#22c55e", note: "right now · paid, not yet sent" },
  dispatch: { icon: Truck, from: "#0ea5e9", to: "#6366f1", note: "right now · on the way" },
  delivered: { icon: BadgeCheck, from: "#16a34a", to: "#0d9488", note: "reached the customer in the period" },
};
const PIPE_COLORS = ["#8b5cf6", "#a855f7", "#d946ef", "#f43f5e", "#f97316", "#3b82f6", "#14b8a6", "#0ea5e9"];
const MIX: Record<string, { label: string; color: string }> = {
  unpaid: { label: "Unpaid", color: "#94a3b8" },
  advance: { label: "Advance only", color: "#f97316" },
  second: { label: "50% (2nd payment)", color: "#eab308" },
  full: { label: "Fully paid", color: "#22c55e" },
};
const PAY_TAG: Record<string, string> = {
  unpaid: "bg-slate-100 text-slate-600", advance: "bg-orange-100 text-orange-700", second: "bg-amber-100 text-amber-800",
  full: "bg-emerald-100 text-emerald-700",
};

const inr = (v: string | number | null | undefined) =>
  v === null || v === undefined ? "—" : "₹" + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 });
const todayIso = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
// v2.81 (Boss, 20 Dec 2026): any period; always opens on This month
type Period = "today" | "yesterday" | "month" | "last_month" | "custom";
const PERIODS: [Period, string][] = [["today", "Today"], ["yesterday", "Yesterday"], ["month", "This month"], ["last_month", "Last month"], ["custom", "Custom"]];

function Donut({ parts }: { parts: { value: number; color: string }[] }) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  const r = 52;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <svg viewBox="0 0 140 140" className="h-40 w-40 -rotate-90" aria-hidden>
      <circle cx="70" cy="70" r={r} fill="none" stroke="#f1f5f9" strokeWidth="20" />
      {total > 0 && parts.map((p, i) => {
        const len = (p.value / total) * c;
        const el = <circle key={i} cx="70" cy="70" r={r} fill="none" stroke={p.color} strokeWidth="20"
          strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-offset} />;
        offset += len;
        return el;
      })}
    </svg>
  );
}

export function OrderAnalytics() {
  const base = usePathname()?.startsWith("/employee") ? "/employee" : "/admin"; // v2.83: Lalan Sir opens it from /employee
  const [period, setPeriod] = useState<Period>("month");
  const [range, setRange] = useState(() => presetRange("month"));
  const [includeOld, setIncludeOld] = useState(false);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    setLoading(true);
    setError(null);
    if (!range.start || !range.end) { setLoading(false); return; }
    api<Data>(`/analytics/orders?start=${range.start}&end=${range.end}${includeOld ? "&include_old=true" : ""}`)
      .then(setData).catch((e) => setError(errorMessage(e))).finally(() => setLoading(false));
  }, [range.start, range.end, includeOld, reload]);
  const pick = (p: Period) => {
    setPeriod(p);
    if (p !== "custom") setRange(presetRange(p));
  };

  const card = useMemo(() => data?.cards.find((c) => c.key === picked) ?? null, [data, picked]);
  const pipeMax = Math.max(1, ...(data?.pipeline.map((p) => p.count) ?? [1]));
  const pipeTotal = data?.pipeline.reduce((a, p) => a + p.count, 0) ?? 0;
  const spMax = Math.max(1, ...(data?.salespeople.map((s) => s.orders) ?? [1]));
  const dMax = Math.max(1, ...(data?.designers?.map((d) => d.approved) ?? [1]));
  const mixTotal = data?.payment_mix.reduce((a, m) => a + m.count, 0) ?? 0;

  return (
    <div className="space-y-6">
      {/* banner */}
      <div className="relative overflow-hidden rounded-2xl p-6 text-white shadow-lg"
        style={{ background: "linear-gradient(120deg, #1e1b4b 0%, #4c1d95 45%, #be185d 100%)" }}>
        <div className="pointer-events-none absolute -right-10 -top-16 h-56 w-56 rounded-full bg-white/10" />
        <div className="pointer-events-none absolute -bottom-20 right-32 h-44 w-44 rounded-full bg-white/5" />
        <div className="relative flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-white/70">Yes Print · Order analytics</p>
            <h1 className="mt-1 text-2xl font-bold sm:text-3xl">{data?.month_label ?? "…"}</h1>
            {data && (
              <p className="mt-2 text-sm text-white/80">
                Order value <b className="text-white">{inr(data.money.value)}</b> · received <b className="text-white">{inr(data.money.received)}</b> ·
                pending <b className="text-amber-200">{inr(data.money.balance)}</b>
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex flex-wrap rounded-lg bg-white/10 p-0.5 text-xs" role="group" aria-label="Period">
              {PERIODS.map(([k, label]) => (
                <button key={k} type="button" onClick={() => pick(k)}
                  className={cx("rounded-md px-2.5 py-1.5 font-medium", period === k ? "bg-white text-violet-900" : "text-white/85 hover:bg-white/15")}>
                  {label}
                </button>
              ))}
            </div>
            {period === "custom" && (
              <div className="flex items-center gap-1 text-xs">
                <input type="date" value={range.start} max={range.end || todayIso()} aria-label="From"
                  onChange={(e) => setRange((r) => ({ ...r, start: e.target.value }))}
                  className="rounded-lg border-0 bg-white/15 px-2 py-1.5 text-sm text-white [color-scheme:dark]" />
                <span>to</span>
                <input type="date" value={range.end} min={range.start || undefined} max={todayIso()} aria-label="To"
                  onChange={(e) => setRange((r) => ({ ...r, end: e.target.value }))}
                  className="rounded-lg border-0 bg-white/15 px-2 py-1.5 text-sm text-white [color-scheme:dark]" />
              </div>
            )}
            <label className="flex items-center gap-1.5 rounded-lg bg-white/10 px-3 py-2 text-xs">
              <input type="checkbox" checked={includeOld} onChange={(e) => setIncludeOld(e.target.checked)} /> Include old imported orders
            </label>
            <button type="button" onClick={() => setReload((n) => n + 1)} aria-label="Refresh"
              className="rounded-lg bg-white/15 p-2 hover:bg-white/25">
              <RefreshCw className={cx("h-4 w-4", loading && "animate-spin")} />
            </button>
          </div>
        </div>
      </div>

      {error && <Alert>{error}</Alert>}
      {!data ? <Spinner /> : (
        <>
          {/* cards */}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
            {data.cards.map((c) => {
              const st = CARD_STYLE[c.key];
              const Icon = st.icon;
              return (
                <button key={c.key} type="button" onClick={() => setPicked((p) => (p === c.key ? null : c.key))}
                  className={cx("group relative overflow-hidden rounded-2xl p-4 text-left text-white shadow-md transition hover:-translate-y-0.5 hover:shadow-lg",
                    picked === c.key && "ring-4 ring-offset-2 ring-slate-900/20")}
                  style={{ background: `linear-gradient(135deg, ${st.from}, ${st.to})` }}>
                  <div className="pointer-events-none absolute -right-6 -top-6 h-20 w-20 rounded-full bg-white/15" />
                  <Icon className="h-6 w-6 opacity-90" aria-hidden />
                  <p className="mt-3 text-3xl font-extrabold tabular-nums">{c.count}</p>
                  <p className="mt-1 text-sm font-semibold leading-tight">{c.label}</p>
                  <p className="mt-0.5 text-[11px] text-white/80">{st.note}</p>
                </button>
              );
            })}
          </div>
          <p className="-mt-3 text-xs text-slate-500">
            &ldquo;Right now&rdquo; cards count all open orders today, whatever the period. &ldquo;Total orders&rdquo; and &ldquo;Delivered&rdquo; follow the period; orders returned to the salesperson still count. Payment stage counts payments recorded in the CRM (verified or not). Click a card to see its orders.
          </p>

          {card && (
            <div className="overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-slate-200">
              <div className="flex items-center justify-between px-5 py-3"
                style={{ background: `linear-gradient(90deg, ${CARD_STYLE[card.key].from}22, transparent)` }}>
                <h2 className="font-semibold text-slate-900">{card.label} · {card.count}</h2>
                <button type="button" onClick={() => setPicked(null)} className="text-sm text-slate-500 hover:text-slate-800">Close</button>
              </div>
              {card.orders.length === 0 ? <p className="px-5 py-6 text-sm text-slate-500">No orders here.</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-50 text-left text-xs text-slate-500">
                      <tr>
                        <th className="px-4 py-2">Order</th><th className="px-4 py-2">Customer</th><th className="px-4 py-2">Salesperson</th>
                        <th className="px-4 py-2">Stage</th><th className="px-4 py-2">Payment</th>
                        <th className="px-4 py-2 text-right">Amount</th><th className="px-4 py-2 text-right">Received</th><th className="px-4 py-2 text-right">Balance</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {card.orders.map((o) => (
                        <tr key={o.id} className="hover:bg-slate-50">
                          <td className="px-4 py-2"><Link href={`${base}/orders/${o.id}`} className="font-mono text-xs font-semibold text-navy-700 hover:underline">{o.order_code}</Link>
                            <div className="text-[11px] text-slate-400">{o.order_date}</div></td>
                          <td className="px-4 py-2 font-medium text-slate-900">{o.customer_name}</td>
                          <td className="px-4 py-2 text-slate-600">{o.salesperson ?? "—"}</td>
                          <td className="px-4 py-2 text-xs text-slate-600">{o.stage_label}<div className="text-slate-400">{o.status_label}</div></td>
                          <td className="px-4 py-2"><span className={cx("rounded-full px-2 py-0.5 text-[11px] font-medium", PAY_TAG[o.payment])}>{MIX[o.payment].label}</span></td>
                          <td className="px-4 py-2 text-right tabular-nums">{inr(o.amount)}</td>
                          <td className="px-4 py-2 text-right tabular-nums text-emerald-700">{inr(o.received)}</td>
                          <td className="px-4 py-2 text-right tabular-nums text-rose-600">{inr(o.balance)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-5">
            {/* pipeline */}
            <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200 lg:col-span-3">
              <h2 className="font-semibold text-slate-900">Where open orders are now <span className="ml-1 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-slate-500">Right now</span></h2>
              <p className="mb-4 text-xs text-slate-500">{pipeTotal} open orders across the stages</p>
              <div className="mb-5 flex h-4 overflow-hidden rounded-full bg-slate-100">
                {data.pipeline.map((p, i) => p.count > 0 && (
                  <div key={p.stage} title={`${p.label}: ${p.count}`} style={{ width: `${(p.count / Math.max(1, pipeTotal)) * 100}%`, background: PIPE_COLORS[i] }} />
                ))}
              </div>
              <ul className="space-y-2.5">
                {data.pipeline.map((p, i) => (
                  <li key={p.stage} className="flex items-center gap-3 text-sm">
                    <span className="w-40 shrink-0 truncate text-slate-700">{p.label}</span>
                    <div className="h-6 flex-1 rounded-md bg-slate-50">
                      <div className="flex h-6 items-center rounded-md px-2 text-xs font-bold text-white transition-all"
                        style={{ width: `${Math.max(p.count ? 8 : 0, (p.count / pipeMax) * 100)}%`, background: PIPE_COLORS[i] }}>
                        {p.count > 0 && p.count}
                      </div>
                    </div>
                    {p.count === 0 && <span className="text-xs text-slate-400">0</span>}
                  </li>
                ))}
              </ul>
            </div>

            {/* payment mix */}
            <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200 lg:col-span-2">
              <h2 className="flex items-center gap-2 font-semibold text-slate-900"><Wallet className="h-4 w-4 text-violet-600" /> Payments · {data.month_label}</h2>
              <p className="mb-3 text-xs text-slate-500">{mixTotal} orders in the period by payment stage</p>
              <div className="flex flex-wrap items-center gap-5">
                <div className="relative">
                  <Donut parts={data.payment_mix.map((m) => ({ value: m.count, color: MIX[m.key].color }))} />
                  <div className="absolute inset-0 flex flex-col items-center justify-center">
                    <span className="text-2xl font-extrabold text-slate-900">{mixTotal}</span>
                    <span className="text-[11px] text-slate-500">orders</span>
                  </div>
                </div>
                <ul className="flex-1 space-y-2 text-sm">
                  {data.payment_mix.map((m) => (
                    <li key={m.key} className="flex items-center gap-2">
                      <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: MIX[m.key].color }} />
                      <span className="flex-1 text-slate-700">{MIX[m.key].label}</span>
                      <b className="tabular-nums text-slate-900">{m.count}</b>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="mt-4 grid grid-cols-3 gap-2 text-center">
                <div className="rounded-xl bg-violet-50 p-2"><p className="text-[11px] text-violet-700">Order value</p><p className="font-bold tabular-nums text-violet-900">{inr(data.money.value)}</p></div>
                <div className="rounded-xl bg-emerald-50 p-2"><p className="text-[11px] text-emerald-700">Received</p><p className="font-bold tabular-nums text-emerald-900">{inr(data.money.received)}</p></div>
                <div className="rounded-xl bg-rose-50 p-2"><p className="text-[11px] text-rose-700">Pending</p><p className="font-bold tabular-nums text-rose-900">{inr(data.money.balance)}</p></div>
              </div>
            </div>
          </div>

          {/* salespeople */}
          <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
            <h2 className="flex items-center gap-2 font-semibold text-slate-900"><Trophy className="h-5 w-5 text-amber-500" /> Salespeople · {data.month_label}</h2>
            <p className="mb-4 text-xs text-slate-500">
              Orders each salesperson brought in during the period, and the money they collected in it: <b>verified</b> payments
              by payment date, on any order. Total includes extra payments.
            </p>
            <div className="mb-2 hidden grid-cols-[2rem_11rem_1fr_7rem_6.5rem_6.5rem_6.5rem_7rem] gap-3 text-right text-[11px] font-medium text-slate-500 lg:grid">
              <span /><span className="text-left">Salesperson</span><span className="text-left">Orders</span><span>Order value</span>
              <span>Advance received</span><span>Second received</span><span>Final received</span><span>Total received</span>
            </div>
            <ul className="space-y-3">
              {data.salespeople.map((s, i) => {
                const medal = i === 0 && s.orders > 0 ? { icon: Crown, cls: "text-amber-500" } : i === 1 && s.orders > 0 ? { icon: Medal, cls: "text-slate-400" }
                  : i === 2 && s.orders > 0 ? { icon: Medal, cls: "text-orange-600" } : null;
                const Icon = medal?.icon;
                const hue = (i * 47) % 360;
                return (
                  <li key={s.id} className="grid grid-cols-[2rem_9rem_1fr] items-center gap-3 text-sm lg:grid-cols-[2rem_11rem_1fr_7rem_6.5rem_6.5rem_6.5rem_7rem]">
                    <span className="flex justify-center">{Icon ? <Icon className={cx("h-5 w-5", medal.cls)} /> : <span className="text-xs text-slate-400">{i + 1}</span>}</span>
                    <span className="truncate font-medium capitalize text-slate-800">{s.name}</span>
                    <div className="h-7 rounded-lg bg-slate-50">
                      <div className="flex h-7 items-center justify-end rounded-lg px-2 text-xs font-bold text-white"
                        style={{ width: `${Math.max(s.orders ? 10 : 0, (s.orders / spMax) * 100)}%`, background: `linear-gradient(90deg, hsl(${hue} 85% 60%), hsl(${(hue + 40) % 360} 80% 50%))` }}>
                        {s.orders > 0 && s.orders}
                      </div>
                      {s.orders === 0 && <span className="pl-2 text-xs leading-7 text-slate-400">0 orders</span>}
                    </div>
                    <span className="hidden text-right tabular-nums text-slate-700 lg:block">{inr(s.value)}</span>
                    <span className="hidden text-right tabular-nums text-slate-700 lg:block">{inr(s.advance)}</span>
                    <span className="hidden text-right tabular-nums text-slate-700 lg:block">{inr(s.second)}</span>
                    <span className="hidden text-right tabular-nums text-slate-700 lg:block">{inr(s.final)}</span>
                    <span className="hidden text-right font-semibold tabular-nums text-emerald-700 lg:block" title={Number(s.extra) ? `Includes extra payments ${inr(s.extra)}` : undefined}>{inr(s.collected)}</span>
                    {/* phone / tablet: the amounts on one line under the bar */}
                    <div className="col-span-3 -mt-1 flex flex-wrap gap-x-3 pl-11 text-[11px] text-slate-500 lg:hidden">
                      <span>Value {inr(s.value)}</span><span>Adv {inr(s.advance)}</span><span>2nd {inr(s.second)}</span>
                      <span>Final {inr(s.final)}</span><span className="font-semibold text-emerald-700">Total {inr(s.collected)}</span>
                    </div>
                  </li>
                );
              })}
            </ul>
            {data.salespeople.length > 1 && (() => {
              const sum = (k: "value" | "advance" | "second" | "final" | "collected") => data.salespeople.reduce((a, x) => a + Number(x[k]), 0);
              const orders = data.salespeople.reduce((a, x) => a + x.orders, 0);
              return (
                <div className="mt-3 grid grid-cols-[2rem_9rem_1fr] items-center gap-3 border-t border-slate-200 pt-3 text-sm font-semibold lg:grid-cols-[2rem_11rem_1fr_7rem_6.5rem_6.5rem_6.5rem_7rem]">
                  <span /><span className="text-slate-800">All salespeople</span><span className="text-slate-600">{orders} orders</span>
                  <span className="hidden text-right tabular-nums lg:block">{inr(String(sum("value")))}</span>
                  <span className="hidden text-right tabular-nums lg:block">{inr(String(sum("advance")))}</span>
                  <span className="hidden text-right tabular-nums lg:block">{inr(String(sum("second")))}</span>
                  <span className="hidden text-right tabular-nums lg:block">{inr(String(sum("final")))}</span>
                  <span className="hidden text-right tabular-nums text-emerald-700 lg:block">{inr(String(sum("collected")))}</span>
                  <div className="col-span-3 flex flex-wrap gap-x-3 pl-11 text-[11px] font-normal text-slate-500 lg:hidden">
                    <span>Adv {inr(String(sum("advance")))}</span><span>2nd {inr(String(sum("second")))}</span>
                    <span>Final {inr(String(sum("final")))}</span><span className="font-semibold text-emerald-700">Total {inr(String(sum("collected")))}</span>
                  </div>
                </div>
              );
            })()}
          </div>

          {/* v2.27: designers by customer-approved designs */}
          {data.designers && data.designers.length > 0 && (
            <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
              <h2 className="flex items-center gap-2 font-semibold text-slate-900"><Palette className="h-5 w-5 text-fuchsia-500" /> Designers · {data.month_label}</h2>
              <p className="mb-4 text-xs text-slate-500">Designs the customer approved in the period. Fewer proofs per job = approved faster.</p>
              <ul className="space-y-3">
                {data.designers.map((d, i) => {
                  const medal = i === 0 && d.approved > 0 ? { icon: Crown, cls: "text-amber-500" } : i === 1 && d.approved > 0 ? { icon: Medal, cls: "text-slate-400" }
                    : i === 2 && d.approved > 0 ? { icon: Medal, cls: "text-orange-600" } : null;
                  const Icon = medal?.icon;
                  const hue = (280 + i * 37) % 360;
                  return (
                    <li key={d.id} className="grid grid-cols-[2rem_9rem_1fr] items-center gap-3 text-sm sm:grid-cols-[2rem_11rem_1fr_7rem_8rem]">
                      <span className="flex justify-center">{Icon ? <Icon className={cx("h-5 w-5", medal.cls)} /> : <span className="text-xs text-slate-400">{i + 1}</span>}</span>
                      <span className="truncate font-medium capitalize text-slate-800">{d.name}</span>
                      <div className="h-7 rounded-lg bg-slate-50">
                        <div className="flex h-7 items-center justify-end rounded-lg px-2 text-xs font-bold text-white"
                          style={{ width: `${Math.max(d.approved ? 10 : 0, (d.approved / dMax) * 100)}%`, background: `linear-gradient(90deg, hsl(${hue} 80% 62%), hsl(${(hue + 35) % 360} 75% 50%))` }}>
                          {d.approved > 0 && d.approved}
                        </div>
                        {d.approved === 0 && <span className="pl-2 text-xs leading-7 text-slate-400">0 approved</span>}
                      </div>
                      <span className="hidden text-right tabular-nums text-slate-700 sm:block">{d.open}<span className="block text-[11px] text-slate-400">open now</span></span>
                      <span className="hidden text-right tabular-nums text-slate-700 sm:block">{d.avg_proofs ?? "—"}<span className="block text-[11px] text-slate-400">proofs per job</span></span>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </>
      )}
    </div>
  );
}
