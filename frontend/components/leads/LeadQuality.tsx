"use client";

import { ArrowLeft, ChevronLeft, ChevronRight, ExternalLink, Lock, PenLine } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Alert, Badge, Button, Card, cx, Field, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  adSetsService, cplText, dayLabel, isoDay, QUALITY_ORDER, QUALITY_TONE, rupees, STATUS_TONE,
  type QualityDay, type QualityHistory, type QualityKey,
} from "@/services/leadReports";

type Base = "/admin/lead-quality" | "/employee/lead-quality";
const ago = (k: number) => { const d = new Date(); d.setDate(d.getDate() - k); return isoDay(d); };

/** v2.106: the daily lead quality report — list of days. */
export function LeadQualityHome({ base }: { base: Base }) {
  const [start, setStart] = useState(ago(29));
  const [end, setEnd] = useState(ago(0));
  const [h, setH] = useState<QualityHistory | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!start || !end) return;
    adSetsService.qualityHistory(start, end).then(setH).catch((e) => setError(errorMessage(e)));
  }, [start, end]);

  if (error && !h) return <Alert>{error}</Alert>;
  if (!h) return <Spinner />;
  const latest = h.days.find((d) => d.report_date === h.latest_complete);

  return (
    <>
      <PageHeader
        title="Lead quality"
        subtitle={`For each ad set: how many leads were analysed, their quality and observations. Due daily by ${h.due_time}${h.people.length ? `, filled by ${h.people.join(", ")}` : ""}.`}
        actions={
          <Link href={`${base}/${h.latest_complete}`} className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-navy-800">
            <PenLine className="h-4 w-4" aria-hidden /> {h.can_fill && !(latest && latest.ad_sets) ? "Fill latest report" : "Latest report"}
          </Link>
        }
      />
      {!h.people.length && <div className="mb-3"><Alert tone="amber">Nobody fills this report yet. Tick &quot;Daily lead quality report&quot; for a person in Employee Management.</Alert></div>}
      <Card className="mb-4 flex flex-wrap items-end gap-2 p-3">
        <Field label="From" name="lq-start" type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} />
        <Field label="To" name="lq-end" type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} />
      </Card>
      <Card className="overflow-x-auto p-0">
        <table className="w-full min-w-[720px] text-sm">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
              <th className="px-3 py-2 font-medium">Report</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 text-right font-medium">Ad sets</th>
              <th className="px-3 py-2 text-right font-medium">Analysed</th>
              <th className="px-3 py-2 font-medium">Quality</th>
              <th className="px-3 py-2 font-medium">By</th>
            </tr>
          </thead>
          <tbody>
            {h.days.map((d) => (
              <tr key={d.report_date} className="border-b border-slate-100 hover:bg-slate-50">
                <td className="px-3 py-2"><Link href={`${base}/${d.report_date}`} className="font-medium text-navy-700 hover:underline">{d.period_label}</Link></td>
                <td className="px-3 py-2"><Badge tone={STATUS_TONE[d.status]}>{d.status_label}</Badge></td>
                <td className="px-3 py-2 text-right tabular-nums">{d.ad_sets || "—"}</td>
                <td className="px-3 py-2 text-right tabular-nums">{d.ad_sets ? d.analysed : "—"}</td>
                <td className="px-3 py-2">
                  <div className="flex flex-wrap gap-1">
                    {QUALITY_ORDER.filter((k) => d.counts[k]).map((k) => <Badge key={k} tone={QUALITY_TONE[k]}>{h.quality[k]} {d.counts[k]}</Badge>)}
                  </div>
                </td>
                <td className="px-3 py-2 text-xs text-slate-600">{d.submitted_by ? `${d.submitted_by} · ${formatDateTime(d.submitted_at)}` : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  );
}

type Draft = { analysed: string; quality: QualityKey | ""; observation: string };

/** v2.106: one day's lead quality: rate each ad set (Satish Sir), or view it. */
export function LeadQualityForm({ base, day }: { base: Base; day: string }) {
  const router = useRouter();
  const [q, setQ] = useState<QualityDay | null>(null);
  const [rows, setRows] = useState<Record<number, Draft>>({});
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  function fill(r: QualityDay) {
    setQ(r);
    const d: Record<number, Draft> = {};
    for (const l of r.lines) d[l.id] = { analysed: l.analysed !== null ? String(l.analysed) : "", quality: l.quality ?? "", observation: l.observation ?? "" };
    setRows(d);
    setEditing(!r.exists && r.can_edit);
  }
  useEffect(() => {
    adSetsService.quality(day).then(fill).catch((e) => setError(errorMessage(e)));
  }, [day]);

  if (error && !q) return <Alert>{error}</Alert>;
  if (!q) return <Spinner />;
  const editable = editing && q.can_edit;
  const set = (id: number, patch: Partial<Draft>) => setRows((rs) => ({ ...rs, [id]: { ...rs[id], ...patch } }));
  const rated = q.lines.filter((l) => rows[l.id]?.quality);
  const incomplete = !rated.length || rated.some((l) => rows[l.id].analysed.trim() === "");

  async function save() {
    setBusy(true);
    setError(null);
    setSaved(null);
    try {
      const body = q!.lines.map((l) => {
        const r = rows[l.id];
        return { ad_set_id: l.id, analysed: r.analysed.trim() === "" ? null : Math.max(0, Math.floor(Number(r.analysed) || 0)), quality: r.quality || null, observation: r.observation.trim() || null };
      }).filter((x) => x.quality);
      const r = await adSetsService.saveQuality(day, body);
      const was = q!.exists;
      fill(r);
      setEditing(false);
      setSaved(was ? "Corrected." : "Submitted. The Boss has been notified.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const shift = (k: number) => { const [y, m, d] = day.split("-").map(Number); return isoDay(new Date(y, m - 1, d + k)); };
  const nav = "inline-flex items-center rounded-lg border border-slate-300 bg-white px-2 py-2 text-slate-700 hover:bg-slate-50";
  const today = isoDay(new Date());

  return (
    <>
      <PageHeader
        title={`Lead quality · ${q.period_label}`}
        subtitle={`Rate the leads of each ad set from these 24 hours (${dayLabel(day)}). Due ${formatDateTime(q.due_at)}.`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link href={base} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <ArrowLeft className="h-4 w-4" aria-hidden /> All days
            </Link>
            <Link href={`${base}/${shift(-1)}`} className={nav} aria-label="Previous day"><ChevronLeft className="h-4 w-4" aria-hidden /></Link>
            <input type="date" aria-label="Report date" value={day} max={today} onChange={(e) => e.target.value && router.push(`${base}/${e.target.value}`)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            {shift(1) <= today
              ? <Link href={`${base}/${shift(1)}`} className={nav} aria-label="Next day"><ChevronRight className="h-4 w-4" aria-hidden /></Link>
              : <span className={cx(nav, "pointer-events-none opacity-40")} aria-hidden><ChevronRight className="h-4 w-4" /></span>}
          </div>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={STATUS_TONE[q.status]}>{q.status_label}</Badge>
        {q.submitted_by && <span className="text-slate-600">by {q.submitted_by} · {formatDateTime(q.submitted_at)}</span>}
        {q.updated_by && q.updated_at && q.updated_at !== q.submitted_at && <span className="text-slate-500">· last changed by {q.updated_by} {formatDateTime(q.updated_at)}</span>}
        {q.exists && !q.can_edit && <span className="inline-flex items-center gap-1 text-slate-500"><Lock className="h-3.5 w-3.5" aria-hidden /> Locked</span>}
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {saved && <div className="mb-3"><Alert tone="green">{saved}</Alert></div>}
      {!q.lead_report_in && (editable || !q.exists) && (
        <div className="mb-3"><Alert tone="amber">The lead report for this day isn&apos;t in yet, so lead counts aren&apos;t shown. The running ad sets are listed.</Alert></div>
      )}
      {!q.exists && !q.can_edit && (
        <div className="mb-3"><Alert tone={q.status === "missing" ? "red" : "amber"}>{q.status === "missing" ? "Not submitted." : "Not submitted yet."}{q.people.length ? ` ${q.people.join(", ")} fills this report.` : ""}</Alert></div>
      )}
      {q.lines.length === 0 ? (
        <Card className="p-6 text-center text-sm text-slate-500">No ad sets for this day.</Card>
      ) : (editable || q.exists) && (
        <div className="space-y-3">
          {q.lines.map((l) => {
            const r = rows[l.id] ?? { analysed: "", quality: "", observation: "" };
            if (!editable && !l.quality) return null;
            return (
              <Card key={l.id} className="p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="font-semibold text-slate-900">{l.name}</h3>
                    <p className="text-xs text-slate-500">
                      {l.business_label} · {l.platform_label}
                      {l.leads !== null && <> · <b className="text-slate-700">{l.leads} leads</b></>}
                      {q.show_money && l.spend !== null && l.leads !== null && <> · {rupees(l.spend)} · CPL {cplText(l.spend, l.leads)}</>}
                    </p>
                    {l.whatsapp_number && <p className="text-xs text-slate-500">WhatsApp {l.whatsapp_number}{l.whatsapp_holder && ` · held by ${l.whatsapp_holder}`}</p>}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {l.reel_links.map((x, i) => (
                      <a key={x} href={x} target="_blank" rel="noreferrer" title={x} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-navy-700 hover:bg-slate-200">
                        Reel {i + 1} <ExternalLink className="h-3 w-3" aria-hidden />
                      </a>
                    ))}
                  </div>
                </div>
                {l.targeting && <details className="mt-1 text-xs text-slate-600"><summary className="cursor-pointer text-slate-500">Targeting</summary><p className="mt-1 whitespace-pre-wrap">{l.targeting}</p></details>}
                {editable ? (
                  <div className="mt-3 grid gap-3 sm:grid-cols-[8rem_1fr]">
                    <div>
                      <label htmlFor={`an-${l.id}`} className="mb-1 block text-xs font-medium text-slate-700">Leads analysed</label>
                      <input id={`an-${l.id}`} type="number" min={0} step={1} inputMode="numeric" value={r.analysed} onChange={(e) => set(l.id, { analysed: e.target.value })}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                      {l.leads !== null && r.analysed !== "" && Number(r.analysed) > l.leads && <p className="mt-1 text-xs text-amber-700">More than the {l.leads} leads in the report</p>}
                    </div>
                    <div>
                      <span className="mb-1 block text-xs font-medium text-slate-700">Quality</span>
                      <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={`Quality of ${l.name}`}>
                        {QUALITY_ORDER.map((k) => (
                          <button key={k} type="button" role="radio" aria-checked={r.quality === k} onClick={() => set(l.id, { quality: r.quality === k ? "" : k })}
                            className={cx("rounded-full border px-3 py-1.5 text-sm", r.quality === k ? qualityOn[k] : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50")}>
                            {q.quality_options[k]}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="sm:col-span-2">
                      <label htmlFor={`ob-${l.id}`} className="mb-1 block text-xs font-medium text-slate-700">Observation</label>
                      <textarea id={`ob-${l.id}`} rows={2} maxLength={3000} value={r.observation} onChange={(e) => set(l.id, { observation: e.target.value })}
                        placeholder="e.g. Most are genuine doctors, 3 wrong numbers, many asking only for price"
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                    </div>
                  </div>
                ) : (
                  <div className="mt-2 text-sm">
                    <Badge tone={QUALITY_TONE[l.quality!]}>{l.quality_label}</Badge>
                    <span className="ml-2 text-slate-600">{l.analysed} analysed</span>
                    {l.observation && <p className="mt-1 whitespace-pre-wrap text-slate-700">{l.observation}</p>}
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-center justify-end gap-2">
        {editable ? (
          <>
            {incomplete && <span className="text-xs text-slate-500">Choose the quality of at least one ad set, and enter leads analysed for each one you rate. Ad sets you leave unrated are skipped.</span>}
            {q.exists && <Button variant="secondary" onClick={() => fill(q)}>Cancel</Button>}
            <Button loading={busy} disabled={busy || incomplete} onClick={() => void save()}>{q.exists ? "Save correction" : "Submit"}</Button>
          </>
        ) : q.exists && q.can_edit && <Button variant="secondary" onClick={() => setEditing(true)}>Correct report</Button>}
      </div>
    </>
  );
}

const qualityOn: Record<QualityKey, string> = {
  excellent: "border-green-600 bg-green-600 text-white",
  good: "border-navy-900 bg-navy-900 text-white",
  average: "border-slate-600 bg-slate-600 text-white",
  below_average: "border-amber-500 bg-amber-500 text-white",
  bad: "border-red-600 bg-red-600 text-white",
};
