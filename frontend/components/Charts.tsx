"use client";

// Chart building blocks (Recharts). Colours come from a validated, colour-blind-safe
// palette: categorical slots in fixed order, a one-hue ordinal ramp for priority.
// Every chart on a page is paired with a table of the same numbers.

import type { ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export const SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]; // slots 1-3, fixed order
export const PRIORITY_RAMP = { low: "#86b6ef", medium: "#5598e7", high: "#256abf", critical: "#184f95" };

const AXIS = { stroke: "#a3a29c", fontSize: 12, tickLine: false, axisLine: false } as const;
const GRID = "#ecebe8";
const SURFACE = "#ffffff";

type SeriesDef = { key: string; label: string; color: string };
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Row = Record<string, any>;

function TooltipBox({ active, payload, label, labelFormat }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string | number; labelFormat?: (l: string) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-medium text-slate-900">{labelFormat ? labelFormat(String(label)) : label}</div>
      {payload.map((p) => (
        <div key={p.name} className="flex items-center gap-2 text-slate-600">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: p.color }} aria-hidden />
          <span className="flex-1">{p.name}</span>
          <span className="font-medium tabular-nums text-slate-900">{p.value}</span>
        </div>
      ))}
    </div>
  );
}

function LegendRow({ series }: { series: SeriesDef[] }) {
  if (series.length < 2) return null;
  return (
    <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
      {series.map((s) => (
        <span key={s.key} className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} aria-hidden />
          {s.label}
        </span>
      ))}
    </div>
  );
}

export function ChartCard({ title, subtitle, children, actions }: { title: string; subtitle?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
          {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
        </div>
        {actions}
      </div>
      {children}
    </div>
  );
}

/** Grouped (or stacked) vertical bars per category, e.g. per employee. */
/** v2.94: with upright labels, show every label up to ~35 bars, then every 2nd / 3rd … so they never overlap. */
function everyNth(n: number): number {
  return n <= 35 ? 0 : Math.ceil(n / 35) - 1;
}

export function CategoryBars({
  data,
  category,
  series,
  stacked = false,
  height = 260,
  verticalLabels = false,
}: {
  data: Row[];
  category: string;
  series: SeriesDef[];
  stacked?: boolean;
  height?: number;
  /** v2.94: labels under the bars stand upright (many dates) */
  verticalLabels?: boolean;
}) {
  if (data.length === 0) return <p className="py-10 text-center text-sm text-slate-500">No data for this period.</p>;
  return (
    <>
      <LegendRow series={series} />
      <div style={{ height }} role="img" aria-label={`Chart of ${series.map((s) => s.label).join(", ")} by ${category}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 4, bottom: verticalLabels ? 8 : 0, left: -18 }} barGap={2} barCategoryGap="24%">
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey={category} {...AXIS} interval={verticalLabels ? everyNth(data.length) : 0}
              angle={verticalLabels ? -90 : 0} textAnchor={verticalLabels ? "end" : "middle"}
              height={verticalLabels ? 56 : 30} dy={verticalLabels ? 4 : 0}
              tickFormatter={(v: unknown) => {
                const t = String(v);
                return t.length > 12 ? `${t.slice(0, 11)}…` : t;
              }} />
            <YAxis {...AXIS} allowDecimals={false} />
            <Tooltip cursor={{ fill: "#f4f4f2" }} content={<TooltipBox />} />
            {series.map((s, i) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                name={s.label}
                fill={s.color}
                stackId={stacked ? "a" : undefined}
                stroke={stacked ? SURFACE : undefined}
                strokeWidth={stacked ? 2 : 0}
                radius={!stacked || i === series.length - 1 ? [4, 4, 0, 0] : 0}
                maxBarSize={36}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

/** Horizontal bars — good for long labels (statuses, names). */
export function HorizontalBars({
  data,
  category,
  series,
  stacked = false,
}: {
  data: Row[];
  category: string;
  series: SeriesDef[];
  stacked?: boolean;
}) {
  if (data.length === 0) return <p className="py-10 text-center text-sm text-slate-500">No data.</p>;
  const height = Math.max(120, data.length * 34 + 30);
  return (
    <>
      <LegendRow series={series} />
      <div style={{ height }} role="img" aria-label={`Bar chart by ${category}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }} barCategoryGap="22%">
            <CartesianGrid horizontal={false} stroke={GRID} />
            <XAxis type="number" {...AXIS} allowDecimals={false} />
            <YAxis type="category" dataKey={category} {...AXIS} width={128} tick={{ fill: "#52514e", fontSize: 12 }} />
            <Tooltip cursor={{ fill: "#f4f4f2" }} content={<TooltipBox />} />
            {series.map((s, i) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                name={s.label}
                fill={s.color}
                stackId={stacked ? "a" : undefined}
                stroke={stacked ? SURFACE : undefined}
                strokeWidth={stacked ? 2 : 0}
                radius={!stacked || i === series.length - 1 ? [0, 4, 4, 0] : 0}
                maxBarSize={22}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

/** Lines over time with a crosshair tooltip. */
export function TrendLines({
  data,
  x,
  series,
  xFormat,
  verticalLabels = false,
}: {
  data: Row[];
  x: string;
  series: SeriesDef[];
  xFormat: (v: string) => string;
  verticalLabels?: boolean; // v2.94
}) {
  if (data.length === 0) return <p className="py-10 text-center text-sm text-slate-500">No data for this period.</p>;
  return (
    <>
      <LegendRow series={series} />
      <div style={{ height: 240 }} role="img" aria-label="Trend over time">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 6, right: 8, bottom: verticalLabels ? 8 : 0, left: -18 }}>
            <CartesianGrid vertical={false} stroke={GRID} />
            {verticalLabels ? (
              <XAxis dataKey={x} {...AXIS} tickFormatter={(v: unknown) => xFormat(String(v))} interval={everyNth(data.length)}
                angle={-90} textAnchor="end" height={56} dy={4} />
            ) : (
              <XAxis dataKey={x} {...AXIS} tickFormatter={(v: unknown) => xFormat(String(v))} minTickGap={24} />
            )}
            <YAxis {...AXIS} allowDecimals={false} />
            <Tooltip cursor={{ stroke: "#a3a29c", strokeDasharray: "3 3" }} content={<TooltipBox labelFormat={xFormat} />} />
            {series.map((s) => (
              <Line
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.label}
                stroke={s.color}
                strokeWidth={2}
                dot={data.length <= 31 ? { r: 3, strokeWidth: 0, fill: s.color } : false}
                activeDot={{ r: 5, stroke: SURFACE, strokeWidth: 2 }}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}
