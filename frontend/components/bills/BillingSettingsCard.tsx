"use client";

import { ReceiptText } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Alert, Badge, Button, Card, Field, Modal, SelectField, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { BillLookSection, type Look } from "@/components/bills/BillLookSection";
import { billsService, type BillingProfile, type BusinessRow, type StateOpt } from "@/services/bills";

type Form = Record<keyof Omit<BillingProfile, "business" | "business_label" | "is_active" | "default_gst" | "theme_design" | "theme_color" | "show_bank" | "logo_file" | "discount_on_total">, string> & {
  default_gst: string;
  is_active: boolean;
} & Look; // v2.71

const EMPTY: Form = {
  legal_name: "", trade_name: "", address: "", state: "", state_code: "", gstin: "", pan: "", phone: "", email: "",
  bank_name: "", account_name: "", account_no: "", ifsc: "", branch: "", upi_id: "", invoice_prefix: "", default_hsn: "",
  default_gst: "18", terms: "", estimate_terms: "", is_active: true,
  theme_design: "classic", theme_color: "", show_bank: true, // v2.71
};

/** Boss: seller details printed on bills, one set per business. */
export function BillingSettingsCard() {
  const [rows, setRows] = useState<BusinessRow[] | null>(null);
  const [states, setStates] = useState<StateOpt[]>([]);
  const [rates, setRates] = useState<number[]>([0, 5, 12, 18, 28]);
  const [edit, setEdit] = useState<BusinessRow | null>(null);
  const [f, setF] = useState<Form>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  // v2.23: the Boss's signature, printed on every bill
  const [sig, setSig] = useState<number | null>(null);
  const [sigBusy, setSigBusy] = useState(false);
  const sigInput = useRef<HTMLInputElement>(null);
  // v2.71: bill look
  const [presets, setPresets] = useState<Record<string, string>>({});
  const [logoFile, setLogoFile] = useState<string | null>(null);

  async function uploadSig(file: File | undefined) {
    if (!file) return;
    setSigBusy(true);
    setError(null);
    try {
      const r = await billsService.uploadSignature(file);
      setSig(r.signature);
      setMsg("Signature saved. It now appears on every bill.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSigBusy(false);
      if (sigInput.current) sigInput.current.value = "";
    }
  }
  async function removeSig() {
    if (!window.confirm("Remove the signature from bills?")) return;
    setSigBusy(true);
    try {
      await billsService.removeSignature();
      setSig(null);
      setMsg("Signature removed.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSigBusy(false);
    }
  }

  useEffect(() => {
    billsService.settings().then((r) => { setRows(r.businesses); setStates(r.states); setRates(r.gst_rates); setSig(r.signature ?? null); setPresets(r.theme_presets ?? {}); }).catch((e) => setError(errorMessage(e)));
  }, []);

  function open(b: BusinessRow) {
    const p = b.profile ?? {};
    const next = { ...EMPTY };
    for (const k of Object.keys(EMPTY) as (keyof Form)[]) {
      const v = (p as Record<string, unknown>)[k];
      if (v === undefined || v === null) continue;
      (next as Record<string, unknown>)[k] = k === "is_active" || k === "show_bank" ? Boolean(v) : k === "default_gst" ? String(Number(v)) : String(v);
    }
    if (!b.profile && b.key === "yes_print") next.invoice_prefix = "YP";
    setF(next);
    setLogoFile(b.profile?.logo_file ?? null);
    setEdit(b);
    setError(null);
    setMsg(null);
  }

  async function save() {
    if (!edit) return;
    setBusy(true);
    setError(null);
    try {
      const body: Partial<BillingProfile> = {};
      for (const [k, v] of Object.entries(f)) {
        if (k === "default_gst") (body as Record<string, unknown>)[k] = Number(v);
        else (body as Record<string, unknown>)[k] = typeof v === "string" ? v.trim() || null : v;
      }
      const r = await billsService.saveSettings(edit.key, body);
      setRows(r.businesses);
      setMsg(`${edit.label}: billing details saved.`);
      setEdit(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const set = (k: keyof Form) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  return (
    <Card className="p-5" >
      <div id="billing" className="mb-1 flex items-center gap-2">
        <ReceiptText className="h-4 w-4 text-slate-400" aria-hidden />
        <h2 className="text-base font-semibold text-slate-900">Billing businesses</h2>
      </div>
      <p className="mb-3 text-sm text-slate-500">
        The company details printed on GST bills. A business can be billed only after its details are saved here.
      </p>
      {msg && <div className="mb-3"><Alert tone="green">{msg}</Alert></div>}
      <div className="mb-4 flex flex-wrap items-center gap-3 rounded-lg bg-slate-50 p-3">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-slate-800">My signature</p>
          <p className="text-xs text-slate-500">
            Printed above &quot;Authorised signatory&quot; on every bill. Sign in dark ink on white paper and upload a photo or scan (PNG/JPG); the white background is removed automatically.
          </p>
        </div>
        {sig ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={`/api/bills/signature?v=${sig}`} alt="Your signature" className="h-12 max-w-[160px] rounded bg-white object-contain p-1 ring-1 ring-slate-200" />
        ) : <span className="text-xs text-slate-400">No signature yet</span>}
        <div className="flex gap-2">
          <Button variant="secondary" loading={sigBusy} onClick={() => sigInput.current?.click()}>{sig ? "Replace" : "Upload signature"}</Button>
          {sig && <Button variant="ghost" disabled={sigBusy} onClick={() => void removeSig()}>Remove</Button>}
        </div>
        <input ref={sigInput} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => void uploadSig(e.target.files?.[0])} />
      </div>
      {!rows ? (
        error ? <Alert>{error}</Alert> : <p className="text-sm text-slate-500">Loading…</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {rows.map((b) => (
            <li key={b.key} className="flex items-center gap-3 py-2.5">
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium text-slate-900">{b.label}</div>
                <div className="truncate text-xs text-slate-500">
                  {b.profile ? `${b.profile.legal_name} · ${b.profile.gstin || "no GSTIN"} · prefix ${b.profile.invoice_prefix}` : "Not set up"}
                </div>
              </div>
              {b.profile ? <Badge tone={b.profile.is_active === false ? "slate" : "green"}>{b.profile.is_active === false ? "Off" : "Ready"}</Badge> : <Badge tone="amber">Not set up</Badge>}
              <Button variant="secondary" onClick={() => open(b)}>{b.profile ? "Edit" : "Set up"}</Button>
            </li>
          ))}
        </ul>
      )}

      <Modal open={!!edit} onClose={() => setEdit(null)} title={`Billing details — ${edit?.label ?? ""}`} size="lg"
        footer={<>
          <Button variant="ghost" onClick={() => setEdit(null)}>Close</Button>
          <Button onClick={save} loading={busy}>Save</Button>
        </>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Legal company name *" name="bp-legal" value={f.legal_name} onChange={set("legal_name")} maxLength={200} />
          <Field label="Trade / brand name" name="bp-trade" value={f.trade_name} onChange={set("trade_name")} maxLength={200} hint="Shown big at the top (e.g. Yes Print)" />
          <div className="sm:col-span-2">
            <TextAreaField label="Address *" name="bp-addr" value={f.address} onChange={set("address")} rows={2} maxLength={1000} />
          </div>
          <SelectField label="State *" name="bp-state" value={f.state_code}
            onChange={(v) => setF({ ...f, state_code: v, state: states.find((s) => s.code === v)?.name ?? "" })}
            options={[{ value: "", label: "Choose…" }, ...states.map((s) => ({ value: s.code, label: `${s.name} (${s.code})` }))]} />
          <Field label="GSTIN" name="bp-gstin" value={f.gstin} onChange={(e) => setF({ ...f, gstin: e.target.value.toUpperCase().replace(/\s/g, "") })} maxLength={15} hint="The state is taken from the GSTIN's first two digits" />
          <Field label="PAN" name="bp-pan" value={f.pan} onChange={(e) => setF({ ...f, pan: e.target.value.toUpperCase() })} maxLength={10} />
          <Field label="Phone" name="bp-phone" value={f.phone} onChange={set("phone")} maxLength={40} />
          <Field label="Email" name="bp-email" type="email" value={f.email} onChange={set("email")} maxLength={255} />
          <Field label="Bill number prefix *" name="bp-prefix" value={f.invoice_prefix} onChange={(e) => setF({ ...f, invoice_prefix: e.target.value.toUpperCase() })} maxLength={10} hint="Short code for this business (bill numbers themselves are plain: 3861, 3862 …)" />
          <Field label="Default HSN/SAC" name="bp-hsn" value={f.default_hsn} onChange={set("default_hsn")} maxLength={10} hint="Filled in on new bill lines" />
          <SelectField label="Default GST" name="bp-gst" value={f.default_gst} onChange={(v) => setF({ ...f, default_gst: v })} options={rates.map((r) => ({ value: String(r), label: `${r}%` }))} />
          <Field label="Bank name" name="bp-bank" value={f.bank_name} onChange={set("bank_name")} maxLength={120} />
          <Field label="Account name" name="bp-acname" value={f.account_name} onChange={set("account_name")} maxLength={160} />
          <Field label="Account number" name="bp-acno" value={f.account_no} onChange={set("account_no")} maxLength={40} />
          <Field label="IFSC" name="bp-ifsc" value={f.ifsc} onChange={(e) => setF({ ...f, ifsc: e.target.value.toUpperCase() })} maxLength={15} />
          <Field label="Branch" name="bp-branch" value={f.branch} onChange={set("branch")} maxLength={120} />
          <Field label="UPI ID" name="bp-upi" value={f.upi_id} onChange={set("upi_id")} maxLength={80} />
          <div className="sm:col-span-2">
            <TextAreaField label="Terms printed on the bill" name="bp-terms" value={f.terms} onChange={set("terms")} rows={3} maxLength={2000} />
          </div>
          {edit?.key === "yes_print" && (
            <div className="sm:col-span-2">
              <TextAreaField label="Default terms & conditions on estimates" name="bp-est-terms" value={f.estimate_terms}
                onChange={set("estimate_terms")} rows={4} maxLength={4000}
                hint="Filled in on every new estimate; the salesperson can change it on each estimate." />
            </div>
          )}
          <label className="flex items-center gap-2 text-sm text-slate-700 sm:col-span-2">
            <input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />
            Bills can be made for this business
          </label>
        </div>
        {edit && (
          <BillLookSection
            business={edit.key}
            saved={!!edit.profile}
            look={{ theme_design: f.theme_design, theme_color: f.theme_color, show_bank: f.show_bank }}
            onLook={(l) => setF({ ...f, ...l })}
            seller={{ ...(f as unknown as Partial<BillingProfile>), business: edit.key, default_gst: Number(f.default_gst), logo_file: logoFile }}
            presets={presets}
            signature={sig}
            onLogoChanged={(file) => {
              setLogoFile(file);
              setRows((rs) => rs?.map((r) => (r.key === edit.key && r.profile ? { ...r, profile: { ...r.profile, logo_file: file } } : r)) ?? rs);
              setMsg(file ? "Logo saved." : "Logo removed.");
            }}
          />
        )}
        {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      </Modal>
    </Card>
  );
}
