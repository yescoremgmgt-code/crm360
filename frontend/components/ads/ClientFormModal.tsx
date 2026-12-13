"use client";

import { useState } from "react";

import { Alert, Button, Field, Modal, SelectField, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { adsService, type AdClient, type AdOptions } from "@/services/adAccounts";

/** v2.18: add or edit an ad client. */
export function ClientFormModal({ opts, client, onClose, onSaved }: {
  opts: AdOptions; client?: AdClient; onClose: () => void; onSaved: (id: number) => void;
}) {
  const ob = Number(client?.opening_balance ?? 0);
  const [f, setF] = useState({
    name: client?.name ?? "", business_name: client?.business_name ?? "", phone: client?.phone ?? "",
    city: client?.city ?? "", business_type: client?.business_type ?? "",
    handled_by_id: client?.handled_by_id ? String(client.handled_by_id) : "",
    opening_amount: ob ? String(Math.abs(ob)) : "", opening_side: ob < 0 ? "owes" : "advance",
    default_fee: client?.default_fee ?? "", notes: client?.notes ?? "", is_active: client?.is_active ?? true,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (v: string | boolean) => setF((p) => ({ ...p, [k]: v }));

  async function save() {
    setError(null);
    const amt = Number(f.opening_amount || 0);
    if (Number.isNaN(amt) || amt < 0) { setError("Enter a valid opening balance."); return; }
    const body = {
      name: f.name.trim(), business_name: f.business_name.trim() || null, phone: f.phone.trim() || null,
      city: f.city.trim() || null, business_type: f.business_type.trim() || null,
      handled_by_id: f.handled_by_id ? Number(f.handled_by_id) : null,
      opening_balance: String(f.opening_side === "owes" ? -amt : amt),
      default_fee: f.default_fee === "" ? null : String(f.default_fee), notes: f.notes.trim() || null, is_active: f.is_active,
    };
    setBusy(true);
    try {
      const out = client ? await adsService.updateClient(client.id, body) : await adsService.createClient(body);
      onSaved(out.id);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open title={client ? `Edit ${client.name}` : "Add ad client"} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={() => void save()}>Save</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <Field label="Client name" name="name" value={f.name} onChange={(e) => set("name")(e.target.value)} placeholder="Dr. Rakesh Sharma" required />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Clinic / business name" name="business_name" value={f.business_name} onChange={(e) => set("business_name")(e.target.value)} />
          <Field label="Business type" name="business_type" value={f.business_type} onChange={(e) => set("business_type")(e.target.value)} placeholder="Dental, Ortho, Derma…" />
          <Field label="Phone" name="phone" value={f.phone} onChange={(e) => set("phone")(e.target.value)} inputMode="tel" voice={false} />
          <Field label="City" name="city" value={f.city} onChange={(e) => set("city")(e.target.value)} />
        </div>
        <SelectField label="Handled by" name="handled_by_id" value={f.handled_by_id} onChange={set("handled_by_id")}
          options={[{ value: "", label: "— Not set —" }, ...opts.people.map((p) => ({ value: String(p.id), label: p.full_name }))]} />
        <Field label="Our usual monthly fee (₹)" name="default_fee" type="number" min={0} step="0.01" voice={false}
          value={f.default_fee} onChange={(e) => set("default_fee")(e.target.value)}
          hint="Filled in automatically when you add this client's fee. Leave empty if there's no fixed fee." />
        <div>
          <p className="mb-1.5 text-sm font-medium text-slate-700">Opening balance (before you started recording here)</p>
          <div className="flex flex-wrap items-center gap-2">
            <input type="number" min={0} step="0.01" value={f.opening_amount} onChange={(e) => set("opening_amount")(e.target.value)}
              placeholder="0" aria-label="Opening balance amount" className="w-40 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <select value={f.opening_side} onChange={(e) => set("opening_side")(e.target.value)} aria-label="Opening balance type"
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
              <option value="advance">Client has advance with us</option>
              <option value="owes">Client owes us</option>
            </select>
          </div>
        </div>
        <TextAreaField label="Notes" name="notes" rows={2} value={f.notes} onChange={(e) => set("notes")(e.target.value)} />
        {client && (
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={!f.is_active} onChange={(e) => set("is_active")(!e.target.checked)} />
            We've stopped running ads for this client (hides it from the list; the record is kept)
          </label>
        )}
      </div>
    </Modal>
  );
}
