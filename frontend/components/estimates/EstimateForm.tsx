"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";

import { emptyItem, itemBreakup, itemFromApi, itemsPayload, itemsTotal, ProductItems, rupees, type ItemDraft } from "@/components/orders/ProductItems";
import { Alert, Button, Card, Field, SelectField, Spinner, TextAreaField, cx } from "@/components/ui";
import type { TaxMode } from "@/services/orders";
import { ApiError, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { estimatesService, type Estimate, type EstimateMeta } from "@/services/estimates";

const CUSTOMER = ["customer_name", "customer_company", "customer_phone", "customer_email", "address", "city", "state"] as const;
type Customer = Record<(typeof CUSTOMER)[number], string>;

function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() + days);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** v2.55: the estimate's totals with GST — the discount comes off before GST, shared over the products. */
function gstTotals(items: ItemDraft[], mode: TaxMode | null, discount: number) {
  if (!mode) return null;
  const pre = items.map((it) => itemBreakup(it, mode));
  if (pre.some((b) => b === null)) return null;
  const sub = Math.round(pre.reduce((s, b) => s + b!.taxable, 0) * 100);
  const disc = Math.round(discount * 100);
  let left = disc, taxable = 0, gst = 0;
  pre.forEach((b, n) => {
    const t = Math.round(b!.taxable * 100);
    const share = n === pre.length - 1 ? left : sub ? Math.round((disc * t) / sub) : 0;
    if (n !== pre.length - 1) left -= share;
    const tx = t - share;
    const r = items[n].gst_rate === "" ? 18 : Number(items[n].gst_rate);
    taxable += tx;
    gst += Math.round((tx * r) / 100);
  });
  return { subtotal: sub / 100, taxable: taxable / 100, gst: gst / 100, total: (taxable + gst) / 100, over: disc > sub };
}

function daysBetween(a: string, b: string): number {
  return Math.round((new Date(`${b}T00:00:00`).getTime() - new Date(`${a}T00:00:00`).getTime()) / 86_400_000);
}

