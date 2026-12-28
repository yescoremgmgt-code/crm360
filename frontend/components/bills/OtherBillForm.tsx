"use client";

import { ArrowLeft, FileUp, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { Alert, Button, Card, Field, PageHeader, SelectField, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { billsService, rupees, type BillMeta, type OtherParty, type OtherRead } from "@/services/bills";

type Line = { service: string; description: string; quantity: string; unit: string; rate: string; gst_rate: string };

const emptyLine = (): Line => ({ service: "", description: "", quantity: "1", unit: "Month", rate: "", gst_rate: "18" });

/** A short service name from the bill line ("Social media marketing for the month of …" → "Social media marketing"). */
function serviceOf(desc: string): string {
  const s = desc.split(/\s+for\s+|\s+-\s+|\(|,/i)[0].trim();
  return (s || desc).slice(0, 80);
}

/**
 * v2.98 (Boss, 28 Dec 2026): record a bill made in other software. Upload its PDF → the CRM fills the form → check →
 * Save. Makes a Digital Marketing sales order (waiting for payment) and the bill under its own number.
 */
export function OtherBillForm({ base }: { base: string }) {
  const router = useRouter();
  const [meta, setMeta] = useState<BillMeta | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [read, setRead] = useState<OtherRead | null>(null);
  const [reading, setReading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [business, setBusiness] = useState("yce_network");
  const [no, setNo] = useState("");
  const [date, setDate] = useState("");
  const [sp, setSp] = useState("");
  const [party, setParty] = useState("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [gstin, setGstin] = useState("");
  const [state, setState] = useState("");
  const [address, setAddress] = useState("");
  const [lines, setLines] = useState<Line[]>([emptyLine()]);

  useEffect(() => {
    billsService.meta().then(setMeta).catch((e) => setErr(errorMessage(e)));
  }, []);

  async function pick(f: File | null) {
    setFile(f);
    setRead(null);
    setErr(null);
    if (!f) return;
    setReading(true);
    try {
      const r = await billsService.readOther(f);
      setRead(r);
      setNo(r.invoice_no ?? "");
      setDate(r.invoice_date ?? "");
      setName(r.customer_name ?? "");
      setGstin(r.customer_gstin ?? "");
      setState(r.customer_state ?? "");
      setAddress(r.customer_address ?? "");
      setPhone(r.customer_phone ?? "");
      const best = r.parties.find((p) => p.same_gstin) ?? (r.parties.length === 1 ? r.parties[0] : undefined);
      choose(best ?? null);
      setLines(r.items.length ? r.items.map((it) => ({
        service: serviceOf(it.description), description: it.description, quantity: String(it.quantity ?? 1),
        unit: it.unit || "Month", rate: it.rate != null ? String(it.rate) : "", gst_rate: String(it.gst_rate ?? 18),
      })) : [emptyLine()]);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setReading(false);
    }
  }

  function choose(p: OtherParty | null) {
    setParty(p ? p.phone : "");
    if (p) setPhone(p.phone);
  }

  const states = meta?.states ?? [];
  const gstState = gstin.length >= 2 ? states.find((s) => s.code === gstin.slice(0, 2))?.name : undefined;
  const seller = meta?.businesses.find((b) => b.key === business)?.profile;
  const intra = (gstin.length >= 2 ? gstin.slice(0, 2) : states.find((s) => s.name === state)?.code) === seller?.state_code;
  const total = useMemo(() => lines.reduce((a, l) => {
    const taxable = Math.round(Number(l.quantity || 0) * Number(l.rate || 0) * 100) / 100;
    return a + taxable + Math.round(taxable * Number(l.gst_rate || 0)) / 100;
  }, 0), [lines]);
  const pdfTotal = read?.grand_total != null ? Number(read.grand_total) : null;
  const mismatch = pdfTotal != null && Math.abs(Math.round(total) - pdfTotal) > 1;
  const upd = (i: number, v: Partial<Line>) => setLines((ls) => ls.map((l, k) => (k === i ? { ...l, ...v } : l)));

  async function save() {
    if (!file) return;
    setErr(null);
    setSaving(true);
    try {
      const r = await billsService.recordOther(file, {
        business, invoice_no: no.trim(), invoice_date: date, seller: read?.seller || null,
        salesperson_id: sp ? Number(sp) : null, customer_name: name.trim(), customer_phone: phone.trim(),
        customer_address: address.trim() || null, customer_gstin: gstin.trim() || null,
        customer_state: gstState ?? (state || null), expected_total: pdfTotal,
        items: lines.map((l) => ({ service: l.service.trim() || null, description: l.description.trim(),
          quantity: l.quantity, unit: l.unit.trim() || null, rate: l.rate, gst_rate: Number(l.gst_rate) })),
      });
      router.push(`${base}/bills/${r.bill_id}`);
    } catch (e) {
      setErr(errorMessage(e));
      setSaving(false);
    }
  }

  if (!meta) return err ? <Alert>{err}</Alert> : <Spinner />;
  if (!meta.is_manager) return <Alert>Only the Boss, Satish Sir and Lallan Sir can record bills from other software.</Alert>;

  return (
    <>
      <PageHeader title="Record a bill from other software"
        subtitle="Keeps the bill's own number (not the CRM series) and makes a Digital Marketing sales order for it"
        actions={<Link href={`${base}/bills`}><Button variant="secondary"><ArrowLeft className="mr-1 h-4 w-4" aria-hidden /> Bills</Button></Link>} />

      <Card className="mb-4 p-4">
        <label className="flex cursor-pointer items-center gap-3 rounded-lg border-2 border-dashed border-slate-300 p-4 hover:bg-slate-50">
          <FileUp className="h-6 w-6 text-slate-500" aria-hidden />
          <span className="text-sm">
            <b>{file ? file.name : "Upload the bill's PDF"}</b>
            <span className="block text-slate-500">The form fills itself from the PDF — check it before saving. The PDF is kept with the order.</span>
          </span>
          <input type="file" accept="application/pdf,.pdf" className="hidden" onChange={(e) => void pick(e.target.files?.[0] ?? null)} />
        </label>
        {reading && <div className="mt-3"><Spinner /></div>}
        {read && read.errors.length > 0 && <div className="mt-3"><Alert tone="amber">{read.errors.join(" ")}</Alert></div>}
        {read && read.warnings.length > 0 && <div className="mt-3"><Alert tone="amber">{read.warnings.join(" ")}</Alert></div>}
      </Card>

      {file && !reading && (
        <>
          <Card className="mb-4 p-4">
            <h2 className="mb-3 font-semibold text-slate-900">Bill</h2>
            {read?.seller && <p className="mb-3 text-xs text-slate-500">Made by: {read.seller}</p>}
            <div className="grid gap-3 sm:grid-cols-4">
              <SelectField label="Business *" name="ob-business" value={business} onChange={setBusiness}
                options={meta.businesses.filter((b) => b.profile?.is_active).map((b) => ({ value: b.key, label: b.label }))} />
              <Field label="Bill no. (as on the bill) *" name="ob-no" value={no} onChange={(e) => setNo(e.target.value)} maxLength={30} />
              <Field label="Bill date *" name="ob-date" type="date" value={date} max={meta.today} onChange={(e) => setDate(e.target.value)} />
              <SelectField label="Salesperson (optional)" name="ob-sp" value={sp} onChange={setSp}
                options={[{ value: "", label: "Me (who is recording it)" }, ...(read?.salespeople ?? []).map((u) => ({ value: String(u.id), label: u.name }))]} />
            </div>
          </Card>

          <Card className="mb-4 p-4">
            <h2 className="mb-1 font-semibold text-slate-900">Party</h2>
            <p className="mb-3 text-xs text-slate-500">The client ledger is kept by phone number — pick the existing party so this bill joins their ledger.</p>
            {read && read.parties.length > 0 && (
              <div className="mb-3 space-y-1.5">
                {read.parties.map((p) => (
                  <label key={p.phone} className="flex cursor-pointer items-start gap-2 rounded-lg border border-slate-200 p-2 text-sm hover:bg-slate-50">
                    <input type="radio" name="ob-party" className="mt-1" checked={party === p.phone} onChange={() => choose(p)} />
                    <span>Add to existing party: <b>{p.name}</b> · {p.phone}{p.gstin ? ` · GSTIN ${p.gstin}` : ""}
                      <span className="block text-xs text-slate-500">{p.orders} order{p.orders === 1 ? "" : "s"}{p.last_order ? ` · latest ${p.last_order}` : ""}{p.same_gstin ? " · same GSTIN" : ""}</span></span>
                  </label>
                ))}
                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 p-2 text-sm hover:bg-slate-50">
                  <input type="radio" name="ob-party" checked={party === ""} onChange={() => choose(null)} />
                  New party (enter the phone number below)
                </label>
              </div>
            )}
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Party name *" name="ob-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
              <Field label="Phone *" name="ob-phone" value={phone} onChange={(e) => { setPhone(e.target.value); setParty(""); }} maxLength={20} inputMode="tel" />
              <Field label="GSTIN" name="ob-gstin" value={gstin} onChange={(e) => setGstin(e.target.value.toUpperCase())} maxLength={15} />
              {gstState ? (
                <Field label="State (from GSTIN)" name="ob-state-g" value={gstState} readOnly />
              ) : (
                <SelectField label="State *" name="ob-state" value={state} onChange={setState}
                  options={[{ value: "", label: "Choose state…" }, ...states.map((s) => ({ value: s.name, label: `${s.name} (${s.code})` }))]} />
              )}
              <div className="sm:col-span-2"><TextAreaField label="Address" name="ob-address" value={address} rows={2} maxLength={1000} onChange={(e) => setAddress(e.target.value)} /></div>
            </div>
          </Card>

          <Card className="mb-4 p-4">
            <h2 className="mb-3 font-semibold text-slate-900">Lines</h2>
            <div className="space-y-3">
              {lines.map((l, i) => (
                <div key={i} className="grid gap-2 rounded-lg border border-slate-200 p-3 sm:grid-cols-12">
                  <div className="sm:col-span-4"><Field label="Service (on the order)" name={`ob-s-${i}`} value={l.service} onChange={(e) => upd(i, { service: e.target.value })} maxLength={160} /></div>
                  <div className="sm:col-span-8"><Field label="Description (as on the bill) *" name={`ob-d-${i}`} value={l.description} onChange={(e) => upd(i, { description: e.target.value })} maxLength={1000} /></div>
                  <div className="sm:col-span-2"><Field label="Qty *" name={`ob-q-${i}`} type="number" min={0} step="any" value={l.quantity} onChange={(e) => upd(i, { quantity: e.target.value })} /></div>
                  <div className="sm:col-span-2"><Field label="Unit" name={`ob-u-${i}`} value={l.unit} onChange={(e) => upd(i, { unit: e.target.value })} maxLength={20} /></div>
                  <div className="sm:col-span-3"><Field label="Rate (before GST) *" name={`ob-r-${i}`} type="number" min={0} step="any" value={l.rate} onChange={(e) => upd(i, { rate: e.target.value })} /></div>
                  <div className="sm:col-span-2">
                    <SelectField label="GST %" name={`ob-g-${i}`} value={l.gst_rate} onChange={(v) => upd(i, { gst_rate: v })}
                      options={(meta.gst_rates ?? [0, 5, 12, 18, 28]).map((g) => ({ value: String(g), label: `${g}%` }))} />
                  </div>
                  <div className="flex items-end sm:col-span-3">
                    {lines.length > 1 && (
                      <button type="button" onClick={() => setLines((ls) => ls.filter((_, k) => k !== i))}
                        className="inline-flex items-center gap-1 rounded-md px-2 py-2 text-xs text-red-700 ring-1 ring-red-200 hover:bg-red-50">
                        <Trash2 className="h-3.5 w-3.5" aria-hidden /> Remove line
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
            <button type="button" onClick={() => setLines((ls) => [...ls, emptyLine()])}
              className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-navy-700 hover:underline">
              <Plus className="h-4 w-4" aria-hidden /> Add line
            </button>
            <div className="mt-4 flex flex-wrap items-center justify-end gap-4 text-sm">
              <span className="text-slate-500">{intra ? "CGST + SGST" : "IGST"}</span>
              <span>Total: <b>{rupees(Math.round(total))}</b></span>
              {pdfTotal != null && <span className={mismatch ? "font-semibold text-red-700" : "text-emerald-700"}>Bill says {rupees(pdfTotal)}{mismatch ? " — doesn't match" : " ✓"}</span>}
            </div>
          </Card>

          {err && <div className="mb-3"><Alert>{err}</Alert></div>}
          <div className="flex justify-end gap-2">
            <Link href={`${base}/bills`}><Button variant="secondary" disabled={saving}>Cancel</Button></Link>
            <Button loading={saving} disabled={!no.trim() || !date || !name.trim() || !phone.trim() || mismatch} onClick={() => void save()}>
              Save bill {no ? no : ""} + sales order
            </Button>
          </div>
        </>
      )}
    </>
  );
}
