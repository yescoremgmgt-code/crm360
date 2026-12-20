"use client";

import { FileUp, Plus, Search } from "lucide-react";
import Link from "next/link";
import type { RefObject } from "react";
import { useCallback, useEffect, useState } from "react";

import { CallFlag, formatQty, OrderStatusBadge, PriorityTag } from "@/components/orders/OrderBits";
import { Alert, Avatar, Badge, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { VoiceBox } from "@/components/VoiceBox";
import { errorMessage } from "@/lib/api";
import { DATE_PRESETS, presetRange, type DatePreset } from "@/lib/dateRanges";
import { formatDate } from "@/lib/taskMeta";
import { ordersService, rupee, type OrderCounts, type OrderMeta, type OrderPage, type OrderQuery } from "@/services/orders";

type Tab = { key: string; label: string; query: OrderQuery; count?: keyof OrderCounts };

export function OrderList({ base }: { base: "/admin/orders" | "/employee/orders" }) {
  const [meta, setMeta] = useState<OrderMeta | null>(null);
  const [counts, setCounts] = useState<OrderCounts | null>(null);
  const [tab, setTab] = useState("");
  const [q, setQ] = useState("");
  const [stage, setStage] = useState("");
  const [old, setOld] = useState<"" | "only" | "exclude">("");
  const [otype, setOtype] = useState<"" | "printing" | "digital">(""); // v2.81
  // v2.12.1: date + salesperson filters
  const [preset, setPreset] = useState<DatePreset>("all");
  const [dateField, setDateField] = useState<"order" | "delivery">("order");
  const [range, setRange] = useState({ start: "", end: "" });
  const [sp, setSp] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<OrderPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Links like ?scope=review&old=only (from the import notification)
    const sp = new URLSearchParams(window.location.search);
    const o = sp.get("old");
    if (o === "only" || o === "exclude") setOld(o);
    const sc = sp.get("scope");
    if (sc) setTab(sc);
    ordersService.meta().then(setMeta).catch((e) => setError(errorMessage(e)));
    ordersService.counts().then(setCounts).catch(() => undefined);
  }, []);

  const roles = new Set(meta?.my_roles ?? []);
  const all = roles.has("*");
  const tabs: Tab[] = [
    // v2.53: inactive design jobs (client not responding) are left out here and shown under "Inactive"
    { key: "open", label: "Open orders", query: { include_closed: false, hide_inactive: true }, count: "open" },
    ...(meta?.is_management ? [{ key: "review", label: "Needs review", query: { scope: "review" as const }, count: "review" as const }] : []),
    // v2.48.2: salesperson requests to modify, for the Boss / Satish / Lalan
    ...(meta?.is_management ? [{ key: "modify_requests", label: "Modify requests", query: { scope: "modify_requests" as const, include_closed: true }, count: "modify_requests" as const }] : []),
    ...(all || roles.has("salesperson") ? [{ key: "mine", label: "My orders", query: { scope: "mine" as const } }] : []),
    ...(all || roles.has("salesperson")
      ? [{ key: "returned", label: "Returned to me", query: { scope: "mine" as const, status: "returned" }, count: "returned" as const }]
      : []),
    ...(all || roles.has("salesperson")
      ? [{ key: "to_review", label: "To review", query: { scope: "mine" as const, stage: "sales_review" }, count: "sales_review" as const }]
      : []),
    ...(all || roles.has("designer")
      ? [{ key: "assigned", label: "Assigned to me", query: { scope: "assigned" as const, hide_inactive: true }, count: "assigned" as const }]
      : []),
    // v2.53: design jobs whose client isn't responding — designers see their own, management all
    ...(all || meta?.is_management || roles.has("designer") || roles.has("designer_incharge") || roles.has("salesperson")
      ? [{ key: "inactive", label: "Inactive", query: { scope: "inactive" as const }, count: "inactive" as const }]
      : []),
    // v2.23: design finished — the order has moved on to plate or later (designers see their own)
    ...(all || meta?.is_management || roles.has("designer")
      ? [{ key: "design_done", label: "Completed", query: { scope: "design_done" as const }, count: "design_done" as const }]
      : []),
    ...(meta?.is_production || meta?.is_packaging || meta?.is_dispatch
      ? [{ key: "queue", label: "My work queue", query: { scope: "queue" as const }, count: "queue" as const }]
      : []),
    ...(meta?.is_escalation
      ? [{ key: "permission", label: "Needs my permission", query: { scope: "permission" as const }, count: "permission" as const }]
      : []),
    // v2.37: credit orders (payment later) that still owe money
    { key: "payment_due", label: "Payment due", query: { payment_due: true }, count: "payment_due" as const },
    { key: "all", label: "All", query: {}, count: "all" },
  ];
  // Production staff land on their queue; everyone else on open orders.
  const worker = meta?.is_production || meta?.is_packaging || meta?.is_dispatch;
  const defaultTab = worker && !all && !meta?.is_management ? "queue" : "open";
  const active = tabs.find((t) => t.key === (tab || defaultTab)) ?? tabs[0];

  const load = useCallback(() => {
    setError(null);
    ordersService
      .list({
        ...active.query, q: q.trim() || undefined, stage: stage || active.query.stage || undefined, old: old || undefined,
        order_type: otype || undefined,
        salesperson_id: sp ? Number(sp) : active.query.salesperson_id,
        date_field: range.start || range.end ? dateField : undefined,
        start: range.start || undefined, end: range.end || undefined, page,
      })
      .then(setData)
      .catch((e) => setError(errorMessage(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active.key, q, stage, old, otype, sp, dateField, range.start, range.end, page, meta?.is_management]);

  useEffect(() => {
    const t = setTimeout(load, q ? 300 : 0);
    return () => clearTimeout(t);
  }, [load, q]);

  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const canPickSalesperson = (all || meta?.is_management) && (meta?.salespeople.length ?? 0) > 0;

  return (
    <>
      <PageHeader
        title="Sales Orders"
        subtitle="From sales order to dispatch — every approval and change on record"
        actions={
          <div className="flex flex-wrap gap-2">
            {meta?.is_management && (
              <Link
                href={`${base}/import`}
                className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                <FileUp className="h-4 w-4" aria-hidden /> Import old orders
              </Link>
            )}
            {meta?.can_create && (
              <Link
                href={`${base}/new`}
                className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-navy-800"
              >
                <Plus className="h-4 w-4" aria-hidden /> New sales order
              </Link>
            )}
          </div>
        }
      />

      <div className="mb-4 flex flex-wrap gap-1.5" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={active.key === t.key}
            onClick={() => {
              setTab(t.key);
              setPage(1);
            }}
            className={cx(
              "rounded-full px-3 py-1.5 text-sm font-medium",
              active.key === t.key ? "bg-navy-900 text-white" : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50",
            )}
          >
            {t.label}
            {t.count && counts && (counts[t.count] ?? 0) > 0 && (
              <span className={cx("ml-1.5 rounded-full px-1.5 text-xs", active.key === t.key ? "bg-white/20" : "bg-slate-100")}>
                {counts[t.count]}
              </span>
            )}
          </button>
        ))}
      </div>

      <Card className="p-4">
        <div className="mb-3 flex flex-wrap gap-2">
          <VoiceBox
            className="min-w-48 flex-1"
            render={(ref, pad) => (
              <>
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
                <input
                  ref={ref as RefObject<HTMLInputElement>}
                  value={q}
                  onChange={(e) => {
                    setQ(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Search order ID, customer, phone, product, city…"
                  className={`w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-navy-500 focus:outline-none focus:ring-2 focus:ring-navy-100 ${pad}`}
                />
              </>
            )}
          />
          <select
            value={stage}
            onChange={(e) => {
              setStage(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            aria-label="Filter by stage"
          >
            <option value="">All stages (cancelled hidden)</option>
            {meta && Object.entries(meta.stages).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <select
            value={otype}
            onChange={(e) => {
              setOtype(e.target.value as "" | "printing" | "digital");
              setPage(1);
            }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            aria-label="Regular or Digital Marketing orders"
          >
            <option value="">All orders</option>
            <option value="printing">Regular orders</option>
            <option value="digital">Digital Marketing</option>
          </select>
          <select
            value={old}
            onChange={(e) => {
              setOld(e.target.value as "" | "only" | "exclude");
              setPage(1);
            }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            aria-label="Old or new orders"
          >
            <option value="">Old + new orders</option>
            <option value="exclude">New orders only</option>
            <option value="only">Old orders only</option>
          </select>
          {canPickSalesperson && (
            <select
              value={sp}
              onChange={(e) => {
                setSp(e.target.value);
                setPage(1);
              }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              aria-label="Filter by salesperson"
            >
              <option value="">All salespeople</option>
              {meta?.salespeople.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
            </select>
          )}
        </div>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <span className="text-sm text-slate-600">Order date</span>
          <select
            value={preset}
            onChange={(e) => {
              const p = e.target.value as DatePreset;
              setPreset(p);
              if (p !== "custom") setRange(presetRange(p));
              else if (!range.start && !range.end) setRange(presetRange("month"));
              setPage(1);
            }}
            className={cx("rounded-lg border bg-white px-3 py-2 text-sm", preset !== "all" ? "border-navy-700 ring-1 ring-navy-100" : "border-slate-300")}
            aria-label="Period"
          >
            {DATE_PRESETS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
          {preset === "custom" && (
            <>
              <label className="text-xs text-slate-600">From
                <input type="date" className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" value={range.start}
                  max={range.end || undefined} onChange={(e) => { setRange((r) => ({ ...r, start: e.target.value })); setPage(1); }} />
              </label>
              <label className="text-xs text-slate-600">To
                <input type="date" className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" value={range.end}
                  min={range.start || undefined} onChange={(e) => { setRange((r) => ({ ...r, end: e.target.value })); setPage(1); }} />
              </label>
            </>
          )}
          {(preset !== "all" || sp) && (
            <button type="button" className="text-sm text-navy-700 underline"
              onClick={() => { setPreset("all"); setRange({ start: "", end: "" }); setSp(""); setPage(1); }}>
              Clear
            </button>
          )}
        </div>
        {data && (
          <p className="mb-3 text-sm text-slate-600">
            <b>{data.total}</b> order{data.total === 1 ? "" : "s"}
            {(range.start || range.end) && (
              <> · {dateField === "delivery" ? "delivery " : ""}{range.start ? formatDate(range.start) : "…"}
                {range.end !== range.start ? ` – ${range.end ? formatDate(range.end) : "…"}` : ""}</>
            )}
            {data.amount_total != null && (
              <> · <b>₹{Number(data.amount_total).toLocaleString("en-IN", { maximumFractionDigits: 0 })}</b>
                <span className="text-slate-400"> order amount{data.without_amount ? ` (${data.without_amount} without amount)` : ""}, cancelled not counted</span></>
            )}
          </p>
        )}

        {error && <Alert>{error}</Alert>}
        {!data ? (
          <Spinner />
        ) : data.items.length === 0 ? (
          <p className="py-10 text-center text-sm text-slate-500">No orders here.</p>
        ) : (
          <>
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-left text-xs uppercase tracking-wide text-slate-500">
                    <th className="py-2 pr-3">Order</th>
                    <th className="py-2 pr-3">Customer</th>
                    <th className="py-2 pr-3">Product</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2">Salesperson</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((o) => (
                    <tr key={o.id} className="border-b border-slate-100 last:border-0 hover:bg-slate-50">
                      <td className="py-2.5 pr-3">
                        <Link href={`${base}/${o.id}`} className="font-mono font-semibold text-navy-800 hover:underline">
                          {o.order_code}
                        </Link>
                        <div className="mt-0.5 flex flex-wrap gap-1"><PriorityTag priority={o.priority} />{o.is_old && <OldTag />}</div>
                        {o.order_date && <div className="mt-0.5 text-xs text-slate-500">{formatDate(o.order_date)}</div>}
                        {o.pay_later && o.pay_due != null && Number(o.pay_due) > 0 && (
                          <div className="mt-0.5"><span className="rounded bg-red-100 px-1.5 py-0.5 text-[11px] font-semibold text-red-700">Payment due {rupee(o.pay_due)}</span></div>
                        )}
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="font-medium text-slate-900">{o.customer_name}</div>
                        <div className="text-xs text-slate-500">{[o.customer_company, o.city].filter(Boolean).join(" · ")}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="text-slate-800">{o.product}</div>
                        <div className="text-xs text-slate-500">{formatQty(o.quantity, o.unit)}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        {active.key === "design_done" ? (
                          // v2.24: for the designer the job is done; show where the order is now
                          <>
                            <Badge tone="green">Design complete</Badge>
                            <div className="mt-0.5 text-xs text-slate-500">
                              {o.stage === "sales_review" ? "Waiting for sales review / 2nd payment" : `Now in ${o.stage_label}`}
                            </div>
                          </>
                        ) : (
                          <>
                            <OrderStatusBadge order={o} />
                            <div className="mt-0.5 text-xs text-slate-500">{o.stage_label}</div>
                          </>
                        )}
                        <CallFlag order={o} />
                      </td>
                      <td className="py-2.5">
                        <div className="flex items-center gap-2">
                          <Avatar name={o.salesperson.full_name} color={o.salesperson.avatar_color} size="sm" />
                          <span className="text-slate-700">{o.salesperson.full_name}</span>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ul className="divide-y divide-slate-100 md:hidden">
              {data.items.map((o) => (
                <li key={o.id}>
                  <Link href={`${base}/${o.id}`} className="block py-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-sm font-semibold text-navy-800">{o.order_code} {o.is_old && <OldTag />}
                        {o.order_date && <span className="ml-1 font-sans text-xs font-normal text-slate-500">{formatDate(o.order_date)}</span>}</span>
                      {o.pay_later && o.pay_due != null && Number(o.pay_due) > 0 && (
                        <span className="rounded bg-red-100 px-1.5 py-0.5 text-[11px] font-semibold text-red-700">Due {rupee(o.pay_due)}</span>
                      )}
                      <OrderStatusBadge order={o} />
                    </div>
                    <div className="mt-1 text-sm font-medium text-slate-900">{o.customer_name}</div>
                    <CallFlag order={o} />
                    <div className="text-xs text-slate-500">
                      {o.product} · {formatQty(o.quantity, o.unit)}
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
            {pages > 1 && (
              <div className="mt-3 flex items-center justify-between text-sm text-slate-600">
                <span>{data.total} orders</span>
                <div className="flex gap-2">
                  <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
                  <Button variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
                </div>
              </div>
            )}
          </>
        )}
      </Card>
    </>
  );
}

function OldTag() {
  return <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600" title="Old order: no call timer or delay alerts">Old</span>;
}
