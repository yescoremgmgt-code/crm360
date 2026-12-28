"use client";

import { Calculator, ChevronDown, ChevronUp, Copy, Plus, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { FileCoverCalculator, type CalcStart } from "@/components/rates/FileCoverCalculator";
import { Button, Field, Modal, SelectField, TextAreaField } from "@/components/ui";
import { BOTH_POCKETS, FILE_OPTIONS, fileOptionLabels, type OrderItem, type TaxMode } from "@/services/orders";
import { productListService } from "@/services/productList";

/** v2.12: the products of a sales order or an estimate — edited as text, sent as numbers. */
export interface ItemDraft {
  key: string;
  product: string;
  product_details: string;
  finished_size: string;
  quantity: string;
  unit: string;
  paper_type: string;
  gsm: string;
  paper_size: string;
  printing_colours: string;
  printing_sides: string;
  lamination: string;
  lamination_sides: string; // v2.65
  finishing: string;
  file_options: string[];
  rate: string;
  amount: string;
  gst_rate: string; // v2.14: "18" or "5" (sales orders)
}

const TEXT_KEYS = [
  "product", "product_details", "finished_size", "unit", "paper_type", "gsm", "paper_size", "printing_colours",
  "printing_sides", "lamination", "lamination_sides", "finishing",
] as const;

/** v2.52.1: fields taken off the form in v2.42 — shown again only when an order still has a value in them. */
const OLD_FIELDS: [("paper_type" | "paper_size" | "finishing"), string][] = [
  ["paper_type", "Paper type"], ["paper_size", "Paper size"], ["finishing", "Other finishing"],
];

/** v2.42: fallback only — the real list is the Boss's Products page (/product-list). */
export const PRODUCTS = [
  "File Cover", "Pamphlets", "Visiting Cards", "Brochure", "Catalogue", "Sticker", "Letterhead", "Envelope",
  "Prescription Pad", "Bill Book",
];

/** File cover options and the rate calculator apply only to file covers. */
export const isFileCover = (product: string) => /^\s*file\s*cover/i.test(product);

let productCache: string[] | null = null;
/** The Boss's product list (active products, in his order). */
export function useProductList(): string[] {
  const [list, setList] = useState<string[]>(productCache ?? PRODUCTS);
  useEffect(() => {
    if (productCache) return;
    productListService.list().then((r) => { productCache = r.map((p) => p.name); setList(productCache); }).catch(() => undefined);
  }, []);
  return list;
}
const UNITS = ["pcs", "sets", "pads", "books", "boxes", "packets", "sheets"];
const LAMINATION = ["", "None", "Gloss", "Matt", "Velvet", "Gloss + Spot UV", "Matt + Spot UV"];
/** v2.65: a lamination type other than "None" needs Single side / Double side. */
export const hasLamination = (v: string | null | undefined) =>
  !!v && !["none", "no", "-", "without lamination"].includes(v.trim().toLowerCase());

let counter = 0;
const newKey = () => `item-${Date.now()}-${counter++}`;

export function emptyItem(): ItemDraft {
  return {
    key: newKey(), product: "", product_details: "", finished_size: "", quantity: "", unit: "pcs", paper_type: "",
    gsm: "", paper_size: "", printing_colours: "", printing_sides: "", lamination: "", lamination_sides: "", finishing: "", file_options: [],
    rate: "", amount: "", gst_rate: "18",
  };
}

export function itemFromApi(it: OrderItem): ItemDraft {
  const d = emptyItem();
  for (const k of TEXT_KEYS) d[k] = it[k] == null ? "" : String(it[k]);
  d.quantity = it.quantity ? String(it.quantity) : "";
  d.file_options = [...(it.file_options ?? [])];
  d.rate = it.rate == null ? "" : String(Number(it.rate));
  d.amount = it.amount == null ? "" : String(Number(it.amount));
  d.gst_rate = it.gst_rate == null ? "18" : String(Number(it.gst_rate));
  // An amount that is simply quantity × rate is shown as worked out, not as typed.
  if (d.rate && d.amount && Math.abs(Number(d.rate) * Number(d.quantity) - Number(d.amount)) < 0.005) d.amount = "";
  return d;
}

const round2 = (n: number) => Math.round(n * 100) / 100;

/** The amount of one product: typed amount, else quantity × rate, else null. */
export function itemAmount(it: ItemDraft): number | null {
  if (it.amount.trim() !== "") return round2(Number(it.amount));
  if (it.rate.trim() !== "" && it.quantity.trim() !== "") return round2(Number(it.rate) * Number(it.quantity));
  return null;
}

/** Total of all products, or null when any product has no amount yet. */
export function itemsTotal(items: ItemDraft[]): number | null {
  let t = 0;
  for (const it of items) {
    const a = itemAmount(it);
    if (a === null) return null;
    t += a;
  }
  return round2(t);
}

/** v2.14: price before tax, GST and total of one product (same rounding as the server and the bill). */
export function itemBreakup(it: ItemDraft, mode: TaxMode | null | undefined): { taxable: number; gst: number; total: number } | null {
  const a = itemAmount(it);
  if (a === null || !mode) return null;
  const r = it.gst_rate === "" ? 18 : Number(it.gst_rate);
  const paise = Math.round(a * 100);
  const taxable = mode === "exclusive" ? paise : Math.round((paise * 100) / (100 + r));
  const gst = Math.round((taxable * r) / 100);
  return { taxable: taxable / 100, gst: gst / 100, total: (taxable + gst) / 100 };
}

/** Totals of all products with GST, or null when any product has no amount yet. */
export function itemsTaxTotals(items: ItemDraft[], mode: TaxMode | null | undefined) {
  let taxable = 0, gst = 0, total = 0;
  const byRate: Record<string, number> = {};
  for (const it of items) {
    const b = itemBreakup(it, mode);
    if (!b) return null;
    taxable += b.taxable; gst += b.gst; total += b.total;
    byRate[it.gst_rate || "18"] = round2((byRate[it.gst_rate || "18"] ?? 0) + b.gst);
  }
  return { taxable: round2(taxable), gst: round2(gst), total: round2(total), byRate };
}

export function itemsPayload(items: ItemDraft[]): OrderItem[] {
  return items.map((it) => {
    const out: Record<string, unknown> = {};
    for (const k of TEXT_KEYS) out[k] = it[k].trim() || null;
    out.unit = it.unit || "pcs";
    out.quantity = it.quantity.trim() ? Number(it.quantity) : null;
    out.file_options = FILE_OPTIONS.map(([k]) => k).filter((k) => it.file_options.includes(k));
    out.rate = it.rate.trim() !== "" ? it.rate.trim() : null;
    const a = itemAmount(it);
    out.amount = a === null ? null : a.toFixed(2);
    out.gst_rate = it.gst_rate === "" ? 18 : Number(it.gst_rate);
    return out as unknown as OrderItem;
  });
}

export const rupees = (n: number | string | null | undefined) =>
  n === null || n === undefined || n === ""
    ? "—"
    : "₹" + Number(n).toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 });

