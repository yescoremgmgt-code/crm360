"use client";

import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import { emptyItem, itemsTaxTotals, rupees, type ItemDraft } from "@/components/orders/ProductItems";
import { Button, Field, SelectField } from "@/components/ui";
import { dmService, type DmServices } from "@/services/productList";
import type { TaxMode } from "@/services/orders";

const MANUAL = "__manual__";

/** A new Digital Marketing line: one service, quantity 1, no printing fields. */
export function emptyDigitalItem(): ItemDraft {
  return { ...emptyItem(), quantity: "1", unit: "service" };
}

/**
 * v2.54: the Digital Marketing services of an order (the Boss, Satish and Lalan only) — service, description /
 * period, amount and GST. Nothing about printing. Packages and their default prices come from the Products page.
 */
export function DigitalItems({ items, onChange, errors, taxMode }: {
  items: ItemDraft[]; onChange: (items: ItemDraft[]) => void; errors?: string; taxMode: TaxMode | null;
}) {
  const [svc, setSvc] = useState<DmServices | null>(null);
  const [manual, setManual] = useState<Record<string, boolean>>({});
  useEffect(() => {
    dmService.services().then(setSvc).catch(() => setSvc({ fixed: ["Meta Ads", "Google Ads", "Reel Shoot"], packages: [] }));
  }, []);
  const known = new Set([...(svc?.fixed ?? []), ...(svc?.packages ?? []).map((p) => p.name)]);
  const isManual = (it: ItemDraft) => manual[it.key] || (!!it.product && svc !== null && !known.has(it.product));

  function update(i: number, patch: Partial<ItemDraft>) {
    onChange(items.map((it, j) => (j === i ? { ...it, ...patch, quantity: "1", unit: "service" } : it)));
  }
  function choose(i: number, v: string) {
    const it = items[i];
    if (v === MANUAL) {
      setManual((m) => ({ ...m, [it.key]: true }));
      update(i, { product: "" });
      return;
    }
    setManual((m) => ({ ...m, [it.key]: false }));
    const pkg = svc?.packages.find((p) => p.name === v);
    update(i, { product: v, ...(pkg?.default_price && !it.amount ? { amount: String(Number(pkg.default_price)) } : {}) });
  }

  const options = [
    { value: "", label: "— Choose service —" },
    ...(svc?.fixed ?? []).map((n) => ({ value: n, label: n })),
    ...(svc?.packages ?? []).map((p) => ({
      value: p.name, label: `Package: ${p.name}${p.default_price ? ` (${rupees(p.default_price)})` : ""}`,
    })),
    { value: MANUAL, label: "Manual entry (type the service)" },
  ];
  const totals = itemsTaxTotals(items, taxMode);

  return (
    <div className="space-y-3">
      {items.map((it, i) => {
        const man = isManual(it);
        return (
          <div key={it.key} className="rounded-lg border border-slate-200 p-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-700">Service {i + 1}</span>
              {items.length > 1 && (
                <button type="button" onClick={() => onChange(items.filter((_, j) => j !== i))}
                  className="rounded-md p-1 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Remove service ${i + 1}`}>
                  <Trash2 className="h-4 w-4" />
                </button>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <SelectField label="Service *" name={`dm-svc-${i}`} value={man ? MANUAL : it.product}
                onChange={(v) => choose(i, v)} options={options} />
              {man && (
                <Field label="Service name *" name={`dm-name-${i}`} value={it.product} maxLength={160}
                  onChange={(e) => update(i, { product: e.target.value })} placeholder="e.g. Website maintenance" />
              )}
              <Field label="Description / period" name={`dm-desc-${i}`} value={it.product_details} maxLength={500}
                className={man ? "sm:col-span-2" : ""}
                onChange={(e) => update(i, { product_details: e.target.value })} placeholder="e.g. Meta Ads – January 2027" />
              <div className="grid grid-cols-2 gap-3 sm:col-span-2">
                <Field label="Amount (₹) *" name={`dm-amt-${i}`} type="number" min={0} step="0.01" voice={false}
                  value={it.amount} onChange={(e) => update(i, { amount: e.target.value })} />
                <SelectField label="GST" name={`dm-gst-${i}`} value={it.gst_rate || "18"}
                  onChange={(v) => update(i, { gst_rate: v })}
                  options={[{ value: "18", label: "18%" }, { value: "5", label: "5%" }, { value: "0", label: "0%" }]} />
              </div>
            </div>
          </div>
        );
      })}
      {errors && <p className="text-sm text-red-600">{errors}</p>}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button type="button" variant="secondary" onClick={() => onChange([...items, emptyDigitalItem()])} disabled={items.length >= 30}>
          <Plus className="h-4 w-4" aria-hidden /> Add service
        </Button>
        {totals && (
          <span className="text-sm text-slate-700">
            {rupees(totals.taxable)} + GST {rupees(totals.gst)} = <b>{rupees(totals.total)}</b>
          </span>
        )}
      </div>
    </div>
  );
}
