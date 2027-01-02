"use client";

import { AlertTriangle, BarChart3, CalendarClock, ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { PriorityTag } from "@/components/orders/OrderBits";
import { Alert, Badge, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { formatHours, orderReportsService, type Pipeline, type PipelineCard } from "@/services/orderReports";
import { useVisibleInterval } from "@/lib/visible";

/** All open orders by stage, delayed ones first (Boss and management). */
export function PipelineBoard({ base }: { base: "/admin/orders" | "/employee/orders" }) {
  const [data, setData] = useState<Pipeline | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [onlyDelayed, setOnlyDelayed] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    orderReportsService
      .pipeline()
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => setError(errorMessage(e)))
      .finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    load();
  }, [load]);
  useVisibleInterval(load, 60_000); // v2.119: paused while the app is in the background

  return (
    <>
      <PageHeader
        title="Order pipeline"
        subtitle={data ? `Updated ${formatDateTime(data.generated_at)} · refreshes every minute` : "Every open order by stage"}
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href={`${base}/reports`} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <BarChart3 className="h-4 w-4" aria-hidden /> Order reports
            </Link>
            <Button variant="secondary" loading={loading} onClick={load}>
              <RefreshCw className="h-4 w-4" aria-hidden /> Refresh
            </Button>
          </div>
        }
      />
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}
      {!data && !error && <Spinner />}
      {data?.warnings_paused && (
        <div className="mb-3"><Alert tone="amber">Order warnings are paused by the Boss — no delay or overdue marks until they are resumed.</Alert></div>
      )}
      {data && (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Open orders" value={data.open} />
            <Stat label="Delayed in stage" value={data.delayed} tone={data.delayed ? "red" : undefined} />
            <Stat label="Past delivery date" value={data.delivery_overdue} tone={data.delivery_overdue ? "amber" : undefined} />
            <Stat label="Completed, last 7 days" value={data.completed_last_7_days} tone="green" />
          </div>
          <label className="mb-3 inline-flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" className="h-4 w-4" checked={onlyDelayed} onChange={(e) => setOnlyDelayed(e.target.checked)} />
            Show only delayed orders
          </label>
          <BoardScroller>
              {data.columns.map((c) => {
                const cards = onlyDelayed ? c.orders.filter((o) => o.delayed) : c.orders;
                const late = c.orders.filter((o) => o.delayed).length;
                return (
                  <section key={c.stage} className="flex h-full w-72 shrink-0 flex-col rounded-xl bg-slate-100/70 p-2" aria-label={c.label}>
                    <header className="mb-2 flex items-center justify-between px-1">
                      <h2 className="text-sm font-semibold text-slate-800">{c.label}</h2>
                      <div className="flex items-center gap-1">
                        {late > 0 && <Badge tone="red">{late} late</Badge>}
                        <Badge tone="slate">{c.orders.length}</Badge>
                      </div>
                    </header>
                    <p className="mb-2 px-1 text-xs text-slate-500">{c.target_hours ? `Target ${formatHours(c.target_hours)}` : "No target"}</p>
                    <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-0.5">
                      {cards.map((o) => <OrderCard key={o.id} o={o} href={`${base}/${o.id}`} />)}
                      {cards.length === 0 && <p className="px-1 py-6 text-center text-xs text-slate-400">No orders</p>}
                    </div>
                  </section>
                );
              })}
          </BoardScroller>
        </>
      )}
    </>
  );
}

/**
 * The board fits the window height, so its horizontal scrollbar is always on screen (each column scrolls up/down on
 * its own). Arrow buttons and dragging empty board space with the mouse also move it left and right.
 */
function BoardScroller({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; left: number } | null>(null);
  const [edges, setEdges] = useState({ left: false, right: false });

  const update = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    setEdges({ left: el.scrollLeft > 4, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 4 });
  }, []);
  useEffect(() => {
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [update]);

  const by = (dir: number) => ref.current?.scrollBy({ left: dir * 600, behavior: "smooth" });

  return (
    <div className="relative -mx-4 px-4">
      {edges.left && (
        <button type="button" onClick={() => by(-1)} aria-label="Scroll left"
          className="absolute left-1 top-1/2 z-10 -translate-y-1/2 rounded-full border border-slate-200 bg-white/95 p-2 shadow-md hover:bg-slate-50">
          <ChevronLeft className="h-5 w-5 text-slate-700" />
        </button>
      )}
      {edges.right && (
        <button type="button" onClick={() => by(1)} aria-label="Scroll right"
          className="absolute right-1 top-1/2 z-10 -translate-y-1/2 rounded-full border border-slate-200 bg-white/95 p-2 shadow-md hover:bg-slate-50">
          <ChevronRight className="h-5 w-5 text-slate-700" />
        </button>
      )}
      <div
        ref={ref}
        onScroll={update}
        onMouseDown={(e) => {
          if ((e.target as HTMLElement).closest("a,button,input")) return;
          drag.current = { x: e.clientX, left: ref.current?.scrollLeft ?? 0 };
        }}
        onMouseMove={(e) => {
          if (!drag.current || !ref.current) return;
          ref.current.scrollLeft = drag.current.left - (e.clientX - drag.current.x);
        }}
        onMouseUp={() => { drag.current = null; }}
        onMouseLeave={() => { drag.current = null; }}
        className="board-scroll h-[calc(100vh-17rem)] min-h-[420px] overflow-x-scroll overflow-y-hidden pb-2"
      >
        <div className="flex h-full min-w-max gap-3">{children}</div>
      </div>
    </div>
  );
}

function OrderCard({ o, href }: { o: PipelineCard; href: string }) {
  const pct = o.target_hours ? Math.min(100, (o.hours_in_stage / o.target_hours) * 100) : 0;
  return (
    <Link href={href} className={cx("block rounded-lg border bg-white p-3 shadow-sm hover:border-navy-300", o.delayed ? "border-red-300" : "border-slate-200")}>
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-xs font-semibold text-slate-600">{o.order_code}</span>
        <PriorityTag priority={o.priority} />
      </div>
      <div className="mt-1 truncate font-medium text-slate-900">{o.customer_company || o.customer_name}</div>
      <div className="truncate text-xs text-slate-500">
        {o.product} · {o.quantity} {o.unit}
        {o.city ? ` · ${o.city}` : ""}
      </div>
      <div className="mt-2 text-xs text-slate-600">{o.status_label}</div>
      <div className="mt-2 flex items-center justify-between text-xs">
        <span className={cx("inline-flex items-center gap-1", o.delayed ? "font-semibold text-red-700" : "text-slate-600")}>
          {o.delayed && <AlertTriangle className="h-3.5 w-3.5" aria-hidden />}
          {formatHours(o.hours_in_stage)} in stage
        </span>
      </div>
      {o.target_hours && (
        <div className="mt-1.5 h-1.5 rounded-full bg-slate-100" aria-hidden>
          <div className={cx("h-1.5 rounded-full", o.delayed ? "bg-red-500" : pct > 75 ? "bg-amber-500" : "bg-emerald-500")} style={{ width: `${pct}%` }} />
        </div>
      )}
      {(o.salesperson || o.designer) && (
        <div className="mt-2 truncate text-xs text-slate-400">
          {o.salesperson}
          {o.designer ? ` · ${o.designer}` : ""}
        </div>
      )}
    </Link>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: "red" | "amber" | "green" }) {
  const cls = tone === "red" ? "text-red-700" : tone === "amber" ? "text-amber-700" : tone === "green" ? "text-emerald-700" : "text-slate-900";
  return (
    <Card className="p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cx("text-2xl font-semibold", cls)}>{value}</div>
    </Card>
  );
}
