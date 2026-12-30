"use client";

import { ArrowLeft, BarChart3, ExternalLink, History, MessageCircle, Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { Alert, Badge, Button, Card, cx, Field, Modal, PageHeader, SelectField, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  adSetsService, leadReportsService, rupees,
  type AdSet, type AdSetChange, type AdSetIn, type AdSetStatus, type LeadConfig,
} from "@/services/leadReports";

const STATUS_TONE: Record<AdSetStatus, "green" | "amber" | "slate"> = { running: "green", paused: "amber", stopped: "slate" };
const FIELD_LABEL: Record<string, string> = {
  name: "Name", business: "Business", platform: "Platform", daily_budget: "Daily budget", targeting: "Targeting",
  reel_links: "Reel links", status: "Status", whatsapp_number: "WhatsApp number", whatsapp_holder: "WhatsApp phone holder",
};
type Draft = { name: string; business: string; platform: string; budget: string; targeting: string; links: string[]; status: AdSetStatus;
  wa: string; holder: string };
const empty = (): Draft => ({ name: "", business: "yes_print", platform: "meta", budget: "", targeting: "", links: [""], status: "running", wa: "", holder: "" });

/** v2.106: ad sets, created once (Hitesh). Each day's lead report then has one line per running ad set. */
export function AdSetsPage({ base }: { base: "/admin/lead-reports" | "/employee/lead-reports" }) {
  const [cfg, setCfg] = useState<LeadConfig | null>(null);
  const [list, setList] = useState<AdSet[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [show, setShow] = useState<"all" | AdSetStatus>("running");
  const [editing, setEditing] = useState<AdSet | "new" | null>(null);
  const [d, setD] = useState<Draft>(empty());
  const [busy, setBusy] = useState(false);
  const [formErr, setFormErr] = useState<string | null>(null);
  const [changes, setChanges] = useState<AdSetChange[] | null>(null);

  const load = () => adSetsService.list().then(setList).catch((e) => setError(errorMessage(e)));
  useEffect(() => {
    leadReportsService.config().then(setCfg).catch((e) => setError(errorMessage(e)));
    void load();
  }, []);

  const shown = useMemo(() => (list ?? []).filter((a) => show === "all" || a.status === show), [list, show]);
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: 0, running: 0, paused: 0, stopped: 0 };
    for (const a of list ?? []) { c.all += 1; c[a.status] += 1; }
    return c;
  }, [list]);

  if (error && !list) return <Alert>{error}</Alert>;
  if (!cfg || !list) return <Spinner />;
  const canManage = !!cfg.is_ad_manager;

  function open(a: AdSet | "new") {
    setFormErr(null);
    setChanges(null);
    setEditing(a);
    setD(a === "new" ? empty() : {
      name: a.name, business: a.business, platform: a.platform, budget: String(Number(a.daily_budget ?? 0)),
      targeting: a.targeting ?? "", links: a.reel_links.length ? [...a.reel_links] : [""], status: a.status,
      wa: a.whatsapp_number ?? "", holder: a.whatsapp_holder ?? "",
    });
    if (a !== "new") adSetsService.changes(a.id).then(setChanges).catch(() => setChanges([]));
  }

  async function save() {
    setBusy(true);
    setFormErr(null);
    const body: AdSetIn = {
      name: d.name.trim(), business: d.business, platform: d.platform, daily_budget: Number(d.budget) || 0,
      targeting: d.targeting.trim() || null, reel_links: d.links.map((x) => x.trim()).filter(Boolean), status: d.status,
      whatsapp_number: d.wa.trim(), whatsapp_holder: d.holder.trim(),
    };
    try {
      if (editing === "new") await adSetsService.create(body);
      else if (editing) await adSetsService.update(editing.id, body);
      setEditing(null);
      await load();
    } catch (e) {
      setFormErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function setStatus(a: AdSet, status: AdSetStatus) {
    if (!a.whatsapp_number || !a.whatsapp_holder) {
      open(a); // made before WhatsApp details were asked: fill them first
      setD((x) => ({ ...x, status }));
      setFormErr("Add the WhatsApp number and phone holder, then save.");
      return;
    }
    try {
      await adSetsService.update(a.id, {
        name: a.name, business: a.business, platform: a.platform, daily_budget: Number(a.daily_budget ?? 0),
        targeting: a.targeting, reel_links: a.reel_links, status,
        whatsapp_number: a.whatsapp_number, whatsapp_holder: a.whatsapp_holder,
      });
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  const btn = "inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50";
  return (
    <>
      <PageHeader
        title="Ad sets"
        subtitle="Each ad set is created once: business, platform, daily budget, targeting and reel links. Every running ad set appears in the daily lead report, where only the amount spent and leads are filled."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href={base} className={btn}><ArrowLeft className="h-4 w-4" aria-hidden /> Lead reports</Link>
            <Link href={`${base}/ad-sets/report`} className={btn}><BarChart3 className="h-4 w-4" aria-hidden /> Ad set report</Link>
            {canManage && <Button onClick={() => open("new")}><Plus className="h-4 w-4" aria-hidden /> New ad set</Button>}
          </div>
        }
      />
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!canManage && (
        <div className="mb-3"><Alert tone="navy">Only the people chosen by the Boss (the &quot;Creates and edits ad sets&quot; tick in Employee Management) can add or change ad sets.</Alert></div>
      )}
      <div className="mb-3 flex flex-wrap gap-1.5" role="tablist" aria-label="Show ad sets">
        {(["running", "paused", "stopped", "all"] as const).map((k) => (
          <button key={k} type="button" role="tab" aria-selected={show === k} onClick={() => setShow(k)}
            className={cx("rounded-full border px-3 py-1 text-sm", show === k ? "border-navy-900 bg-navy-900 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50")}>
            {k === "all" ? "All" : k[0].toUpperCase() + k.slice(1)} ({counts[k]})
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <Card className="p-6 text-center text-sm text-slate-500">
          {list.length === 0 ? (canManage ? "No ad sets yet. Create the first one with “New ad set”." : "No ad sets yet.") : "None here."}
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {shown.map((a) => (
            <Card key={a.id} className="p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h3 className="truncate font-semibold text-slate-900" title={a.name}>{a.name}</h3>
                  <p className="text-xs text-slate-500">{a.business_label} · {a.platform_label}</p>
                </div>
                <Badge tone={STATUS_TONE[a.status]}>{a.status_label}</Badge>
              </div>
              <p className="mt-2 text-sm text-slate-700">Daily budget <b className="tabular-nums">{rupees(a.daily_budget)}</b></p>
              {a.whatsapp_number ? (
                <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-700">
                  <MessageCircle className="h-4 w-4 text-green-600" aria-hidden />
                  <a href={`https://wa.me/91${a.whatsapp_number}`} target="_blank" rel="noreferrer" className="font-medium tabular-nums text-navy-700 hover:underline">{a.whatsapp_number}</a>
                  {a.whatsapp_holder && <span className="text-slate-500">· held by <b className="font-medium text-slate-700">{a.whatsapp_holder}</b></span>}
                </p>
              ) : <p className="mt-1 text-xs text-amber-700">WhatsApp number not added yet</p>}
              {a.targeting && <p className="mt-1 line-clamp-3 whitespace-pre-wrap text-xs text-slate-600"><span className="font-medium text-slate-700">Targeting:</span> {a.targeting}</p>}
              {a.reel_links.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {a.reel_links.map((l, i) => (
                    <a key={l} href={l} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-navy-700 hover:bg-slate-200" title={l}>
                      Reel {i + 1} <ExternalLink className="h-3 w-3" aria-hidden />
                    </a>
                  ))}
                </div>
              )}
              {canManage && (
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button variant="secondary" onClick={() => open(a)}><Pencil className="h-4 w-4" aria-hidden /> Edit</Button>
                  {a.status !== "running" && <Button variant="ghost" onClick={() => void setStatus(a, "running")}>Set running</Button>}
                  {a.status === "running" && <Button variant="ghost" onClick={() => void setStatus(a, "paused")}>Pause</Button>}
                  {a.status !== "stopped" && <Button variant="ghost" onClick={() => void setStatus(a, "stopped")}>Stop</Button>}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}

      <Modal open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? "New ad set" : "Edit ad set"} size="lg"
        footer={<>
          <Button variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
          <Button loading={busy} disabled={d.name.trim().length < 2 || d.budget.trim() === "" || d.wa.replace(/\D/g, "").length < 10 || d.holder.trim().length < 2} onClick={() => void save()}>Save</Button>
        </>}>
        <div className="space-y-3">
          <Field label="Ad set name *" name="as-name" value={d.name} maxLength={120} onChange={(e) => setD({ ...d, name: e.target.value })}
            placeholder="e.g. Ortho doctors – Punjab – Reel 3" voice={false} />
          <div className="grid gap-3 sm:grid-cols-3">
            <SelectField label="Business *" name="as-business" value={d.business} onChange={(v) => setD({ ...d, business: v })}
              options={(cfg.businesses ?? []).map((b) => ({ value: b.key, label: b.label }))} />
            <SelectField label="Platform *" name="as-platform" value={d.platform} onChange={(v) => setD({ ...d, platform: v })}
              options={[{ value: "meta", label: "Meta" }, { value: "google", label: "Google" }]} />
            <Field label="Daily budget (₹) *" name="as-budget" type="number" min={0} step="1" inputMode="decimal" value={d.budget}
              onChange={(e) => setD({ ...d, budget: e.target.value })} />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="WhatsApp number (leads come to) *" name="as-wa" type="tel" inputMode="tel" maxLength={16} value={d.wa}
              onChange={(e) => setD({ ...d, wa: e.target.value })} placeholder="10-digit mobile number" voice={false} />
            <Field label="WhatsApp phone holder *" name="as-holder" value={d.holder} maxLength={120}
              onChange={(e) => setD({ ...d, holder: e.target.value })} placeholder="Who keeps this phone, e.g. Kavita" voice={false} />
          </div>
          <TextAreaField label="Detailed targeting" name="as-targeting" value={d.targeting} rows={4} maxLength={5000}
            onChange={(e) => setD({ ...d, targeting: e.target.value })} placeholder="Age, gender, locations, interests, behaviours, exclusions…" />
          <fieldset>
            <legend className="mb-1 text-sm font-medium text-slate-700">Reel links</legend>
            <div className="space-y-2">
              {d.links.map((l, i) => (
                <div key={i} className="flex gap-2">
                  <input aria-label={`Reel link ${i + 1}`} value={l} onChange={(e) => setD({ ...d, links: d.links.map((x, j) => (j === i ? e.target.value : x)) })}
                    placeholder="https://www.instagram.com/reel/…" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                  <button type="button" aria-label={`Remove reel link ${i + 1}`} onClick={() => setD({ ...d, links: d.links.length === 1 ? [""] : d.links.filter((_, j) => j !== i) })}
                    className="rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600"><Trash2 className="h-4 w-4" aria-hidden /></button>
                </div>
              ))}
            </div>
            {d.links.length < 10 && (
              <button type="button" onClick={() => setD({ ...d, links: [...d.links, ""] })} className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-navy-700 hover:underline">
                <Plus className="h-4 w-4" aria-hidden /> Add another reel
              </button>
            )}
          </fieldset>
          <SelectField label="Status" name="as-status" value={d.status} onChange={(v) => setD({ ...d, status: v as AdSetStatus })}
            options={[{ value: "running", label: "Running (shows in the daily lead report)" }, { value: "paused", label: "Paused" }, { value: "stopped", label: "Stopped" }]} />
          {editing !== "new" && <p className="text-xs text-slate-500">Changing the budget doesn&apos;t change past days: each day&apos;s report keeps the budget of that day.</p>}
          {formErr && <Alert>{formErr}</Alert>}
          {editing !== "new" && changes && changes.length > 0 && (
            <details className="rounded-lg border border-slate-200 p-3 text-sm">
              <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-slate-700"><History className="h-4 w-4" aria-hidden /> History ({changes.length})</summary>
              <ul className="mt-2 space-y-1.5">
                {changes.map((c, i) => (
                  <li key={i} className="text-xs text-slate-600">
                    <span className="text-slate-500">{formatDateTime(c.at)}{c.by ? ` · ${c.by}` : ""}:</span>{" "}
                    {c.action === "created" ? "Created" : c.changes.map((x) => `${FIELD_LABEL[x.field] ?? x.field}: ${fmt(x.field, x.from)} → ${fmt(x.field, x.to)}`).join("; ") || "Saved"}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      </Modal>
    </>
  );
}

function fmt(field: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (field === "daily_budget") return rupees(String(v));
  if (field === "reel_links") return `${(v as string[]).length} link(s)`;
  if (field === "targeting") return String(v).length > 40 ? `${String(v).slice(0, 40)}…` : String(v);
  return String(v);
}
