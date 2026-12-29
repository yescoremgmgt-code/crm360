"use client";

import { ArrowLeft, ChevronLeft, ChevronRight, Download, ExternalLink, FileText, Megaphone, Pencil, Plus, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Alert, Button, Card, Field, Modal, PageHeader, SelectField, Spinner, TextAreaField, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { AllClientsReport } from "@/components/marketing/AllClientsReport";
import { CreativePanel } from "@/components/marketing/CreativePanel";
import { FundsPanel } from "@/components/marketing/FundsPanel";
import {
  inr, marketingService, monthLabel, num, shiftMonth, thisMonth,
  KIND_AREA, handlersText, type Area, type ItemKind, type MkCampaign, type MkClient, type MkClientMonth, type MkDashboard, type MkItem, type MkProgress,
} from "@/services/marketing";

type Role = "admin" | "employee";

function MonthPicker({ month, onChange }: { month: string; onChange: (m: string) => void }) {
  return (
    <div className="inline-flex items-center rounded-lg border border-slate-200 bg-white">
      <button onClick={() => onChange(shiftMonth(month, -1))} className="p-2 text-slate-500 hover:bg-slate-50" aria-label="Previous month"><ChevronLeft className="h-4 w-4" /></button>
      <span className="min-w-[130px] px-2 text-center text-sm font-medium">{monthLabel(month)}</span>
      <button onClick={() => onChange(shiftMonth(month, 1))} className="p-2 text-slate-500 hover:bg-slate-50" aria-label="Next month"><ChevronRight className="h-4 w-4" /></button>
    </div>
  );
}

function Bar({ p }: { p: MkProgress }) {
  const pct = p.planned ? Math.min(100, Math.round((p.done / p.planned) * 100)) : 100;
  const full = p.planned ? p.done >= p.planned : true;
  return (
    <div className="min-w-[90px]">
      <div className="flex justify-between text-[11px] text-slate-600"><span>{p.label}</span><span className="tabular-nums">{p.done}{p.planned != null ? `/${p.planned}` : ""}</span></div>
      {p.planned != null && (
        <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-slate-100">
          <div className={cx("h-full", full ? "bg-emerald-500" : "bg-sky-500")} style={{ width: `${pct}%` }} />
        </div>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- dashboard

export function MarketingDashboard({ role }: { role: Role }) {
  const base = role === "admin" ? "/admin/marketing" : "/employee/marketing";
  const [month, setMonth] = useState(thisMonth());
  const [who, setWho] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const [lowOnly, setLowOnly] = useState(false);
  const [data, setData] = useState<MkDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [allReport, setAllReport] = useState(false); // v2.66

  const load = useCallback(() => {
    marketingService.dashboard({ month, person: who, q, low_funds: lowOnly }).then(setData).catch((e) => setError(errorMessage(e)));
  }, [month, who, q, lowOnly]);
  useEffect(() => { const t = setTimeout(load, q ? 300 : 0); return () => clearTimeout(t); }, [load, q]);

  const behind = data?.clients.filter((c) => c.behind).length ?? 0;
  return (
    <>
      <PageHeader title="Marketing" subtitle="YCE Network — what each client gets every month, and what has been delivered"
        actions={data ? (
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setAllReport(true)}><FileText className="mr-1 h-4 w-4" />All clients report</Button>
            <Button onClick={() => setAdding(true)}><Plus className="mr-1 h-4 w-4" />Add client</Button>
          </div>
        ) : undefined} />
      <AllClientsReport open={allReport} onClose={() => setAllReport(false)} />
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <MonthPicker month={month} onChange={setMonth} />
        {data?.is_boss && (
          <select value={who ?? ""} onChange={(e) => setWho(e.target.value ? Number(e.target.value) : null)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Everyone</option>{data.team.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        )}
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search client" className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        {behind > 0 && <span className="rounded-full bg-red-100 px-2.5 py-1 text-xs font-semibold text-red-700">{behind} behind</span>}
        {(lowOnly || (data?.low_funds ?? 0) > 0) && (
          <button onClick={() => setLowOnly(!lowOnly)}
            className={cx("rounded-full px-2.5 py-1 text-xs font-semibold", lowOnly ? "bg-amber-600 text-white" : "bg-amber-100 text-amber-800")}>
            {lowOnly ? "Showing funds low · show all" : `${data?.low_funds} funds low`}
          </button>
        )}
      </div>
      {!data ? <Spinner /> : data.clients.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
          {data.is_boss ? "No marketing clients yet. Add one and choose who handles each area." : "No clients yet. Add one with “Add client”, or ask the Boss to assign you."}
        </div>
      ) : (
        <Card className="divide-y divide-slate-100 p-0">
          {data.clients.map((c) => (
            <Link key={c.id} href={`${base}/${c.id}?month=${month}`} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 hover:bg-slate-50">
              <div className="min-w-[180px] flex-1">
                <div className="flex items-center gap-2 font-medium text-slate-900">
                  {c.name}
                  {c.behind && <span className="rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">Behind</span>}
                  {!c.has_plan && <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">No plan</span>}
                </div>
                <div className="text-xs text-slate-500">{[c.business, c.city].filter(Boolean).join(" · ")}{` · ${handlersText(c.handlers)}`}</div>
              </div>
              <div className="flex flex-wrap gap-3">{c.progress.map((p) => <Bar key={p.kind} p={p} />)}</div>
              {c.campaigns > 0 && (
                <div className="text-right text-xs text-slate-600">
                  <div className="font-medium">{c.campaigns} campaign{c.campaigns > 1 ? "s" : ""}</div>
                  <div>{inr(c.ad_spent)} of {inr(c.ad_budget)}</div>
                  {(() => { const l = Number(c.ad_budget) - Number(c.ad_spent); return <div className={l < 0 ? "text-red-600" : "text-slate-500"}>{l < 0 ? `Over by ${inr(-l)}` : `Left ${inr(l)}`}</div>; })()}
                </div>
              )}
              {c.funds && (
                <div className="min-w-[90px] text-right text-xs"><Owe v={c.funds.to_collect ?? -Number(c.funds.balance)} /></div>
              )}
            </Link>
          ))}
        </Card>
      )}
      {adding && data && <ClientModal team={data.team} isBoss={data.is_boss} me={data.me} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load(); }} />}
    </>
  );
}

function ClientModal({ client, team, isBoss, me, onClose, onSaved }: {
  client?: MkClient; team: { id: number; name: string }[]; isBoss: boolean; me: number; onClose: () => void; onSaved: () => void;
}) {
  // v2.41: the Marketing team adds clients and sets handlers when adding; after that only the Boss changes handlers.
  const lockHandlers = !!client && !isBoss;
  const [name, setName] = useState(client?.name ?? "");
  const [phone, setPhone] = useState(client?.phone ?? "");
  const [business, setBusiness] = useState(client?.business ?? "");
  const [city, setCity] = useState(client?.city ?? "");
  const [note, setNote] = useState(client?.note ?? "");
  const AREA_LIST: [Area, string][] = [["social", "Posts & Reels"], ["ads", "Ads (Meta / Google)"], ["seo", "SEO"], ["blogs", "Blogs"], ["shoots", "Shoots"]];
  const [who, setWho] = useState<Record<Area, string>>(() => {
    const o = { social: "", ads: "", seo: "", blogs: "", shoots: "" } as Record<Area, string>;
    for (const h of client?.handlers ?? []) if (h.user) o[h.area] = String(h.user.id);
    if (!client && !isBoss) for (const a of Object.keys(o) as Area[]) o[a] = String(me);
    return o;
  });
  const setAll = (v: string) => setWho({ social: v, ads: v, seo: v, blogs: v, shoots: v });
  const [active, setActive] = useState(client?.is_active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [adList, setAdList] = useState<Awaited<ReturnType<typeof marketingService.adClients>>>([]);
  useEffect(() => { if (!client) marketingService.adClients().then(setAdList).catch(() => undefined); }, [client]);
  const pickAd = (id: string) => {
    const a = adList.find((x) => String(x.id) === id);
    if (!a) return;
    setName(a.name); setPhone(a.phone ?? ""); setBusiness(a.business ?? ""); setCity(a.city ?? "");
    if (a.handled_by_id && team.some((t) => t.id === a.handled_by_id)) setWho((w) => ({ ...w, ads: String(a.handled_by_id) }));
  };
  const save = async () => {
    setBusy(true); setError(null);
    const body = { name, phone: phone || null, business: business || null, city: city || null, note: note || null,
      handlers: Object.fromEntries(Object.entries(who).map(([a, v]) => [a, v ? Number(v) : null])), is_active: active };
    try {
      if (client) await marketingService.editClient(client.id, body); else await marketingService.addClient(body);
      onSaved();
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open title={client ? "Edit client" : "New marketing client"} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={name.trim().length < 2} onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        {!client && adList.length > 0 && (
          <SelectField label="Already an Ad Accounts client? Pick to fill in (optional)" name="mc-ad" value="" onChange={pickAd}
            options={[{ value: "", label: "— Type a new client below —" }, ...adList.map((a) => ({ value: String(a.id), label: a.name + (a.city ? ` (${a.city})` : "") }))]} />
        )}
        <Field label="Client name" name="mc-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} placeholder="e.g. Dr. Mehta Dental Care" />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Business / speciality" name="mc-biz" value={business} onChange={(e) => setBusiness(e.target.value)} maxLength={160} placeholder="e.g. Dental clinic" />
          <Field label="City" name="mc-city" value={city} onChange={(e) => setCity(e.target.value)} maxLength={80} />
          <Field label="Phone" name="mc-phone" value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={20} />
        </div>
        <div className="rounded-lg border border-slate-200 p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm font-medium text-slate-700">Who handles what</span>
            <select value="" disabled={lockHandlers} onChange={(e) => e.target.value && setAll(e.target.value === "none" ? "" : e.target.value)} className="rounded-md border border-slate-300 px-2 py-1 text-xs">
              <option value="">Same person for all…</option><option value="none">— Clear all —</option>
              {team.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {AREA_LIST.map(([a, label]) => (
              <SelectField key={a} label={label} name={`mc-${a}`} value={who[a]} disabled={lockHandlers} onChange={(v) => setWho((w) => ({ ...w, [a]: v }))}
                options={[{ value: "", label: "— Nobody —" }, ...team.map((t) => ({ value: String(t.id), label: t.name }))]} />
            ))}
          </div>
        </div>
        <TextAreaField label="Note (optional)" name="mc-note" value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={500} />
        <p className="text-xs text-slate-500">Only people ticked for <b>Marketing</b> on the Feature access page can be chosen. Everyone handling an area sees the whole client, but can add or change only their own area.</p>
        {lockHandlers && <p className="text-xs text-slate-500">Only the Boss changes who handles a client.</p>}
        {client && isBoss && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!active} onChange={(e) => setActive(!e.target.checked)} />Stopped (hide from the list)</label>}
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- one client

export function MarketingClient({ id, role }: { id: number; role: Role }) {
  const base = role === "admin" ? "/admin/marketing" : "/employee/marketing";
  const [month, setMonth] = useState(() => {
    const m = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("month") : null;
    return m && /^\d{4}-\d{2}$/.test(m) ? m : thisMonth();
  });
  const [data, setData] = useState<MkClientMonth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [planOpen, setPlanOpen] = useState(false);
  const [item, setItem] = useState<MkItem | { kind: ItemKind } | null>(null);
  const [camp, setCamp] = useState<MkCampaign | "new" | null>(null);
  const [tab, setTab] = useState<"work" | "creative" | "funds">(() => {
    const t = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("tab") : null;
    return t === "funds" ? "funds" : t === "creative" ? "creative" : "work";
  });
  const [editClient, setEditClient] = useState(false);
  const [team, setTeam] = useState<{ id: number; name: string }[]>([]);

  const load = useCallback(() => {
    marketingService.client(id, month).then((d) => { setData(d); setError(null); }).catch((e) => setError(errorMessage(e)));
  }, [id, month]);
  useEffect(load, [load]);
  useEffect(() => { if (data?.can_edit_client) marketingService.team().then(setTeam).catch(() => undefined); }, [data?.can_edit_client]);

  if (error && !data) return <Alert>{error}</Alert>;
  if (!data) return <Spinner />;
  const c = data.client, plan = data.plan;
  const del = async (i: MkItem) => {
    if (!window.confirm(`Delete this ${i.kind_label.toLowerCase()} entry?`)) return;
    try { await marketingService.deleteItem(id, i.id); load(); } catch (e) { setError(errorMessage(e)); }
  };
  const delCamp = async (k: MkCampaign) => {
    if (!window.confirm(`Delete the campaign "${k.name}"?`)) return;
    try { await marketingService.deleteCampaign(id, k.id); load(); } catch (e) { setError(errorMessage(e)); }
  };
  const spent = data.campaigns.reduce((a, k) => a + Number(k.spent), 0);
  const can = (a: Area) => data.my_areas.includes(a);
  const canItem = (k: ItemKind) => can(KIND_AREA[k]);

  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-4 flex flex-wrap items-start gap-3">
        <Link href={base} className="mt-1 rounded-lg p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Back"><ArrowLeft className="h-5 w-5" /></Link>
        <div className="min-w-0 flex-1">
          <h1 className="text-xl font-semibold text-slate-900">{c.name}</h1>
          <div className="text-sm text-slate-500">{[c.business, c.city, c.phone].filter(Boolean).join(" · ")}{` · ${handlersText(c.handlers)}`}</div>
        </div>
        <MonthPicker month={month} onChange={setMonth} />
        <ClientReportButton id={id} />
        {data.can_edit_client && <Button variant="secondary" onClick={() => setEditClient(true)}><Pencil className="mr-1 h-4 w-4" />Client</Button>}
      </div>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}

      {/* v2.44: Work | Funds (merged Ad Accounts) */}
      <div className="mb-4 flex gap-1 rounded-lg bg-slate-100 p-1 sm:w-fit">
        {(["work", "creative", "funds"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)}
            className={cx("flex-1 rounded-md px-4 py-1.5 text-sm sm:flex-none", tab === t ? "bg-white font-medium text-slate-900 shadow-xs" : "text-slate-600")}>
            {t === "work" ? "Work" : t === "creative" ? "Designs & videos" : <>Funds{data.funds && (() => { const o = Number(data.funds.to_collect ?? -Number(data.funds.balance)); return (
              <span className={cx("ml-1.5 tabular-nums", o > 0 ? "text-red-600" : "text-emerald-700")}>{o > 0 ? `to collect ${inr(o)}` : o < 0 ? `advance ${inr(-o)}` : ""}</span>); })()}</>}
          </button>
        ))}
      </div>
      {tab === "funds" ? <FundsPanel clientId={id} onChanged={load} /> : tab === "creative" ? <CreativePanel clientId={id} onChanged={load} /> : (
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {/* plan + progress */}
          <Card className="p-4">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Plan for {monthLabel(month)}</h2>
              {data.my_areas.length > 0 && <Button variant="secondary" onClick={() => setPlanOpen(true)}><Pencil className="mr-1 h-4 w-4" />{plan ? "Change plan" : "Set plan"}</Button>}
            </div>
            {!plan ? <p className="text-sm text-slate-500">No plan yet. Set what this client gets every month.</p> : (
              <>
                <div className="flex flex-wrap gap-4">{data.progress.map((p) => <Bar key={p.kind} p={p} />)}</div>
                <div className="mt-3 space-y-1 text-xs text-slate-600">
                  {plan.platforms.length > 0 && <div><b>Platforms:</b> {plan.platforms.join(", ")}</div>}
                  {plan.ads_platforms.length > 0 && <div><b>Ads:</b> {plan.ads_platforms.map((x) => data.options.ad_platforms[x] ?? x).join(" + ")}</div>}
                  {plan.note && <div><b>Note:</b> {plan.note}</div>}
                  <div className="text-slate-400">Plan from {monthLabel(plan.effective_from)}</div>
                </div>
              </>
            )}
          </Card>

          {/* deliverables log */}
          <Card className="p-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-900">Work done in {monthLabel(month)} ({data.items.length})</h2>
              <div className="flex flex-wrap gap-1.5">
                {(Object.keys(data.options.kinds) as ItemKind[]).filter(canItem).map((k) => (
                  <Button key={k} variant="secondary" onClick={() => setItem({ kind: k })}><Plus className="mr-1 h-3.5 w-3.5" />{data.options.kinds[k]}</Button>
                ))}
              </div>
            </div>
            {data.items.length === 0 ? <p className="py-4 text-center text-sm text-slate-500">Nothing recorded this month yet.</p> : (
              <ul className="divide-y divide-slate-100">
                {data.items.map((i) => (
                  <li key={i.id} className="flex flex-wrap items-start gap-2 py-2 text-sm">
                    <span className="w-16 shrink-0 text-xs text-slate-500">{formatDate(i.done_on)}</span>
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-700">{i.kind_label}</span>
                    {i.platform && <span className="text-xs text-slate-500">{i.platform}</span>}
                    <div className="min-w-0 flex-1">
                      {i.title && <span className="text-slate-800">{i.title} </span>}
                      {i.link && <a href={i.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-xs text-navy-700 hover:underline">open <ExternalLink className="h-3 w-3" /></a>}
                      {i.note && <div className="text-xs text-slate-500">{i.note}</div>}
                    </div>
                    <span className="text-[11px] text-slate-400">{i.done_by?.name}</span>
                    {canItem(i.kind) && <>
                      <button onClick={() => setItem(i)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-3.5 w-3.5" /></button>
                      <button onClick={() => del(i)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-red-600" aria-label="Delete"><Trash2 className="h-3.5 w-3.5" /></button>
                    </>}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {/* ads */}
          <Card className="p-4">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Ads in {monthLabel(month)}{data.campaigns.length > 0 && <span className="font-normal text-slate-500"> · spent {inr(spent)}</span>}</h2>
              {can("ads") && <Button variant="secondary" onClick={() => setCamp("new")}><Megaphone className="mr-1 h-4 w-4" />Add campaign</Button>}
            </div>
            {data.campaigns.length === 0 ? <p className="py-4 text-center text-sm text-slate-500">No campaigns this month.</p> : (
              <div className="space-y-3">
                {data.campaigns.map((k) => (
                  <div key={k.id} className="rounded-lg border border-slate-200 p-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="font-medium text-slate-900">
                          <span className={cx("mr-1.5 rounded px-1.5 py-0.5 text-[11px] font-semibold", k.platform === "meta" ? "bg-blue-100 text-blue-700" : "bg-amber-100 text-amber-800")}>{k.platform_label}</span>
                          {k.name}
                        </div>
                        <div className="text-xs text-slate-500">
                          {k.objective && <>Objective: {k.objective} · </>}Budget {inr(k.budget)} · Spent <b>{inr(k.spent)}</b> · {(() => { const l = Number(k.budget) - Number(k.spent); return l < 0
                            ? <b className="text-red-600">Over budget by {inr(-l)}</b> : <>Left to spend <b className="text-emerald-700">{inr(l)}</b></>; })()}
                          {(k.start_date || k.end_date) && <> · {k.start_date ? formatDate(k.start_date) : "…"} – {k.end_date ? formatDate(k.end_date) : "…"}</>}
                        </div>
                      </div>
                      {can("ads") && <div className="flex gap-1">
                        <button onClick={() => setCamp(k)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-4 w-4" /></button>
                        <button onClick={() => delCamp(k)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-red-600" aria-label="Delete"><Trash2 className="h-4 w-4" /></button>
                      </div>}
                    </div>
                    {k.metrics.length > 0 && (
                      <table className="mt-2 w-full text-sm">
                        <thead className="text-left text-xs text-slate-500"><tr><th className="py-1">Result</th><th className="text-right">Target</th><th className="text-right">Achieved</th><th className="text-right">Cost per result</th></tr></thead>
                        <tbody className="divide-y divide-slate-100">
                          {k.metrics.map((m) => {
                            const ok = m.target == null || Number(m.achieved) >= Number(m.target);
                            return (
                              <tr key={m.id ?? m.metric}>
                                <td className="py-1">{m.metric}</td>
                                <td className="text-right tabular-nums">{m.target != null ? num(m.target) : "—"}</td>
                                <td className={cx("text-right font-semibold tabular-nums", ok ? "text-emerald-700" : "text-red-600")}>{num(m.achieved)}{m.percent != null && <span className="ml-1 text-[11px] font-normal text-slate-500">({m.percent}%)</span>}</td>
                                <td className="text-right tabular-nums text-slate-600">{m.cost_per != null ? inr(m.cost_per) : "—"}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    )}
                    {k.note && <p className="mt-1 text-xs text-slate-500">{k.note}</p>}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        {/* SEO + plan history */}
        <div className="space-y-4">
          <Card className="p-4">
            <h2 className="mb-2 text-sm font-semibold text-slate-900">SEO {plan && plan.seo_scope !== "none" ? `— ${plan.seo_label}` : ""}</h2>
            {!plan || plan.seo_scope === "none" ? <p className="text-sm text-slate-500">No SEO in the plan.</p> : (
              plan.keywords.length === 0 ? <p className="text-sm text-slate-500">No keywords yet — add them in the plan.</p> : (
                <div className="flex flex-wrap gap-1.5">
                  {plan.keywords.map((k) => <span key={k} className="rounded-full bg-slate-100 px-2.5 py-1 text-xs text-slate-700">{k}</span>)}
                </div>
              )
            )}
            <p className="mt-2 text-xs text-slate-500">Record SEO work done with the “SEO work” button. Google ranking checks will come later.</p>
          </Card>
          {data.plan_history.length > 0 && (
            <Card className="p-4">
              <h2 className="mb-2 text-sm font-semibold text-slate-900">Plan history</h2>
              <ul className="space-y-1.5 text-xs text-slate-600">
                {data.plan_history.map((h) => <li key={h.effective_from}><b>From {monthLabel(h.effective_from)}:</b> {h.summary}</li>)}
              </ul>
            </Card>
          )}
        </div>
      </div>
      )}

      {planOpen && <PlanModal data={data} month={month} onClose={() => setPlanOpen(false)} onSaved={() => { setPlanOpen(false); load(); }} />}
      {item && <ItemModal clientId={id} data={data} item={item} onClose={() => setItem(null)} onSaved={() => { setItem(null); load(); }} />}
      {camp && <CampaignModal clientId={id} month={month} data={data} campaign={camp === "new" ? null : camp} onClose={() => setCamp(null)} onSaved={() => { setCamp(null); load(); }} />}
      {editClient && <ClientModal client={c} team={team} isBoss={data.can_manage} me={0} onClose={() => setEditClient(false)} onSaved={() => { setEditClient(false); load(); }} />}
    </div>
  );
}

// ----------------------------------------------------------------------------- plan

function PlanModal({ data, month, onClose, onSaved }: { data: MkClientMonth; month: string; onClose: () => void; onSaved: () => void }) {
  const p = data.plan;
  const [from, setFrom] = useState(month);
  const [posts, setPosts] = useState(String(p?.posts ?? 0));
  const [reels, setReels] = useState(String(p?.reels ?? 0));
  const [blogs, setBlogs] = useState(String(p?.blogs ?? 0));
  const [shoots, setShoots] = useState(String(p?.shoots ?? 0));
  const [platforms, setPlatforms] = useState<string[]>(p?.platforms ?? []);
  const [seo, setSeo] = useState<string>(p?.seo_scope ?? "none");
  const [keywords, setKeywords] = useState((p?.keywords ?? []).join("\n"));
  const [ads, setAds] = useState<string[]>(p?.ads_platforms ?? []);
  const [note, setNote] = useState(p?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toggle = (list: string[], set: (v: string[]) => void, v: string) => set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const can = (a: Area) => data.my_areas.includes(a);
  const locked = (Object.keys(data.areas) as Area[]).filter((a) => !can(a));

  const save = async () => {
    setBusy(true); setError(null);
    try {
      await marketingService.savePlan(data.client.id, {
        effective_from: from, posts: Number(posts) || 0, reels: Number(reels) || 0, blogs: Number(blogs) || 0, shoots: Number(shoots) || 0,
        platforms, seo_scope: seo, keywords: keywords.split(/[\n,]/).map((k) => k.trim()).filter(Boolean), ads_platforms: ads, note: note || null,
      });
      onSaved();
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open size="lg" title={`Monthly plan — ${data.client.name}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={save}>Save plan</Button></>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        {locked.length > 0 && (
          <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
            You can change only your own area. Greyed out (handled by others): {locked.map((a) => data.areas[a]).join(", ")}.
          </p>
        )}
        <label className="block text-sm">
          <span className="mb-1 block font-medium text-slate-700">Applies from</span>
          <input type="month" value={from} onChange={(e) => setFrom(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <span className="mt-1 block text-xs text-slate-500">Months before this keep their old plan.</span>
        </label>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Field label="Posts / month" name="pl-posts" type="number" min={0} value={posts} disabled={!can("social")} onChange={(e) => setPosts(e.target.value)} />
          <Field label="Reels / month" name="pl-reels" type="number" min={0} value={reels} disabled={!can("social")} onChange={(e) => setReels(e.target.value)} />
          <Field label="Blogs / month" name="pl-blogs" type="number" min={0} value={blogs} disabled={!can("blogs")} onChange={(e) => setBlogs(e.target.value)} />
          <Field label="Shoots / month" name="pl-shoots" type="number" min={0} value={shoots} disabled={!can("shoots")} onChange={(e) => setShoots(e.target.value)} />
        </div>
        <div>
          <div className="mb-1.5 text-sm font-medium text-slate-700">Platforms</div>
          <div className="flex flex-wrap gap-2">
            {data.options.platforms.map((x) => (
              <button key={x} type="button" disabled={!can("social")} onClick={() => toggle(platforms, setPlatforms, x)}
                className={cx("rounded-full border px-3 py-1 text-xs disabled:opacity-50", platforms.includes(x) ? "border-navy-900 bg-navy-900 text-white" : "border-slate-300 text-slate-700")}>{x}</button>
            ))}
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField label="SEO" name="pl-seo" value={seo} disabled={!can("seo")} onChange={setSeo} options={Object.entries(data.options.seo_scopes).map(([v, l]) => ({ value: v, label: l }))} />
          <div>
            <div className="mb-1.5 text-sm font-medium text-slate-700">Ads</div>
            <div className="flex gap-2">
              {Object.entries(data.options.ad_platforms).map(([k, l]) => (
                <button key={k} type="button" disabled={!can("ads")} onClick={() => toggle(ads, setAds, k)}
                  className={cx("rounded-full border px-3 py-1 text-xs disabled:opacity-50", ads.includes(k) ? "border-navy-900 bg-navy-900 text-white" : "border-slate-300 text-slate-700")}>{l}</button>
              ))}
            </div>
          </div>
        </div>
        {seo !== "none" && (
          <TextAreaField label="SEO keywords (one per line)" name="pl-kw" value={keywords} disabled={!can("seo")} onChange={(e) => setKeywords(e.target.value)} rows={5}
            placeholder={"dentist in zirakpur\nroot canal treatment zirakpur"} />
        )}
        {data.can_manage && <TextAreaField label="Note (optional)" name="pl-note" value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000} />}
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- deliverable

function ItemModal({ clientId, data, item, onClose, onSaved }: {
  clientId: number; data: MkClientMonth; item: MkItem | { kind: ItemKind }; onClose: () => void; onSaved: () => void;
}) {
  const existing = "id" in item ? item : null;
  const [kind, setKind] = useState<ItemKind>(item.kind);
  const [date, setDate] = useState(existing?.done_on ?? new Date().toLocaleDateString("en-CA"));
  const [platform, setPlatform] = useState(existing?.platform ?? (data.plan?.platforms[0] ?? ""));
  const [title, setTitle] = useState(existing?.title ?? "");
  const [link, setLink] = useState(existing?.link ?? "");
  const [note, setNote] = useState(existing?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true); setError(null);
    const body = { kind, done_on: date, platform: platform || null, title: title || null, link: link || null, note: note || null };
    try {
      if (existing) await marketingService.editItem(clientId, existing.id, body); else await marketingService.addItem(clientId, body);
      onSaved();
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  const platforms = Array.from(new Set([...(data.plan?.platforms ?? []), ...data.options.platforms]));
  return (
    <Modal open title={existing ? "Edit entry" : `Record ${data.options.kinds[kind].toLowerCase()}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField label="What" name="it-kind" value={kind} onChange={(v) => setKind(v as ItemKind)} options={Object.entries(data.options.kinds).filter(([v]) => data.my_areas.includes(KIND_AREA[v as ItemKind])).map(([v, l]) => ({ value: v, label: l }))} />
          <Field label="Date done" name="it-date" type="date" max={new Date().toLocaleDateString("en-CA")} value={date} onChange={(e) => setDate(e.target.value)} />
          <SelectField label="Platform" name="it-plat" value={platform} onChange={setPlatform} options={[{ value: "", label: "—" }, ...platforms.map((p) => ({ value: p, label: p }))]} />
          <Field label={kind === "seo" ? "What was done" : "Title / topic"} name="it-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200}
            placeholder={kind === "seo" ? "e.g. 4 GMB posts, 10 backlinks" : "e.g. Smile makeover"} />
        </div>
        <Field label="Link (optional)" name="it-link" value={link} onChange={(e) => setLink(e.target.value)} maxLength={500} placeholder="https://…" />
        <TextAreaField label="Note (optional)" name="it-note" value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000} />
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- campaign

function CampaignModal({ clientId, month, data, campaign, onClose, onSaved }: {
  clientId: number; month: string; data: MkClientMonth; campaign: MkCampaign | null; onClose: () => void; onSaved: () => void;
}) {
  const [platform, setPlatform] = useState<"meta" | "google">(campaign?.platform ?? (data.plan?.ads_platforms[0] as "meta" | "google") ?? "meta");
  const [name, setName] = useState(campaign?.name ?? "");
  const [objective, setObjective] = useState(campaign?.objective ?? "");
  const [budget, setBudget] = useState(campaign ? String(Number(campaign.budget)) : "");
  const [spent, setSpent] = useState(campaign ? String(Number(campaign.spent)) : "");
  const [start, setStart] = useState(campaign?.start_date ?? "");
  const [end, setEnd] = useState(campaign?.end_date ?? "");
  const [note, setNote] = useState(campaign?.note ?? "");
  const [metrics, setMetrics] = useState<{ id?: number; metric: string; target: string; achieved: string }[]>(
    campaign?.metrics.map((m) => ({ id: m.id, metric: m.metric, target: m.target != null ? String(Number(m.target)) : "", achieved: String(Number(m.achieved)) }))
      ?? [{ metric: "Leads", target: "", achieved: "" }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const setM = (i: number, k: "metric" | "target" | "achieved", v: string) => setMetrics((x) => x.map((m, j) => (j === i ? { ...m, [k]: v } : m)));

  const save = async () => {
    setBusy(true); setError(null);
    try {
      await marketingService.saveCampaign(clientId, campaign?.id ?? null, {
        month: campaign?.month?.slice(0, 7) ?? month, platform, name, objective: objective || null, budget: budget || "0", spent: spent || "0",
        start_date: start || null, end_date: end || null, note: note || null,
        metrics: metrics.filter((m) => m.metric.trim()).map((m) => ({ id: m.id, metric: m.metric, target: m.target || null, achieved: m.achieved || "0" })),
      });
      onSaved();
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open size="lg" title={campaign ? "Edit campaign" : `New campaign — ${monthLabel(month)}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={name.trim().length < 2} onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField label="Platform" name="cp-plat" value={platform} onChange={(v) => setPlatform(v as "meta" | "google")} options={[{ value: "meta", label: "Meta (Facebook / Instagram)" }, { value: "google", label: "Google" }]} />
          <Field label="Campaign name" name="cp-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={160} placeholder="e.g. Implant leads – December" />
          <Field label="Objective" name="cp-obj" value={objective} onChange={(e) => setObjective(e.target.value)} maxLength={160} placeholder="e.g. Leads, Messages, Traffic" />
          <div className="grid grid-cols-2 gap-2">
            <Field label="Start" name="cp-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
            <Field label="End" name="cp-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
          </div>
          <Field label="Budget (₹)" name="cp-budget" type="number" min={0} step="0.01" value={budget} onChange={(e) => setBudget(e.target.value)} />
          <Field label="Funds consumed (₹) — comes off the client's funds" name="cp-spent" type="number" min={0} step="0.01" value={spent} onChange={(e) => setSpent(e.target.value)} />
        </div>
        <div>
          <div className="mb-1.5 text-sm font-medium text-slate-700">Results — each with its own target</div>
          <datalist id="mk-metrics">{data.options.metrics.map((m) => <option key={m} value={m} />)}</datalist>
          <div className="space-y-2">
            {metrics.map((m, i) => (
              <div key={i} className="flex items-center gap-2">
                <input list="mk-metrics" value={m.metric} onChange={(e) => setM(i, "metric", e.target.value)} placeholder="e.g. Leads" maxLength={60} className="min-w-0 flex-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
                <input type="number" min={0} value={m.target} onChange={(e) => setM(i, "target", e.target.value)} placeholder="Target" className="w-24 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
                <input type="number" min={0} value={m.achieved} onChange={(e) => setM(i, "achieved", e.target.value)} placeholder="Achieved" className="w-24 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
                <button type="button" onClick={() => setMetrics((x) => x.filter((_, j) => j !== i))} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Remove"><X className="h-4 w-4" /></button>
              </div>
            ))}
          </div>
          <button type="button" onClick={() => setMetrics((x) => [...x, { metric: "", target: "", achieved: "" }])} className="mt-2 text-sm font-medium text-navy-700 hover:underline">+ Add a result</button>
        </div>
        <TextAreaField label="Note (optional)" name="cp-note" value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000} />
      </div>
    </Modal>
  );
}


/** v2.101 (Boss, 29 Dec 2026): the client's report for This month / Previous month / custom dates — deliverables,
 * work done, ads, ad funds received and service payments received. */
function ClientReportButton({ id }: { id: number }) {
  const [open, setOpen] = useState(false);
  const pad = (n: number) => String(n).padStart(2, "0");
  const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const t = new Date();
  const presets = [
    { label: "This month", start: iso(new Date(t.getFullYear(), t.getMonth(), 1)), end: iso(t) },
    { label: "Previous month", start: iso(new Date(t.getFullYear(), t.getMonth() - 1, 1)), end: iso(new Date(t.getFullYear(), t.getMonth(), 0)) },
  ];
  const [start, setStart] = useState(presets[0].start);
  const [end, setEnd] = useState(presets[0].end);
  const ok = !!start && !!end && start <= end;
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm hover:bg-slate-50">
        <FileText className="h-4 w-4" />Report
      </button>
      {open && (
        <Modal open title="Client report" onClose={() => setOpen(false)}
          footer={<>
            <Button variant="ghost" onClick={() => setOpen(false)}>Close</Button>
            <a href={ok ? marketingService.reportRangeUrl(id, start, end, true) : undefined} aria-disabled={!ok}
              className={cx("inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm hover:bg-slate-50", !ok && "pointer-events-none opacity-50")}>
              <Download className="h-4 w-4" />Download PDF</a>
            <a href={ok ? marketingService.reportRangeUrl(id, start, end) : undefined} target="_blank" rel="noreferrer" aria-disabled={!ok}
              className={cx("inline-flex items-center gap-1 rounded-lg bg-navy-900 px-3 py-2 text-sm font-medium text-white hover:bg-navy-800", !ok && "pointer-events-none opacity-50")}>
              <FileText className="h-4 w-4" />Open report</a>
          </>}>
          <div className="mb-3 flex flex-wrap gap-2">
            {presets.map((p) => (
              <button key={p.label} type="button" onClick={() => { setStart(p.start); setEnd(p.end); }}
                className={cx("rounded-full border px-3 py-1 text-sm", start === p.start && end === p.end
                  ? "border-navy-700 bg-navy-700 text-white" : "border-slate-300 text-slate-600 hover:bg-slate-50")}>{p.label}</button>
            ))}
            <span className={cx("rounded-full border px-3 py-1 text-sm", presets.some((p) => p.start === start && p.end === end)
              ? "border-slate-200 text-slate-400" : "border-navy-700 bg-navy-700 text-white")}>Custom dates</span>
          </div>
          <div className="flex flex-wrap gap-3">
            <label className="text-sm text-slate-600">From
              <input type="date" value={start} max={end || undefined} onChange={(e) => setStart(e.target.value)}
                className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
            </label>
            <label className="text-sm text-slate-600">To
              <input type="date" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)}
                className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
            </label>
          </div>
          <p className="mt-3 text-xs text-slate-500">
            The report shows the deliverables, work done and ads for these dates, the ad funds (balance, received, spent),
            each ad-fund payment received, and each service payment received (their Digital Marketing bills).
          </p>
        </Modal>
      )}
    </>
  );
}


/** v2.102 (Boss, 29 Dec 2026): what the client still owes for ads actually spent, after their payments (our fee is
 * billed separately). Negative = advance with us. */
function Owe({ v }: { v: number | string }) {
  const o = Number(v);
  return (
    <>
      <div className="text-slate-500">{o > 0 ? "To collect" : o < 0 ? "Advance with us" : "Ad funds"}</div>
      <div className={cx("font-semibold tabular-nums", o > 0 ? "text-red-600" : o < 0 ? "text-emerald-700" : "text-slate-600")}>
        {o === 0 ? "Settled" : inr(Math.abs(o))}
      </div>
    </>
  );
}
