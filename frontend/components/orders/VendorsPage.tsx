"use client";

import { Pencil, Plus } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Alert, Badge, Button, Card, Field, Modal, PageHeader, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { ordersService, vendorsService, type OrderMeta, type Vendor, type VendorInput } from "@/services/orders";

const EMPTY: VendorInput = {
  name: "", services: [], contact_person: null, phone: null, alt_phone: null, email: null,
  address: null, gstin: null, notes: null, is_active: true,
};

/** Vendors for outsourced stages (printing, paper, lamination, creasing, die cutting…). */
export function VendorsPage() {
  const [meta, setMeta] = useState<OrderMeta | null>(null);
  const [rows, setRows] = useState<Vendor[] | null>(null);
  const [service, setService] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<Vendor | "new" | null>(null);

  const load = useCallback(() => {
    vendorsService
      .list({ service: service || undefined, include_inactive: true })
      .then(setRows)
      .catch((e) => setError(errorMessage(e)));
  }, [service]);

  useEffect(() => {
    ordersService.meta().then(setMeta).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  if (meta && !meta.can_manage_vendors) return <Alert>Only management can manage vendors.</Alert>;
  const labels = meta?.vendor_services ?? {};

  return (
    <>
      <PageHeader
        title="Vendors"
        subtitle="Printing, paper, lamination, creasing, die-cutting and transport partners"
        actions={
          <Button onClick={() => setEditing("new")}>
            <Plus className="h-4 w-4" aria-hidden /> Add vendor
          </Button>
        }
      />
      <Card className="p-4">
        <div className="mb-3 flex flex-wrap gap-1.5">
          {[["", "All"], ...Object.entries(labels)].map(([k, v]) => (
            <button
              key={k}
              onClick={() => setService(k)}
              className={
                "rounded-full px-3 py-1 text-sm " +
                (service === k ? "bg-navy-900 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200")
              }
            >
              {v}
            </button>
          ))}
        </div>
        {error && <Alert>{error}</Alert>}
        {!rows ? (
          <Spinner />
        ) : rows.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-500">No vendors yet. Add the people you outsource work to.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {rows.map((v) => (
              <li key={v.id} className="flex items-start gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-slate-900">{v.name}</span>
                    {!v.is_active && <Badge>Inactive</Badge>}
                    {v.services.map((s) => (
                      <Badge key={s} tone="blue">{labels[s] ?? s}</Badge>
                    ))}
                  </div>
                  <div className="text-sm text-slate-500">
                    {[v.contact_person, v.phone, v.email].filter(Boolean).join(" · ") || "No contact details"}
                  </div>
                  {v.address && <div className="text-xs text-slate-500">{v.address}</div>}
                </div>
                <Button variant="ghost" onClick={() => setEditing(v)} aria-label={`Edit ${v.name}`}>
                  <Pencil className="h-4 w-4" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {editing && (
        <VendorModal
          vendor={editing === "new" ? null : editing}
          labels={labels}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            load();
          }}
        />
      )}
    </>
  );
}

function VendorModal({ vendor, labels, onClose, onSaved }: { vendor: Vendor | null; labels: Record<string, string>; onClose: () => void; onSaved: () => void }) {
  // only the editable fields: the server refuses extra ones such as id / created_at
  const [v, setV] = useState<VendorInput>(() => {
    if (!vendor) return { ...EMPTY };
    const out = { ...EMPTY } as Record<string, unknown>;
    for (const k of Object.keys(EMPTY)) out[k] = (vendor as unknown as Record<string, unknown>)[k] ?? (EMPTY as unknown as Record<string, unknown>)[k];
    return out as unknown as VendorInput;
  });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (k: keyof VendorInput) => (e: { target: { value: string } }) => setV((p) => ({ ...p, [k]: e.target.value || null }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      if (vendor) await vendorsService.update(vendor.id, v);
      else await vendorsService.create(v);
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  }

  return (
    <Modal
      open
      size="lg"
      title={vendor ? `Edit ${vendor.name}` : "Add vendor"}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="vendor-form" loading={saving}>Save</Button>
        </>
      }
    >
      <form id="vendor-form" onSubmit={submit} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Vendor name *" name="v-name" value={v.name} onChange={(e) => setV((p) => ({ ...p, name: e.target.value }))} required maxLength={160} />
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium text-slate-700">Services</legend>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {Object.entries(labels).map(([k, label]) => (
              <label key={k} className="flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-slate-300"
                  checked={v.services.includes(k)}
                  onChange={(e) =>
                    setV((p) => ({ ...p, services: e.target.checked ? [...p.services, k] : p.services.filter((s) => s !== k) }))
                  }
                />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Contact person" name="v-contact" value={v.contact_person ?? ""} onChange={set("contact_person")} maxLength={120} />
          <Field label="Phone" name="v-phone" type="tel" value={v.phone ?? ""} onChange={set("phone")} maxLength={32} />
          <Field label="Alternate phone" name="v-alt" type="tel" value={v.alt_phone ?? ""} onChange={set("alt_phone")} maxLength={32} />
          <Field label="Email" name="v-email" type="email" value={v.email ?? ""} onChange={set("email")} maxLength={255} />
          <Field label="GSTIN" name="v-gst" value={v.gstin ?? ""} onChange={set("gstin")} maxLength={20} />
          <label className="flex items-center gap-2 self-end pb-2 text-sm text-slate-700">
            <input type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={v.is_active} onChange={(e) => setV((p) => ({ ...p, is_active: e.target.checked }))} />
            Active (shown when assigning work)
          </label>
        </div>
        <TextAreaField label="Address" name="v-address" value={v.address ?? ""} onChange={set("address")} maxLength={2000} />
        <TextAreaField label="Notes" name="v-notes" value={v.notes ?? ""} onChange={set("notes")} maxLength={2000} />
      </form>
    </Modal>
  );
}
