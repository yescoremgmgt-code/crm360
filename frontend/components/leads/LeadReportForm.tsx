"use client";

import { ArrowLeft, CalendarCog, ChevronLeft, ChevronRight, Download, ExternalLink, ImagePlus, Lock, LockOpen, Plus, Settings2, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { Alert, Badge, Button, Card, cx, Field, Modal, PageHeader, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  adSetsService, cplText, dayLabel, isoDay, leadReportsService, n, NO_LEADS_NOTE, rupees, STATUS_TONE,
  type AdSet, type FundIn, type LeadConfig, type LeadReport, type LeadRow,
} from "@/services/leadReports";

// v2.106: a row may be one ad set (name, budget and reels come from the ad set; spend and leads are typed)
type Draft = { business: string; platform: string; leads: string; spend: string; note: string;
  ad_set_id?: number; name?: string; budget?: number | null; links?: string[]; bl?: string; pl?: string };
const blank = (business = "yes_print", platform = "meta"): Draft => ({ business, platform, leads: "", spend: "", note: "" });
// v2.56: Meta and Google spend comes from the ad funds; Website is typed (usually 0)
const FUNDED = ["meta", "google"];
type FundDraft = { available: string; added: string; opening: string };
const pk = (b: string, p: string) => `${b}|${p}`;
const num = (v: string) => (v.trim() === "" ? null : Math.max(0, Number(v) || 0));

/** One day's lead report: view it, or fill/correct it (Hitesh; the Boss can always). */
export function LeadReportForm({ base, day }: { base: "/admin/lead-reports" | "/employee/lead-reports"; day: string }) {
  const router = useRouter();
  const [cfg, setCfg] = useState<LeadConfig | null>(null);
  const [rep, setRep] = useState<LeadReport | null>(null);
  const [rows, setRows] = useState<Draft[]>([blank()]);
  const [sets, setSets] = useState<AdSet[]>([]); // v2.106
  const [funds, setFunds] = useState<Record<string, FundDraft>>({}); // v2.56
  const [remarks, setRemarks] = useState("");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [moveOpen, setMoveOpen] = useState(false);
  const [moveTo, setMoveTo] = useState("");
  const [moveWhy, setMoveWhy] = useState("");
  const [moveErr, setMoveErr] = useState<string | null>(null);

  function fill(r: LeadReport, adSets: AdSet[] = sets) {
    setRep(r);
    const own = r.rows.filter((x) => x.note !== NO_LEADS_NOTE); // rows the CRM made from the funds are made again
    const toDraft = (x: LeadRow): Draft => ({ business: x.business, platform: x.platform, leads: String(x.leads), spend: String(n(x.spend) ?? ""), note: x.note ?? "" });
    // v2.106: ad set rows first — those saved on this day, then every running ad set not in it yet (left blank)
    const setRows_: Draft[] = own.filter((x) => x.ad_set_id).map((x) => ({
      ...toDraft(x), ad_set_id: x.ad_set_id!, name: x.ad_set_name ?? "Ad set", budget: n(x.budget ?? null), links: x.reel_links ?? [],
      bl: x.business_label, pl: x.platform_label,
    }));
    for (const a of adSets) {
      if (a.status !== "running" || setRows_.some((d) => d.ad_set_id === a.id)) continue;
      setRows_.push({ business: a.business, platform: a.platform, leads: "", spend: "", note: "", ad_set_id: a.id, name: a.name,
        budget: n(a.daily_budget), links: a.reel_links, bl: a.business_label, pl: a.platform_label });
    }
    const manual = own.filter((x) => !x.ad_set_id).map(toDraft);
    setRows([...setRows_, ...(manual.length || setRows_.length ? manual : [blank()])]);
    const f: Record<string, FundDraft> = {};
    for (const x of r.funds ?? []) {
      f[pk(x.business, x.platform)] = { available: String(n(x.available) ?? ""), added: n(x.added) ? String(n(x.added)) : "", opening: x.opening != null ? String(n(x.opening)) : "" };
    }
    setFunds(f);
    setRemarks(r.remarks ?? "");
    setEditing(!r.exists && r.can_edit);
  }

  useEffect(() => {
    setError(null);
    Promise.all([leadReportsService.config(), leadReportsService.get(day), adSetsService.list().catch(() => [] as AdSet[])])
      .then(([c, r, a]) => {
        setCfg(c);
        setSets(a);
        fill(r, a);
      })
      .catch((e) => setError(errorMessage(e)));
  }, [day]);

  // v2.56: the Business + Platform pairs that take funds — those used before, those saved here, and Meta/Google rows
  const pairs = useMemo(() => {
    const out: { key: string; business: string; platform: string; label: string; previous: number | null; previousDate: string | null }[] = [];
    const add = (b: string, p: string) => {
      const key = pk(b, p);
      if (out.some((x) => x.key === key) || !FUNDED.includes(p)) return;
      const prev = rep?.fund_pairs?.find((x) => x.business === b && x.platform === p);
      const bl = cfg?.businesses.find((x) => x.key === b)?.label ?? b;
      const pl = cfg?.platforms.find((x) => x.key === p)?.label ?? p;
      out.push({ key, business: b, platform: p, label: `${bl} – ${pl}`, previous: prev ? n(prev.previous) : null, previousDate: prev?.previous_date ?? null });
    };
    for (const r of rows) if (!r.ad_set_id || r.leads !== "" || r.spend !== "") add(r.business, r.platform);
    for (const x of rep?.funds ?? []) add(x.business, x.platform);
    for (const x of rep?.fund_pairs ?? []) add(x.business, x.platform);
    return out;
  }, [rows, rep, cfg]);

  const used = useMemo(() => {
    const out: Record<string, number | null> = {};
    for (const p of pairs) {
      const f = funds[p.key];
      const avail = f ? num(f.available) : null;
      const start = p.previous ?? (f ? num(f.opening) : null);
      out[p.key] = avail === null || start === null ? null : Math.round((start + (num(f!.added) ?? 0) - avail) * 100) / 100;
    }
    return out;
  }, [pairs, funds]);

  // v2.106: an ad set row counts once leads or spend is typed; blank = didn't run that day (left out)
  const filled = (r: Draft) => !r.ad_set_id || r.leads !== "" || r.spend !== "";
  // pairs that have ad set rows: spend is typed per row (from Ads Manager), not shared from the funds
  const adPairs = useMemo(() => new Set(rows.filter((r) => r.ad_set_id && filled(r)).map((r) => pk(r.business, r.platform))), [rows]);
  const isFunded = (r: Draft) => !r.ad_set_id && FUNDED.includes(r.platform) && !adPairs.has(pk(r.business, r.platform));

  const live = useMemo(() => {
    const parsed = rows.map((r) => ({ ...r, l: r.leads === "" ? 0 : Math.max(0, Math.floor(Number(r.leads) || 0)), s: r.spend === "" ? 0 : Math.max(0, Number(r.spend) || 0) }));
    // Meta / Google rows: the pair's funds used, shared by leads (the last row takes what is left)
    for (const p of pairs) {
      if (adPairs.has(p.key)) continue;
      const u = Math.max(0, used[p.key] ?? 0);
      const idx = parsed.map((r, i) => (pk(r.business, r.platform) === p.key ? i : -1)).filter((i) => i >= 0);
      if (!idx.length) continue;
      const total = idx.reduce((a, i) => a + parsed[i].l, 0);
      let left = u;
      idx.forEach((i, k) => {
        const part = k === idx.length - 1 ? left : total ? Math.round(((u * parsed[i].l) / total) * 100) / 100 : (k === 0 ? left : 0);
        parsed[i].s = part;
        left = Math.round((left - part) * 100) / 100;
      });
    }
    // pairs with funds used but no lead row count as spend too
    const extra = pairs.filter((p) => !parsed.some((r) => filled(r) && pk(r.business, r.platform) === p.key)).reduce((a, p) => a + Math.max(0, used[p.key] ?? 0), 0);
    const leads = parsed.reduce((a, r) => a + r.l, 0);
    const spend = parsed.reduce((a, r) => a + r.s, 0) + extra;
    const byPlatform = (cfg?.platforms ?? []).map((p) => {
      const ps = parsed.filter((r) => r.platform === p.key && filled(r));
      return { ...p, count: ps.length, leads: ps.reduce((a, r) => a + r.l, 0), spend: ps.reduce((a, r) => a + r.s, 0) };
    }).filter((p) => p.count);
    return { parsed, leads, spend, byPlatform };
  }, [rows, cfg, pairs, used, adPairs]);

  if (error && !rep) return <Alert>{error}</Alert>;
  if (!cfg || !rep) return <Spinner />;

  const set = (i: number, patch: Partial<Draft>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const setFund = (key: string, patch: Partial<FundDraft>) =>
    setFunds((f) => ({ ...f, [key]: { ...(f[key] ?? { available: "", added: "", opening: "" }), ...patch } }));
  // v2.56: every Meta / Google pair with a lead row needs its available funds (and an opening balance the first time)
  const rowPairs = new Set(rows.filter((r) => filled(r) && FUNDED.includes(r.platform)).map((r) => pk(r.business, r.platform)));
  const fundsMissing = pairs.filter((p) => rowPairs.has(p.key)).some((p) => {
    const f = funds[p.key];
    return !f || f.available.trim() === "" || (p.previous === null && f.opening.trim() === "");
  });
  const negative = pairs.some((p) => (used[p.key] ?? 0) < 0);
  const halfSet = rows.some((r) => r.ad_set_id && filled(r) && (r.leads === "" || r.spend === ""));
  const incomplete = rows.some((r) => !r.ad_set_id && (r.leads === "" || (!isFunded(r) && r.spend === ""))) || halfSet
    || !rows.some(filled) || fundsMissing || negative;

  async function save() {
    setBusy("save");
    setError(null);
    setSaved(null);
    try {
      const body: LeadRow[] = live.parsed.filter(filled).map((r) => ({ business: r.business, platform: r.platform, leads: r.l, spend: Math.round(r.s * 100) / 100, note: r.note.trim() || null, ad_set_id: r.ad_set_id ?? null }));
      const fundBody: FundIn[] = pairs.filter((p) => funds[p.key] && funds[p.key].available.trim() !== "").map((p) => ({
        business: p.business, platform: p.platform, available: num(funds[p.key].available) ?? 0,
        added: num(funds[p.key].added) ?? 0, opening: p.previous === null ? num(funds[p.key].opening) : null,
      }));
      const r = await leadReportsService.save(day, body, remarks.trim() || null, fundBody);
      fill(r);
      setEditing(false);
      setSaved(rep?.exists ? "Report corrected." : "Report submitted. The Boss has been notified.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  async function upload(file: File) {
    setBusy("shot");
    setError(null);
    try {
      fill(await leadReportsService.uploadScreenshot(day, file));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  async function moveDate() {
    setBusy("move");
    setMoveErr(null);
    try {
      await leadReportsService.moveDate(day, moveTo, moveWhy.trim());
      setMoveOpen(false);
      router.push(`${base}/${moveTo}`);
    } catch (e) {
      setMoveErr(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  async function unlock() {
    setBusy("unlock");
    try {
      fill(await leadReportsService.unlock(day));
      setSaved(`Unlocked. ${cfg?.reporters[0] ?? "The reporter"} can correct it until midnight today and has been notified.`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  const editable = editing && rep.can_edit;
  const shift = (k: number) => {
    const [yy, mm, dd] = day.split("-").map(Number);
    return isoDay(new Date(yy, mm - 1, dd + k));
  };
  const next = shift(1);
  const nav = "inline-flex items-center rounded-lg border border-slate-300 bg-white px-2 py-2 text-slate-700 hover:bg-slate-50";

  return (
    <>
      <PageHeader
        title={`Lead report · ${rep.period_label}`}
        subtitle={cfg.is_reporter
          ? `Leads and amount spent in these 24 hours (${dayLabel(day)}, ${cfg.cutoff_time} to ${cfg.cutoff_time} next day). Due by ${cfg.due_time} when the window ends.`
          : `Full report for this day, filled by ${cfg.reporters.join(", ") || "the lead reporter"}.`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link href={base} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <ArrowLeft className="h-4 w-4" aria-hidden /> All reports
            </Link>
            <Link href={`${base}/${shift(-1)}`} className={nav} aria-label="Previous day" title="Previous day">
              <ChevronLeft className="h-4 w-4" aria-hidden />
            </Link>
            <input
              type="date"
              aria-label="Report window start date"
              title={`Start date of the window (${cfg.cutoff_time} to ${cfg.cutoff_time} next day)`}
              value={day}
              max={cfg.today}
              onChange={(e) => e.target.value && router.push(`${base}/${e.target.value}`)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            {next <= cfg.today ? (
              <Link href={`${base}/${next}`} className={nav} aria-label="Next day" title="Next day">
                <ChevronRight className="h-4 w-4" aria-hidden />
              </Link>
            ) : (
              <span className={cx(nav, "pointer-events-none opacity-40")} aria-hidden><ChevronRight className="h-4 w-4" /></span>
            )}
            {rep.exists && (
              <a href={leadReportsService.exportUrl(day, day)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                <Download className="h-4 w-4" aria-hidden /> Download
              </a>
            )}
          </div>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={STATUS_TONE[rep.status]}>{rep.status_label}</Badge>
        {rep.submitted_by && <span className="text-slate-600">by {rep.submitted_by.full_name} · {formatDateTime(rep.submitted_at)}</span>}
        {rep.updated_by && rep.updated_at && rep.updated_at !== rep.submitted_at && (
          <span className="text-slate-500">· last changed by {rep.updated_by.full_name} {formatDateTime(rep.updated_at)}</span>
        )}
        {rep.exists && !rep.can_edit && <span className="inline-flex items-center gap-1 text-slate-500"><Lock className="h-3.5 w-3.5" aria-hidden /> Locked</span>}
      </div>

      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {saved && <div className="mb-3"><Alert tone="green">{saved}</Alert></div>}
      {!rep.exists && !rep.can_edit && (
        <div className="mb-3">
          <Alert tone={rep.status === "missing" ? "red" : "amber"}>
            {rep.status === "missing"
              ? `Not submitted. It was due ${formatDateTime(rep.due_at)}.`
              : `Not submitted yet. It's due ${formatDateTime(rep.due_at)}.`}
            {!cfg.is_reporter && cfg.reporters.length > 0 && ` ${cfg.reporters.join(", ")} fills this report.`}
          </Alert>
        </div>
      )}

      {editable && !rep.exists && day < cfg.tracking_start && (
        <div className="mb-3">
          <Alert tone="navy">This day is before daily reporting started, so it will be saved as a <b>past record</b> (not late). For many days at once, use <Link href={`${base}/import`} className="font-medium underline">Add past records</Link>.</Alert>
        </div>
      )}
      {/* v2.56: ad funds — funds used = previous available + added − available now; that is the Meta / Google spend */}
      {editable && pairs.length > 0 && (
        <Card className="mb-4 overflow-x-auto p-0">
          <div className="px-3 pt-3">
            <h2 className="text-sm font-semibold text-slate-900">Ad funds</h2>
            <p className="text-xs text-slate-500">
              Enter the funds available in each ad account now, and any funds added since the last report (the amount credited in Ads Manager).
              Funds used = previous available + added − available now. Meta and Google spend comes from this.
            </p>
          </div>
          <table className="mt-2 w-full min-w-[640px] text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                <th className="px-3 py-2 font-medium">Business – Platform</th>
                <th className="px-3 py-2 text-right font-medium">Previous available</th>
                <th className="px-3 py-2 text-right font-medium">Funds added (₹)</th>
                <th className="px-3 py-2 text-right font-medium">Available now (₹)</th>
                <th className="px-3 py-2 text-right font-medium">Funds used</th>
              </tr>
            </thead>
            <tbody>
              {pairs.map((p) => {
                const f = funds[p.key] ?? { available: "", added: "", opening: "" };
                const u = used[p.key];
                const needed = rowPairs.has(p.key);
                return (
                  <tr key={p.key} className="border-b border-slate-100">
                    <td className="px-3 py-1.5 text-slate-900">{p.label}{!needed && <span className="block text-xs text-slate-400">no leads row — optional</span>}</td>
                    <td className="px-2 py-1.5 text-right">
                      {p.previous !== null ? (
                        <span className="tabular-nums text-slate-700" title={p.previousDate ? `From the report of ${dayLabel(p.previousDate)}` : undefined}>{rupees(p.previous)}</span>
                      ) : (
                        <input aria-label={`${p.label} opening balance`} type="number" min={0} step="0.01" inputMode="decimal" value={f.opening}
                          onChange={(e) => setFund(p.key, { opening: e.target.value })} placeholder="Opening balance"
                          className="w-32 rounded-md border border-amber-300 bg-amber-50 px-2 py-1.5 text-right" />
                      )}
                    </td>
                    <td className="px-2 py-1.5 text-right">
                      <input aria-label={`${p.label} funds added`} type="number" min={0} step="0.01" inputMode="decimal" value={f.added}
                        onChange={(e) => setFund(p.key, { added: e.target.value })} placeholder="0" className="w-28 rounded-md border border-slate-300 px-2 py-1.5 text-right" />
                    </td>
                    <td className="px-2 py-1.5 text-right">
                      <input aria-label={`${p.label} available now`} type="number" min={0} step="0.01" inputMode="decimal" value={f.available}
                        onChange={(e) => setFund(p.key, { available: e.target.value })} className="w-28 rounded-md border border-slate-300 px-2 py-1.5 text-right" />
                    </td>
                    <td className={cx("px-3 py-1.5 text-right tabular-nums", u !== null && u < 0 ? "font-semibold text-red-700" : "text-slate-900")}>
                      {u === null ? "—" : rupees(u)}
                      {u !== null && u < 0 && <span className="block text-xs font-normal">Did you forget funds added?</span>}
                      {adPairs.has(p.key) && (
                        <span className="block text-xs font-normal text-slate-500">
                          Ad sets spent {rupees(live.parsed.filter((r) => r.ad_set_id && filled(r) && pk(r.business, r.platform) === p.key).reduce((x, r) => x + r.s, 0))}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {pairs.some((p) => p.previous === null) && (
            <p className="px-3 py-2 text-xs text-amber-700">First time for this Business – Platform: enter its opening balance (the funds at the start of this report).</p>
          )}
        </Card>
      )}
      {!editable && rep.exists && (rep.funds?.length ?? 0) > 0 && (
        <Card className="mb-4 overflow-x-auto p-0">
          <h2 className="px-3 pt-3 text-sm font-semibold text-slate-900">Ad funds</h2>
          <table className="mt-2 w-full min-w-[640px] text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                {["Business – Platform", "Previous available", "Funds added", "Available now", "Funds used", "Leads", "Cost per lead"].map((h, i) => (
                  <th key={h} className={cx("px-3 py-2 font-medium", i > 0 && "text-right")}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rep.funds!.map((x) => (
                <tr key={pk(x.business, x.platform)} className="border-b border-slate-100">
                  <td className="px-3 py-2 text-slate-900">{x.business_label} – {x.platform_label}
                    {x.days > 1 && <span className="ml-1 text-xs text-amber-700">(covers {x.days} days)</span>}
                    {x.opening != null && !x.previous_date && <span className="ml-1 text-xs text-slate-500">(opening balance)</span>}
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">{rupees(x.previous)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{rupees(x.added)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{rupees(x.available)}</td>
                  <td className="px-3 py-2 text-right font-medium tabular-nums">{rupees(x.used)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{x.leads}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{cplText(x.used, x.leads, x.cpl)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {(rep.exists || editable) && (
        <Card className="mb-4 overflow-x-auto p-0">
          <table className="w-full min-w-[640px] text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                <th className="px-3 py-2 font-medium">Business</th>
                <th className="px-3 py-2 font-medium">Platform</th>
                <th className="px-3 py-2 text-right font-medium">Leads</th>
                <th className="px-3 py-2 text-right font-medium">Amount spent (₹)</th>
                <th className="px-3 py-2 text-right font-medium">Cost per lead</th>
                <th className="px-3 py-2 font-medium">Campaign / note</th>
                {editable && <th className="w-10 px-2 py-2" aria-label="Remove" />}
              </tr>
            </thead>
            <tbody>
              {editable
                ? rows.map((r, i) => {
                    const p = live.parsed[i];
                    const warn = p.l === 0 && p.s > 0;
                    if (r.ad_set_id) {
                      const over = r.budget != null && r.spend !== "" && p.s > r.budget;
                      return (
                        <tr key={`s${r.ad_set_id}`} className={cx("border-b border-slate-100", !filled(r) && "bg-slate-50/60")}>
                          <td className="px-3 py-1.5" colSpan={2}>
                            <div className="font-medium text-slate-900">{r.name}</div>
                            <div className="flex flex-wrap items-center gap-x-2 text-xs text-slate-500">
                              <span>{r.bl} · {r.pl} · budget {rupees(r.budget ?? null)}</span>
                              {(r.links ?? []).map((l, k) => (
                                <a key={l} href={l} target="_blank" rel="noreferrer" title={l} className="inline-flex items-center gap-0.5 font-medium text-navy-700 hover:underline">Reel {k + 1}<ExternalLink className="h-3 w-3" aria-hidden /></a>
                              ))}
                            </div>
                          </td>
                          <td className="px-2 py-1.5">
                            <input aria-label={`${r.name} leads`} type="number" min={0} step={1} inputMode="numeric" value={r.leads} onChange={(e) => set(i, { leads: e.target.value })} className="w-20 rounded-md border border-slate-300 px-2 py-1.5 text-right" />
                          </td>
                          <td className="px-2 py-1.5">
                            <input aria-label={`${r.name} amount spent`} type="number" min={0} step="0.01" inputMode="decimal" value={r.spend} onChange={(e) => set(i, { spend: e.target.value })}
                              className={cx("w-28 rounded-md border px-2 py-1.5 text-right", over ? "border-amber-400 bg-amber-50" : "border-slate-300")} />
                            {over && <span className="block text-xs text-amber-700">⚠ above budget</span>}
                          </td>
                          <td className={cx("px-3 py-1.5 text-right tabular-nums", warn ? "font-semibold text-red-700" : "text-slate-700")}>{filled(r) ? cplText(p.s, p.l) : <span className="text-xs text-slate-400">not run</span>}</td>
                          <td className="px-2 py-1.5">
                            <input aria-label={`${r.name} note`} value={r.note} maxLength={200} onChange={(e) => set(i, { note: e.target.value })} placeholder="optional" className="w-full rounded-md border border-slate-300 px-2 py-1.5" />
                          </td>
                          <td className="px-2 py-1.5">
                            {(r.leads !== "" || r.spend !== "") && (
                              <button type="button" aria-label={`Clear ${r.name}`} title="Clear (didn't run)" onClick={() => set(i, { leads: "", spend: "" })} className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700">✕</button>
                            )}
                          </td>
                        </tr>
                      );
                    }
                    return (
                      <tr key={i} className="border-b border-slate-100">
                        <td className="px-2 py-1.5">
                          <select aria-label={`Row ${i + 1} business`} value={r.business} onChange={(e) => set(i, { business: e.target.value })} className="w-full rounded-md border border-slate-300 px-2 py-1.5">
                            {cfg.businesses.map((b) => <option key={b.key} value={b.key}>{b.label}</option>)}
                          </select>
                        </td>
                        <td className="px-2 py-1.5">
                          <select aria-label={`Row ${i + 1} platform`} value={r.platform} onChange={(e) => set(i, { platform: e.target.value })} className="w-full rounded-md border border-slate-300 px-2 py-1.5">
                            {cfg.platforms.map((pl) => <option key={pl.key} value={pl.key}>{pl.label}</option>)}
                          </select>
                        </td>
                        <td className="px-2 py-1.5">
                          <input aria-label={`Row ${i + 1} leads`} type="number" min={0} step={1} inputMode="numeric" value={r.leads} onChange={(e) => set(i, { leads: e.target.value })} className="w-20 rounded-md border border-slate-300 px-2 py-1.5 text-right" />
                        </td>
                        <td className="px-2 py-1.5">
                          {isFunded(r) ? (
                            <span className="block w-28 px-2 py-1.5 text-right tabular-nums text-slate-700" title="From the ad funds above">{rupees(p.s)}</span>
                          ) : (
                            <input aria-label={`Row ${i + 1} amount spent`} type="number" min={0} step="0.01" inputMode="decimal" value={r.spend} onChange={(e) => set(i, { spend: e.target.value })} className="w-28 rounded-md border border-slate-300 px-2 py-1.5 text-right" />
                          )}
                        </td>
                        <td className={cx("px-3 py-1.5 text-right tabular-nums", warn ? "font-semibold text-red-700" : "text-slate-700")}>{cplText(p.s, p.l)}</td>
                        <td className="px-2 py-1.5">
                          <input aria-label={`Row ${i + 1} note`} value={r.note} maxLength={200} onChange={(e) => set(i, { note: e.target.value })} placeholder="optional" className="w-full rounded-md border border-slate-300 px-2 py-1.5" />
                        </td>
                        <td className="px-2 py-1.5">
                          <button type="button" aria-label={`Remove row ${i + 1}`} disabled={rows.filter((x) => !x.ad_set_id).length === 1 && !rows.some((x) => x.ad_set_id)} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))} className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-30">
                            <Trash2 className="h-4 w-4" aria-hidden />
                          </button>
                        </td>
                      </tr>
                    );
                  })
                : rep.rows.map((r) => (
                    <tr key={r.id} className="border-b border-slate-100">
                      {r.ad_set_id ? (
                        <td className="px-3 py-2" colSpan={2}>
                          <div className="font-medium text-slate-900">{r.ad_set_name}</div>
                          <div className="flex flex-wrap items-center gap-x-2 text-xs text-slate-500">
                            <span>{r.business_label} · {r.platform_label}{r.budget != null && ` · budget ${rupees(r.budget)}`}</span>
                            {r.budget != null && (n(r.spend) ?? 0) > (n(r.budget) ?? 0) && <span className="text-amber-700">⚠ above budget</span>}
                            {(r.reel_links ?? []).map((l, k) => (
                              <a key={l} href={l} target="_blank" rel="noreferrer" title={l} className="inline-flex items-center gap-0.5 font-medium text-navy-700 hover:underline">Reel {k + 1}<ExternalLink className="h-3 w-3" aria-hidden /></a>
                            ))}
                          </div>
                        </td>
                      ) : (
                        <>
                          <td className="px-3 py-2 text-slate-900">{r.business_label}</td>
                          <td className="px-3 py-2">{r.platform_label}</td>
                        </>
                      )}
                      <td className="px-3 py-2 text-right tabular-nums">{r.leads}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{rupees(r.spend)}</td>
                      <td className={cx("px-3 py-2 text-right tabular-nums", !r.leads && (n(r.spend) ?? 0) > 0 && "font-semibold text-red-700")}>{cplText(r.spend, r.leads, r.cpl)}</td>
                      <td className="px-3 py-2 text-slate-600">{r.note ?? ""}</td>
                    </tr>
                  ))}
            </tbody>
            <tfoot>
              <tr className="bg-slate-50 font-semibold text-slate-900">
                <td className="px-3 py-2" colSpan={2}>Total</td>
                <td className="px-3 py-2 text-right tabular-nums">{editable ? live.leads : rep.totals.leads}</td>
                <td className="px-3 py-2 text-right tabular-nums">{rupees(editable ? live.spend : rep.totals.spend)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{editable ? cplText(live.spend, live.leads) : cplText(rep.totals.spend, rep.totals.leads, rep.totals.cpl)}</td>
                <td colSpan={editable ? 2 : 1} />
              </tr>
            </tfoot>
          </table>
          {editable && (
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
              <Button variant="secondary" onClick={() => setRows((rs) => [...rs, blank(rs[rs.length - 1]?.business, rs[rs.length - 1]?.platform === "meta" ? "google" : "meta")])} disabled={rows.length >= 50}>
                <Plus className="h-4 w-4" aria-hidden /> Add row
              </Button>
              <span className="text-xs text-slate-500">
                {rows.some((x) => x.ad_set_id)
                  ? "Ad sets left blank didn't run that day and are skipped. Use “Add row” for Website leads or anything without an ad set."
                  : "The same platform can be added more than once (one row per campaign)."}
                {cfg.is_ad_manager && <> <Link href={`${base}/ad-sets`} className="inline-flex items-center gap-0.5 font-medium text-navy-700 hover:underline"><Settings2 className="h-3 w-3" aria-hidden />Ad sets</Link></>}
              </span>
            </div>
          )}
        </Card>
      )}

      {(rep.exists || editable) && (
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          {(editable ? live.byPlatform.map((p) => ({ key: p.key, label: p.label, leads: p.leads, spend: p.spend, cpl: null })) : rep.by_platform).map((p) => (
            <Card key={p.key} className="p-3">
              <div className="text-xs text-slate-500">{p.label}</div>
              <div className="text-lg font-semibold text-slate-900">{p.leads} leads</div>
              <div className="text-xs text-slate-600">{rupees(p.spend)} · CPL {cplText(p.spend, p.leads, p.cpl)}</div>
            </Card>
          ))}
        </div>
      )}

      {editable ? (
        <Card className="space-y-3 p-4">
          <TextAreaField label="Remarks (optional)" name="lead-remarks" value={remarks} rows={2} maxLength={2000} onChange={(e) => setRemarks(e.target.value)} hint="For example: Pharma campaign paused at 2 pm, budget increased on Google." />
          <div className="flex flex-wrap justify-end gap-2">
            {rep.exists && <Button variant="secondary" onClick={() => fill(rep)}>Cancel</Button>}
            <Button loading={busy === "save"} disabled={!!busy || incomplete} onClick={() => void save()}>
              {rep.exists ? "Save correction" : "Submit report"}
            </Button>
          </div>
          {incomplete && (
            <p className="text-right text-xs text-slate-500">
              {negative ? "Funds used can't be negative — check the available funds and funds added."
                : fundsMissing ? "Enter the available funds (and the opening balance the first time) for every Meta / Google row."
                : "Enter leads in every row, and the amount spent for Website rows (0 is fine)."}
            </p>
          )}
        </Card>
      ) : (
        rep.exists && (
          <Card className="space-y-3 p-4">
            {rep.remarks && <p className="whitespace-pre-wrap text-sm text-slate-700"><b>Remarks:</b> {rep.remarks}</p>}
            <div className="flex flex-wrap items-center gap-2">
              {rep.screenshot && (
                <a href={leadReportsService.screenshotUrl(day)} target="_blank" rel="noreferrer" className="text-sm font-medium text-navy-700 hover:underline">
                  View screenshot ({rep.screenshot.name})
                </a>
              )}
              {rep.can_edit && (
                <>
                  <Button variant="secondary" onClick={() => setEditing(true)}>Correct report</Button>
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                    <ImagePlus className="h-4 w-4" aria-hidden /> {busy === "shot" ? "Uploading…" : rep.screenshot ? "Replace screenshot" : "Add Ads Manager screenshot"}
                    <input type="file" accept="image/*,.pdf" className="sr-only" onChange={(e) => e.target.files?.[0] && void upload(e.target.files[0])} />
                  </label>
                </>
              )}
              {cfg.is_boss && !rep.reporter_can_correct && (
                <Button variant="secondary" loading={busy === "unlock"} onClick={() => void unlock()} title="Let the reporter correct this day until midnight">
                  <LockOpen className="h-4 w-4" aria-hidden /> Let {cfg.reporters[0] ?? "the reporter"} correct it
                </Button>
              )}
              {cfg.is_boss && (
                <Button variant="ghost" onClick={() => { setMoveTo(""); setMoveWhy(""); setMoveErr(null); setMoveOpen(true); }} title="This report was saved under the wrong day">
                  <CalendarCog className="h-4 w-4" aria-hidden /> Change date
                </Button>
              )}
              {cfg.is_boss && rep.reporter_can_correct && (
                <span className="text-xs text-slate-500">{cfg.reporters[0] ?? "The reporter"} can still correct this report{rep.unlocked_until ? ` until ${formatDateTime(rep.unlocked_until)}` : ""}.</span>
              )}
            </div>
          </Card>
        )
      )}
      <Modal open={moveOpen} onClose={() => setMoveOpen(false)} title="Change this report's date"
        footer={<>
          <Button variant="ghost" onClick={() => setMoveOpen(false)}>Cancel</Button>
          <Button onClick={() => void moveDate()} loading={busy === "move"} disabled={!moveTo || moveWhy.trim().length < 3}>Move report</Button>
        </>}>
        <p className="mb-3 text-sm text-slate-600">
          The whole report (all rows, remarks and screenshot) moves to the new day. The numbers don&apos;t change.
          The new day must not already have a report.
        </p>
        <div className="space-y-3">
          <Field label="Correct date (the 10 am start day) *" name="move-to" type="date" value={moveTo} max={cfg?.latest_complete ?? undefined}
            onChange={(e) => setMoveTo(e.target.value)} />
          <TextAreaField label="Reason *" name="move-why" value={moveWhy} onChange={(e) => setMoveWhy(e.target.value)} rows={2} maxLength={500}
            placeholder="e.g. Entered under 3 Nov by mistake, it is 4 Nov" />
        </div>
        {moveErr && <div className="mt-3"><Alert>{moveErr}</Alert></div>}
      </Modal>
    </>
  );
}
