"use client";

import { useEffect, useState } from "react";

import { Alert, Badge, Card, cx, PageHeader, SelectField, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { perfService, type PerfDevice, type PerfReport } from "@/services/perf";

/** v2.119.0 (Boss, 2 Jan 2027): how fast the CRM opens on each person's phone / PC — to find what makes it slow. */
const PAGE_NAMES: [RegExp, string][] = [
  [/\/orders\/:id$/, "Order page"], [/\/orders\/new/, "New sales order"], [/\/orders$/, "Sales Orders list"],
  [/\/dashboard$/, "Dashboard"], [/\/tasks\/:id$/, "Task page"], [/\/tasks$/, "Tasks"], [/\/boards/, "Boards"],
  [/\/notifications/, "Notifications"], [/\/messages|\/conversations/, "Messages"], [/\/groups/, "Groups"],
  [/\/lead-reports/, "Lead reports"], [/\/whatsapp-leads/, "WhatsApp Leads"], [/\/bills/, "Bills"],
];
const pageName = (p: string) => PAGE_NAMES.find(([r]) => r.test(p))?.[1] ?? p;

function speedTone(s: number | null): "green" | "amber" | "red" | "slate" {
  if (s === null) return "slate";
  return s <= 2 ? "green" : s <= 5 ? "amber" : "red";
}
function Secs({ s }: { s: number | null }) {
  return <Badge tone={speedTone(s)}>{s === null ? "—" : `${s.toFixed(1)} s`}</Badge>;
}
function devText(d: PerfDevice | null): string {
  if (!d) return "—";
  return [d.device, d.os, d.memory_gb ? `${d.memory_gb} GB RAM${d.memory_gb >= 8 ? "+" : ""}` : null, d.cpus ? `${d.cpus} cores` : null,
    d.net ? d.net.toUpperCase() : null, d.installed ? "installed app" : d.browser].filter(Boolean).join(" · ");
}

export function SpeedReport() {
  const [days, setDays] = useState("7");
  const [userId, setUserId] = useState("");
  const [kind, setKind] = useState("");
  const [r, setR] = useState<PerfReport | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    setErr(null);
    perfService.report(Number(days), userId, kind).then(setR).catch((e) => setErr(errorMessage(e)));
  }, [days, userId, kind]);

  const open = r?.overall.find((o) => o.kind === "open");
  const page = r?.overall.find((o) => o.kind === "page");
  return (
    <>
      <PageHeader title="Speed report"
        subtitle="How long the CRM takes on each person's phone or PC — measured on their device. “Typical” is the middle value; “slow 10%” is what the slowest tenth of the times are above. Green ≤ 2 s · amber ≤ 5 s · red above." />
      <Card className="mb-4 grid gap-3 p-3 sm:grid-cols-3">
        <SelectField label="Period" name="sp-days" value={days} onChange={setDays}
          options={[{ value: "1", label: "Last 24 hours" }, { value: "7", label: "Last 7 days" }, { value: "30", label: "Last 30 days" }, { value: "60", label: "Last 60 days" }]} />
        <SelectField label="Person" name="sp-user" value={userId} onChange={setUserId}
          options={[{ value: "", label: "Everyone" }, ...(r?.users ?? []).map((u) => ({ value: String(u.id), label: u.name }))]} />
        <SelectField label="What" name="sp-kind" value={kind} onChange={setKind}
          options={[{ value: "", label: "Opening the app + moving between pages" }, { value: "open", label: "Opening the app" }, { value: "page", label: "Moving between pages" }]} />
      </Card>
      {err && <div className="mb-3"><Alert>{err}</Alert></div>}
      {!r ? (!err && <Spinner />) : (
        <>
          <div className="mb-4 grid gap-3 sm:grid-cols-2">
            {[["Opening the app", open], ["Moving to another page", page]].map(([label, o]) => {
              const x = o as typeof open;
              return (
                <Card key={label as string} className="p-4">
                  <div className="text-xs text-slate-500">{label as string}</div>
                  {x ? (
                    <div className="mt-1 flex flex-wrap items-baseline gap-3">
                      <span className="text-3xl font-bold tabular-nums text-slate-900">{x.median_s?.toFixed(1) ?? "—"} s</span>
                      <span className="text-sm text-slate-600">typical · slow 10%: <b>{x.p90_s?.toFixed(1) ?? "—"} s</b> · {x.samples} times measured</span>
                    </div>
                  ) : <p className="mt-1 text-sm text-slate-400">Nothing measured yet — it fills in as people use the CRM.</p>}
                </Card>
              );
            })}
          </div>

          <Card className="mb-4 overflow-x-auto">
            <div className="border-b border-slate-100 px-4 py-2 text-sm font-semibold text-slate-900">By person (slowest first)</div>
            <table className="w-full min-w-[720px] text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>
                <th className="px-3 py-2">Person</th><th className="px-3 py-2">Typical</th><th className="px-3 py-2">Slow 10%</th>
                <th className="px-3 py-2">Measured</th><th className="px-3 py-2">Over 30 s</th><th className="px-3 py-2">Their device (latest)</th>
              </tr></thead>
              <tbody>
                {r.people.length === 0 && <tr><td colSpan={6} className="px-3 py-4 text-slate-400">No data yet.</td></tr>}
                {r.people.map((p) => (
                  <tr key={p.user_id ?? 0} className="border-t border-slate-100">
                    <td className="px-3 py-2 font-medium text-slate-900">{p.name}</td>
                    <td className="px-3 py-2"><Secs s={p.median_s} /></td>
                    <td className="px-3 py-2"><Secs s={p.p90_s} /></td>
                    <td className="px-3 py-2 tabular-nums text-slate-600">{p.samples}</td>
                    <td className={cx("px-3 py-2 tabular-nums", p.timeouts ? "font-semibold text-red-700" : "text-slate-400")}>{p.timeouts}</td>
                    <td className="px-3 py-2 text-xs text-slate-600">{devText(p.device)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>

          <div className="mb-4 grid gap-4 lg:grid-cols-3">
            <Card className="overflow-x-auto lg:col-span-2">
              <div className="border-b border-slate-100 px-4 py-2 text-sm font-semibold text-slate-900">By page (slowest first)</div>
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>
                  <th className="px-3 py-2">Page</th><th className="px-3 py-2">Typical</th><th className="px-3 py-2">Slow 10%</th><th className="px-3 py-2">Slowest</th><th className="px-3 py-2">Measured</th>
                </tr></thead>
                <tbody>
                  {r.pages.map((p, i) => (
                    <tr key={i} className="border-t border-slate-100">
                      <td className="px-3 py-2"><span className="font-medium text-slate-900">{pageName(p.path)}</span>
                        <span className="ml-1 text-xs text-slate-400">{p.kind === "open" ? "(opening the app here)" : ""} {p.path}</span></td>
                      <td className="px-3 py-2"><Secs s={p.median_s} /></td>
                      <td className="px-3 py-2"><Secs s={p.p90_s} /></td>
                      <td className="px-3 py-2 tabular-nums text-xs text-slate-600">{p.max_s?.toFixed(1)} s</td>
                      <td className="px-3 py-2 tabular-nums text-slate-600">{p.samples}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <Card className="overflow-x-auto">
              <div className="border-b border-slate-100 px-4 py-2 text-sm font-semibold text-slate-900">By phone memory (RAM)</div>
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>
                  <th className="px-3 py-2">RAM</th><th className="px-3 py-2">Typical</th><th className="px-3 py-2">Slow 10%</th><th className="px-3 py-2">#</th>
                </tr></thead>
                <tbody>
                  {r.by_memory.map((m, i) => (
                    <tr key={i} className="border-t border-slate-100">
                      <td className="px-3 py-2 text-slate-800">{m.memory_gb === null ? "Not told (iPhone / Firefox)" : `${m.memory_gb} GB${m.memory_gb >= 8 ? " or more" : ""}`}</td>
                      <td className="px-3 py-2"><Secs s={m.median_s} /></td>
                      <td className="px-3 py-2"><Secs s={m.p90_s} /></td>
                      <td className="px-3 py-2 tabular-nums text-slate-600">{m.samples}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="px-4 py-2 text-[11px] text-slate-400">Phones report RAM rounded (0.5, 1, 2, 4, 8 = 8 or more).</p>
            </Card>
          </div>

          <Card className="overflow-x-auto">
            <div className="border-b border-slate-100 px-4 py-2 text-sm font-semibold text-slate-900">40 slowest loads</div>
            <table className="w-full min-w-[760px] text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>
                <th className="px-3 py-2">When</th><th className="px-3 py-2">Person</th><th className="px-3 py-2">Page</th><th className="px-3 py-2">Time</th><th className="px-3 py-2">Device</th>
              </tr></thead>
              <tbody>
                {r.slowest.map((s, i) => (
                  <tr key={i} className="border-t border-slate-100">
                    <td className="whitespace-nowrap px-3 py-2 text-xs text-slate-600">{formatDateTime(s.at)}</td>
                    <td className="px-3 py-2 text-slate-900">{s.name}</td>
                    <td className="px-3 py-2 text-xs">{pageName(s.path)} {s.kind === "open" ? "(opening)" : ""}</td>
                    <td className="px-3 py-2"><Secs s={s.seconds} />{s.timed_out && <span className="ml-1 text-xs text-red-700">over 30 s</span>}</td>
                    <td className="px-3 py-2 text-xs text-slate-600">{devText(s.device)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}
    </>
  );
}