export function EstimateForm({ base, estimate }: { base: string; estimate?: Estimate }) {
  const router = useRouter();
  const [meta, setMeta] = useState<EstimateMeta | null>(null);
  const [c, setC] = useState<Customer>(() => {
    const out = {} as Customer;
    for (const k of CUSTOMER) out[k] = estimate ? String(estimate[k] ?? "") : "";
    return out;
  });
  const [items, setItems] = useState<ItemDraft[]>(() => (estimate?.items.length ? estimate.items.map(itemFromApi) : [emptyItem()]));
  const [date, setDate] = useState(estimate?.estimate_date ?? "");
  const [days, setDays] = useState(estimate ? String(daysBetween(estimate.estimate_date, estimate.valid_until)) : "10");
  const [discount, setDiscount] = useState(estimate && Number(estimate.discount) > 0 ? String(Number(estimate.discount)) : "");
  const [taxMode, setTaxMode] = useState<TaxMode | null>(estimate ? (estimate.tax_mode ?? null) : null); // v2.55
  const [gstin, setGstin] = useState(estimate?.gstin ?? "");
  const legacy = !!estimate && !estimate.tax_mode; // an older estimate without GST
  const [terms, setTerms] = useState(estimate?.terms ?? "");
  const [notes, setNotes] = useState(estimate?.notes ?? "");
  const [sp, setSp] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [itemsError, setItemsError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    estimatesService.meta().then((m) => {
      setMeta(m);
      if (!estimate) {
        setDate(m.estimate_date);
        setDays(String(m.valid_days));
        setTerms(m.terms ?? "");
      }
    }).catch((e) => setError(errorMessage(e)));
  }, [estimate]);

  const subtotal = itemsTotal(items);
  const disc = Number(discount || 0);
  const g = gstTotals(items, taxMode, disc);
  const validUntil = date && Number(days) > 0 ? addDays(date, Number(days)) : "";

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setItemsError(null);
    if (subtotal === null) {
      setItemsError("Enter the rate (or amount) for every product.");
      return;
    }
    if (!taxMode && !legacy) {
      setError("Choose 'Inclusive of tax' or 'Exclusive of tax' in the Product section.");
      return;
    }
    if (!validUntil) {
      setError("Enter how many days the estimate is valid.");
      return;
    }
    setSaving(true);
    try {
      const body = {
        ...Object.fromEntries(CUSTOMER.map((k) => [k, c[k].trim() || null])),
        estimate_date: date || null,
        valid_until: validUntil,
        discount: discount.trim() ? Number(discount).toFixed(2) : "0",
        tax_mode: taxMode, gstin: gstin.trim() || null, // v2.55
        terms: terms.trim() || null,
        notes: notes.trim() || null,
        items: itemsPayload(items),
        ...(!estimate && sp ? { salesperson_id: Number(sp) } : {}),
      };
      const saved = estimate ? await estimatesService.update(estimate.id, body) : await estimatesService.create(body);
      router.push(`${base}/estimates/${saved.id}`);
    } catch (err) {
      if (err instanceof ApiError && err.fields?.some((f) => f.field?.startsWith("items"))) {
        setItemsError(errorMessage(err));
      }
      setError(errorMessage(err));
      setSaving(false);
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  if (!meta) return error ? <Alert>{error}</Alert> : <Spinner />;
  if (!estimate && !meta.can_create) return <Alert>Only salespeople and management can make estimates.</Alert>;

  const field = (k: (typeof CUSTOMER)[number]) => ({
    name: `est-${k}`,
    value: c[k],
    onChange: (e: { target: { value: string } }) => setC((p) => ({ ...p, [k]: e.target.value })),
  });

  return (
    <form onSubmit={save} className="space-y-3 sm:space-y-5">
      {error && <Alert>{error}</Alert>}

      <Section title="Party">
        <div className="grid gap-3 sm:grid-cols-2 sm:gap-4">
          {/* v2.42: one "Party name" (saved as the customer name) */}
          <Field label="Party name *" {...field("customer_name")} maxLength={160} required />
          <Field label="Phone *" type="tel" {...field("customer_phone")} maxLength={32} required />
          <TextAreaField label="Address" {...field("address")} rows={2} maxLength={2000} className="sm:col-span-2" />
          <div className="grid grid-cols-2 gap-3 sm:col-span-2">
            <Field label="City" {...field("city")} maxLength={80} />
            <Field label="State" {...field("state")} maxLength={80} hint="Punjab → CGST + SGST; other states → IGST" />
          </div>
          <Field label="GSTIN (optional)" name="est-gstin" value={gstin} maxLength={15} voice={false}
            onChange={(e) => setGstin(e.target.value.toUpperCase())} placeholder="e.g. 03ABCDE1234F1Z5" className="sm:col-span-2" />
          <details className="sm:col-span-2" open={!!c.customer_email}>
            <summary className="cursor-pointer select-none text-sm font-medium text-navy-700">More details (email)</summary>
            <div className="mt-3"><Field label="Email" type="email" {...field("customer_email")} maxLength={255} /></div>
          </details>
        </div>
      </Section>

      <Section title={items.length > 1 ? `Products (${items.length})` : "Product"}>
        <fieldset className="mb-4">
          <legend className="mb-1.5 text-sm font-medium text-slate-700">GST on these prices {legacy ? "(optional for this older estimate)" : "*"}</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {([
              ["inclusive", "Inclusive of tax", "The price already includes GST. ₹10,000 = ₹8,474.58 + ₹1,525.42 GST (18%)."],
              ["exclusive", "Exclusive of tax", "GST is added on top. ₹10,000 + 18% GST = ₹11,800."],
            ] as [TaxMode, string, string][]).map(([v, label, hint]) => (
              <label key={v} className={cx("flex cursor-pointer gap-2 rounded-lg border p-3 text-sm",
                taxMode === v ? "border-navy-700 bg-navy-50/40 ring-1 ring-navy-100" : "border-slate-300")}>
                <input type="radio" name="est_tax_mode" className="mt-0.5" checked={taxMode === v} onChange={() => setTaxMode(v)} />
                <span><b className="text-slate-900">{label}</b><span className="block text-xs text-slate-500">{hint}</span></span>
              </label>
            ))}
          </div>
        </fieldset>
        <ProductItems items={items} onChange={setItems} amountRequired errors={itemsError} calculator gst taxMode={taxMode} />
      </Section>

      <Section title="Price & validity">
        <div className="grid gap-3 sm:grid-cols-3 sm:gap-4">
          <Field label="Estimate date" name="est-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
          <Field label="Valid for (days)" name="est-days" type="number" min={1} max={365} voice={false} value={days}
            onChange={(e) => setDays(e.target.value)} hint={validUntil ? `Valid until ${formatDate(validUntil)}` : undefined} required />
          <Field label={taxMode ? "Discount (₹, before GST)" : "Discount (₹)"} name="est-discount" type="number" min={0} step="0.01" voice={false} value={discount}
            onChange={(e) => setDiscount(e.target.value)} />
        </div>
        {taxMode ? (
          <div className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
            <div className="flex justify-between"><span>Subtotal (before GST)</span><span className="tabular-nums">{g ? rupees(g.subtotal) : "—"}</span></div>
            {disc > 0 && <div className="flex justify-between"><span>Discount</span><span className="tabular-nums">- {rupees(disc)}</span></div>}
            {disc > 0 && <div className="flex justify-between"><span>Taxable value</span><span className="tabular-nums">{g ? rupees(g.taxable) : "—"}</span></div>}
            <div className="flex justify-between"><span>GST</span><span className="tabular-nums">{g ? rupees(g.gst) : "—"}</span></div>
            <div className="mt-1 flex justify-between border-t border-slate-200 pt-1 text-base font-semibold text-slate-900">
              <span>Total</span><span className="tabular-nums">{g ? rupees(g.total) : "—"}</span>
            </div>
            {g?.over && <p className="mt-1 text-xs text-red-600">The discount is more than the subtotal before GST.</p>}
            <p className="mt-1 text-xs text-slate-500">The PDF shows CGST + SGST for Punjab clients and IGST for other states.</p>
          </div>
        ) : (
        <div className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
          <div className="flex justify-between"><span>Subtotal</span><span className="tabular-nums">{subtotal === null ? "—" : rupees(subtotal)}</span></div>
          {disc > 0 && <div className="flex justify-between"><span>Discount</span><span className="tabular-nums">- {rupees(disc)}</span></div>}
          <div className="mt-1 flex justify-between border-t border-slate-200 pt-1 text-base font-semibold text-slate-900">
            <span>Total</span><span className="tabular-nums">{subtotal === null ? "—" : rupees(Math.max(0, subtotal - disc))}</span>
          </div>
          <p className="mt-1 text-xs text-slate-500">{legacy ? "This older estimate has no GST. Choose inclusive or exclusive above to add GST." : "Choose inclusive or exclusive of tax above."}</p>
        </div>
        )}
      </Section>

      <Section title="Terms & notes">
        <div className="grid gap-4">
          <TextAreaField label="Terms & conditions" name="est-terms" value={terms} onChange={(e) => setTerms(e.target.value)}
            rows={5} maxLength={4000} hint="Printed on the estimate PDF." />
          <TextAreaField label="Notes for the customer" name="est-notes" value={notes} onChange={(e) => setNotes(e.target.value)}
            rows={2} maxLength={2000} placeholder="e.g. Design charges included" />
        </div>
      </Section>

      {!estimate && meta.sees_all && meta.salespeople.length > 0 && (
        <Section title="Salesperson">
          <SelectField label="Estimate belongs to" name="est-sp" value={sp} onChange={setSp}
            options={[{ value: "", label: "Me" }, ...meta.salespeople.map((p) => ({ value: String(p.id), label: p.full_name }))]} />
        </Section>
      )}

      <div className="sticky bottom-0 -mx-4 flex flex-wrap justify-end gap-2 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur sm:mx-0 sm:rounded-xl sm:border">
        <Button type="button" variant="ghost" onClick={() => router.back()}>Cancel</Button>
        <Button type="submit" loading={saving}>{estimate ? "Save changes" : "Save estimate"}</Button>
      </div>
    </form>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card className="p-3 sm:p-5">
      <h2 className="mb-3 text-base font-semibold text-slate-900 sm:mb-4">{title}</h2>
      {children}
    </Card>
  );
}