export function ProductItems({
  items,
  onChange,
  showFileOptions = true,
  amountRequired = false,
  errors,
  gst = false,
  taxMode,
  calculator = false,
  hideDetails = false,
}: {
  items: ItemDraft[];
  onChange: (items: ItemDraft[]) => void;
  showFileOptions?: boolean;
  /** Estimates: every product needs a rate or amount. */
  amountRequired?: boolean;
  errors?: string | null;
  /** v2.14: sales orders — GST 5% / 18% per product, worked out with the order's tax mode. */
  gst?: boolean;
  taxMode?: TaxMode | null;
  /** v2.85: sales orders don't ask for "Product details" (an old value still shows, with Remove) */
  hideDetails?: boolean;
  /** v2.15: show the file cover rate calculator on each product */
  calculator?: boolean;
}) {
  const [calcFor, setCalcFor] = useState<number | null>(null);
  const productList = useProductList();
  const update = (i: number, patch: Partial<ItemDraft>) =>
    onChange(items.map((it, j) => (j === i ? { ...it, ...patch } : it)));
  // v2.59: quantity + rate → amount, or quantity + amount → rate; the one typed last is kept
  const last = useRef<Record<string, "rate" | "amount">>({});
  const fmt = (v: number) => String(round2(v));
  const money = (i: number, k: "quantity" | "rate" | "amount", value: string) => {
    const it = items[i];
    const patch: Partial<ItemDraft> = { [k]: value };
    if (k !== "quantity") last.current[it.key] = k;
    const q = Number(k === "quantity" ? value : it.quantity);
    const rate = k === "rate" ? value : it.rate;
    const amount = k === "amount" ? value : it.amount;
    const lead = last.current[it.key] ?? (it.amount.trim() !== "" && it.rate.trim() === "" ? "amount" : "rate");
    if (q > 0) {
      if (lead === "rate" && rate.trim() !== "") patch.amount = fmt(Number(rate) * q);
      else if (lead === "amount" && amount.trim() !== "") patch.rate = fmt(Number(amount) / q);
      else if (k === "rate" && rate.trim() === "") patch.amount = "";
      else if (k === "amount" && amount.trim() === "") patch.rate = "";
    }
    update(i, patch);
  };
  const remove = (i: number) => onChange(items.filter((_, j) => j !== i));
  const move = (i: number, d: -1 | 1) => {
    const next = [...items];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    onChange(next);
  };
  const copy = (i: number) => onChange([...items.slice(0, i + 1), { ...items[i], key: newKey() }, ...items.slice(i + 1)]);
  const total = itemsTotal(items);

  return (
    <div className="space-y-3">
      {errors && <p className="text-sm font-medium text-red-600">{errors}</p>}
      {items.map((it, i) => {
        const name = (k: string) => `items.${i}.${k}`;
        const txt = (k: (typeof TEXT_KEYS)[number] | "quantity" | "rate" | "amount") => ({
          name: name(k),
          value: it[k],
          onChange: (e: { target: { value: string } }) =>
            k === "quantity" || k === "rate" || k === "amount" ? money(i, k, e.target.value)
              : update(i, { [k]: e.target.value } as Partial<ItemDraft>),
        });
        const worked = it.rate.trim() !== "" && it.quantity.trim() !== "" ? round2(Number(it.rate) * Number(it.quantity)) : null;
        return (
          <div key={it.key} className="rounded-xl border border-slate-200 bg-slate-50/60 p-3 sm:p-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-navy-900">
                Product {i + 1}
                {it.product.trim() && <span className="font-normal text-slate-600"> · {it.product.trim()}</span>}
              </h3>
              <div className="flex items-center gap-1">
                {i > 0 && <IconBtn label="Move up" onClick={() => move(i, -1)}><ChevronUp className="h-4 w-4" /></IconBtn>}
                {i < items.length - 1 && <IconBtn label="Move down" onClick={() => move(i, 1)}><ChevronDown className="h-4 w-4" /></IconBtn>}
                {calculator && isFileCover(it.product) && (
                  <button type="button" onClick={() => setCalcFor(i)}
                    className="mr-1 inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-navy-700 ring-1 ring-navy-200 hover:bg-navy-50">
                    <Calculator className="h-3.5 w-3.5" aria-hidden /><span className="hidden sm:inline">Rate calculator</span><span className="sm:hidden">Rate</span>
                  </button>
                )}
                <IconBtn label="Copy this product" onClick={() => copy(i)}><Copy className="h-4 w-4" /></IconBtn>
                {items.length > 1 && (
                  <IconBtn label="Remove this product" onClick={() => remove(i)} danger><Trash2 className="h-4 w-4" /></IconBtn>
                )}
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <SelectField label="Product *" name={name("product")} value={it.product}
                onChange={(v) => update(i, { product: v, ...(isFileCover(v) ? {} : { file_options: [] }) })}
                options={[
                  { value: "", label: "— Choose product —" },
                  ...productList.map((p) => ({ value: p, label: p })),
                  // an old order keeps its own product name even if it isn't in the list any more
                  ...(it.product && !productList.includes(it.product) ? [{ value: it.product, label: it.product }] : []),
                ]} />
              <div className="grid grid-cols-[1fr_auto] gap-3">
                <Field label="Quantity *" type="number" min={1} {...txt("quantity")} required />
                <div className="w-28">
                  <SelectField label="Unit" name={name("unit")} value={it.unit} onChange={(v) => update(i, { unit: v })}
                    options={UNITS.map((u) => ({ value: u, label: u }))} />
                </div>
              </div>
              {!hideDetails ? (
                <TextAreaField label="Description" {...txt("product_details")} rows={3} placeholder="Anything about this product — design notes, finishing, special instructions" maxLength={5000} className="sm:col-span-2" />
              ) : it.product_details.trim() !== "" && (
                <div className="flex items-end gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 sm:col-span-2">
                  <div className="min-w-0 flex-1"><TextAreaField label="Product details (old field — printed on the PDF)" {...txt("product_details")} rows={2} maxLength={5000} /></div>
                  <button type="button" onClick={() => update(i, { product_details: "" })}
                    className="mb-0.5 inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-2 text-xs font-medium text-red-700 ring-1 ring-red-200 hover:bg-red-50"
                    aria-label="Remove product details">
                    <X className="h-3.5 w-3.5" aria-hidden /> Remove
                  </button>
                </div>
              )}
              {/* v2.42: paper type, paper size and other finishing removed from the form (old values are kept).
                  v2.52.1: an old value still prints on the PDF, so it shows here — editable, with ✕ to remove it */}
              {OLD_FIELDS.some(([k]) => it[k].trim() !== "") && (
                <div className="space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 sm:col-span-2">
                  <p className="text-xs text-amber-800">Old field{OLD_FIELDS.filter(([k]) => it[k].trim() !== "").length > 1 ? "s" : ""} — printed on the PDF. Remove if not needed.</p>
                  {OLD_FIELDS.filter(([k]) => it[k].trim() !== "").map(([k, label]) => (
                    <div key={k} className="flex items-end gap-2">
                      <div className="min-w-0 flex-1"><Field label={`${label} (old field)`} {...txt(k)} maxLength={k === "finishing" ? 500 : 80} /></div>
                      <button type="button" onClick={() => update(i, { [k]: "" } as Partial<ItemDraft>)}
                        className="mb-0.5 inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-2 text-xs font-medium text-red-700 ring-1 ring-red-200 hover:bg-red-50"
                        aria-label={`Remove ${label}`}>
                        <X className="h-3.5 w-3.5" aria-hidden /> Remove
                      </button>
                    </div>
                  ))}
                </div>
              )}
              <div className="grid grid-cols-2 gap-3">
                <Field label="Size" placeholder="e.g. 9 × 12 in" {...txt("finished_size")} maxLength={80} />
                <Field label="GSM" {...txt("gsm")} maxLength={20} />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Printing colours" placeholder="e.g. 4 colour" {...txt("printing_colours")} maxLength={40} />
                <SelectField label="Printing sides" name={name("printing_sides")} value={it.printing_sides}
                  onChange={(v) => update(i, { printing_sides: v })}
                  options={[{ value: "", label: "—" }, { value: "Single side", label: "Single side" }, { value: "Both sides", label: "Both sides" }]} />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <SelectField label="Lamination" name={name("lamination")} value={it.lamination}
                  onChange={(v) => update(i, { lamination: v, lamination_sides: hasLamination(v) ? it.lamination_sides : "" })}
                  options={LAMINATION.map((v) => ({ value: v, label: v || "—" }))} />
                {hasLamination(it.lamination) && (
                  <SelectField label="Lamination sides *" name={name("lamination_sides")} value={it.lamination_sides}
                    onChange={(v) => update(i, { lamination_sides: v })}
                    options={[{ value: "", label: "Choose…" }, { value: "Single side", label: "Single side" },
                      { value: "Double side", label: "Double side" }]} />
                )}
              </div>
              {showFileOptions && isFileCover(it.product) && (
                <fieldset className="sm:col-span-2">
                  <legend className="mb-1.5 text-sm font-medium text-slate-700">File cover options</legend>
                  <div className="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-3">
                    {/* v2.85: "Both" ticks / unticks left and right together; it shows ticked when both are */}
                    {BOTH_POCKETS.map(([l, r, label]) => {
                      const on = it.file_options.includes(l) && it.file_options.includes(r);
                      return (
                        <label key={label} className="flex items-center gap-2 text-sm font-medium text-slate-800">
                          <input type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={on}
                            onChange={(e) => update(i, {
                              file_options: e.target.checked
                                ? [...it.file_options.filter((x) => x !== l && x !== r), l, r]
                                : it.file_options.filter((x) => x !== l && x !== r),
                            })} />
                          {label}
                        </label>
                      );
                    })}
                    {FILE_OPTIONS.map(([key, label]) => (
                      <label key={key} className="flex items-center gap-2 text-sm text-slate-700">
                        <input
                          type="checkbox"
                          className="h-4 w-4 rounded border-slate-300"
                          checked={it.file_options.includes(key)}
                          onChange={(e) =>
                            update(i, {
                              file_options: e.target.checked
                                ? [...it.file_options, key]
                                : it.file_options.filter((x) => x !== key),
                            })
                          }
                        />
                        {label}
                      </label>
                    ))}
                  </div>
                </fieldset>
              )}
              <div className={`grid gap-3 sm:col-span-2 ${gst ? "grid-cols-3" : "grid-cols-2"}`}>
                {gst && (
                  <SelectField label="GST *" name={name("gst_rate")} value={it.gst_rate === "" ? "18" : it.gst_rate}
                    onChange={(v) => update(i, { gst_rate: v })}
                    options={[{ value: "18", label: "18%" }, { value: "5", label: "5%" }, { value: "0", label: "0% (no GST)" }]} />
                )}
                <Field label={`Rate (₹)${amountRequired ? " *" : ""}`} type="number" min={0} step="0.01" voice={false} {...txt("rate")} />
                <Field
                  label="Amount (₹)"
                  type="number"
                  min={0}
                  step="0.01"
                  voice={false}
                  {...txt("amount")}
                  placeholder={worked !== null ? String(worked) : ""}
                  hint={worked !== null && it.amount.trim() === "" ? "Qty × rate" : "Or type the amount — the rate is worked out"}
                />
              </div>
              {gst && (() => {
                const b = itemBreakup(it, taxMode);
                if (!b) return null;
                return (
                  <p className="rounded-lg bg-white px-3 py-2 text-sm text-slate-700 ring-1 ring-slate-200 sm:col-span-2">
                    {rupees(b.taxable)} + GST {it.gst_rate}% {rupees(b.gst)} = <b>{rupees(b.total)}</b>
                    <span className="text-slate-400"> ({taxMode === "inclusive" ? "price includes GST" : "GST added on top"})</span>
                  </p>
                );
              })()}
            </div>
          </div>
        );
      })}
      {calcFor !== null && items[calcFor] && (
        <Modal open title={`Rate calculator — product ${calcFor + 1}`} onClose={() => setCalcFor(null)}>
          <p className="mb-3 text-sm text-slate-600">
            File covers. The rate is <b>before GST</b>
            {gst && taxMode === "inclusive" ? " — this order is set to Inclusive of tax; switch it to Exclusive of tax so GST is added on top." : "."}
          </p>
          <FileCoverCalculator start={calcStart(items[calcFor])} useLabel="Use this rate for the product"
            onUse={(r) => {
              const i = calcFor;
              last.current[items[i].key] = "rate"; // v2.59
              update(i, {
                product: items[i].product.trim() || "File cover",
                quantity: String(r.quantity),
                rate: String(Number(r.rate)),
                amount: "",
                lamination: r.lamination === "gloss" ? "Gloss" : "Matt",
                printing_sides: r.sides === "single" ? "Single side" : "Both sides",
              });
              setCalcFor(null);
            }} />
        </Modal>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button type="button" variant="secondary" onClick={() => onChange([...items, emptyItem()])} disabled={items.length >= 30}>
          <Plus className="mr-1 h-4 w-4" aria-hidden /> Add product
        </Button>
        {gst && taxMode && itemsTaxTotals(items, taxMode) ? (() => {
          const t = itemsTaxTotals(items, taxMode)!;
          return (
            <div className="min-w-[14rem] text-sm text-slate-700">
              <div className="flex justify-between gap-6"><span>Before GST</span><span className="tabular-nums">{rupees(t.taxable)}</span></div>
              {Object.entries(t.byRate).sort().map(([r, g]) => (
                <div key={r} className="flex justify-between gap-6"><span>GST @ {r}%</span><span className="tabular-nums">{rupees(g)}</span></div>
              ))}
              <div className="flex justify-between gap-6 border-t border-slate-200 pt-0.5 font-semibold text-slate-900">
                <span>Total ({items.length} product{items.length === 1 ? "" : "s"})</span><span className="tabular-nums">{rupees(t.total)}</span>
              </div>
            </div>
          );
        })() : items.length > 1 || total !== null ? (
          <p className="text-sm text-slate-700">
            {items.length} product{items.length === 1 ? "" : "s"} · Total{" "}
            <b>{total === null ? "— (enter every product's rate or amount)" : rupees(total)}</b>
            {gst && !taxMode && total !== null && <span className="block text-xs text-amber-700">Choose inclusive or exclusive of tax above to see GST.</span>}
          </p>
        ) : null}
      </div>
    </div>
  );
}

/** Start the calculator from what the product already says. */
function calcStart(it: ItemDraft): CalcStart {
  const lam = it.lamination.toLowerCase();
  const pocket = it.file_options.some((k) => k.includes("pocket"));
  const clip = it.file_options.includes("clip");
  return {
    quantity: it.quantity,
    lamination: lam.startsWith("gloss") ? "gloss" : lam.startsWith("matt") ? "matt" : null,
    sides: it.printing_sides === "Single side" ? "single" : it.printing_sides === "Both sides" ? "both" : null,
    fitting: pocket && clip ? "pocket_clip" : pocket ? "pocket" : clip ? "clip" : null,
  };
}

function IconBtn({ label, onClick, danger, children }: { label: string; onClick: () => void; danger?: boolean; children: ReactNode }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      onClick={onClick}
      className={`rounded-md p-1.5 ${danger ? "text-red-600 hover:bg-red-50" : "text-slate-500 hover:bg-slate-200"}`}
    >
      {children}
    </button>
  );
}

/** Read-only list of products (order page and estimate page). */
export function ProductList({ items, showMoney = true }: { items: OrderItem[]; showMoney?: boolean }) {
  return (
    <div className="divide-y divide-slate-100 rounded-xl border border-slate-200">
      {items.map((it, i) => {
        const files = fileOptionLabels(it.file_options).join(", "); // v2.85: "Both pocket"
        // v2.65: each detail on its own labelled line
        const printing = [it.printing_colours, it.printing_sides].filter(Boolean).join(", ");
        const lam = it.lamination && hasLamination(it.lamination)
          ? [it.lamination, it.lamination_sides].filter(Boolean).join(", ")
          : it.lamination === "None" ? "None" : null;
        const points: [string, string | null | undefined][] = [
          ["Size", it.finished_size], ["Paper", it.paper_type], ["GSM", it.gsm], ["Paper size", it.paper_size],
          ["Printing", printing || null], ["Lamination", lam], ["File cover", files || null], ["Finishing", it.finishing],
        ];
        return (
          <div key={i} className="flex flex-wrap items-start justify-between gap-3 p-3">
            <div className="min-w-0 flex-1">
              <p className="font-medium text-slate-900">
                <span className="text-slate-400">{i + 1}.</span> {it.product}{" "}
                <span className="font-normal text-slate-600">× {Number(it.quantity).toLocaleString("en-IN")} {it.unit}</span>
              </p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-slate-600 marker:text-slate-400">
                {points.filter(([, v]) => v).map(([k, v]) => (
                  <li key={k}><span className="font-medium text-slate-700">{k}:</span> {v}</li>
                ))}
                {it.product_details && (
                  <li className="whitespace-pre-line"><span className="font-medium text-slate-700">Details:</span> {it.product_details}</li>
                )}
              </ul>
            </div>
            {showMoney && (it.rate != null || it.amount != null) && (
              <div className="text-right text-sm">
                {it.rate != null && <p className="text-slate-500">@ {rupees(it.rate)}</p>}
                {it.line_total != null ? (
                  <>
                    <p className="text-xs text-slate-500">{rupees(it.taxable)} + GST {Number(it.gst_rate)}% {rupees(it.gst)}</p>
                    <p className="font-semibold text-slate-900">{rupees(it.line_total)}</p>
                  </>
                ) : (
                  it.amount != null && <p className="font-semibold text-slate-900">{rupees(it.amount)}</p>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
