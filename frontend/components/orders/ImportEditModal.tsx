"use client";

import { ChevronLeft, ChevronRight, ExternalLink, Plus, Trash2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { Alert, Button, Modal, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

/** v2.20: correct one old sale order before it is imported, with the original PDF beside the form. */
export interface DraftItem {
  product: string | null; quantity: number | string | null; unit: string | null; finished_size: string | null;
  paper_type: string | null; gsm: string | null; printing_colours: string | null; printing_sides: string | null;
  lamination: string | null; lamination_sides?: string | null; // v2.72
  file_options: string[] | null; rate: string | null; amount: string | null; product_details: string | null;
}
export interface Draft {
  old_order_no: string | null; old_order_date: string | null;
  customer_name: string | null; customer_company: string | null; customer_phone: string | null;
  billing_address: string | null; shipping_address: string | null; city: string | null; state: string | null;
  pincode: string | null; gstin: string | null; delivery_mode: string | null; special_instructions: string | null;
  amount_total: string | null; advance: string | null; items: DraftItem[];
}
export interface CheckOut {
  old_order_no: string; old_order_date: string | null; customer_name: string; customer_phone: string | null;
  product: string | null; quantity: number | null; unit: string | null; items: number;
  amount_total: string | null; advance: string | null;
}

const EMPTY_ITEM: DraftItem = {
  product: "", quantity: "", unit: "pcs", finished_size: "", paper_type: "", gsm: "", printing_colours: "", printing_sides: "",
  lamination: "", lamination_sides: "", file_options: [], rate: "", amount: "", product_details: null,
};
const LAM_SIDES = ["Single side", "Double side"];
/** Same rule as the sales order form: any lamination other than none needs single / double side. */
const hasLam = (v: string | null | undefined) => !!v && !["none", "no", "-", "without lamination"].includes(v.trim().toLowerCase());
const SIDES = ["", "Single side", "Both sides"];
const LAMINATION = ["", "None", "Gloss", "Matt", "Velvet", "Gloss + Spot UV", "Matt + Spot UV"];
const FILE_OPTIONS: [string, string][] = [
  ["left_pocket", "Left pocket"], ["right_pocket", "Right pocket"], ["clip", "Clip"], ["spine", "Spine"],
  ["left_attach_pocket", "Left attach pocket"], ["right_attach_pocket", "Right attach pocket"],
];
const inp = "w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm";

function L({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <label className={cx("block", className)}>
      <span className="mb-0.5 block text-xs font-medium text-slate-600">{label}</span>
      {children}
    </label>
  );
}

export function ImportEditModal({ token, index, filename, draft, otherNos, salesperson, people, onSalesperson, onClose, onSaved }: {
  token: string; index: number; filename: string; draft: Draft; otherNos: string[];
  salesperson: number | null; people: { id: number; name: string }[]; onSalesperson: (id: number) => void;
  onClose: () => void; onSaved: (d: Draft, summary: CheckOut) => void;
}) {
  const [d, setD] = useState<Draft>(() => ({ ...draft, items: draft.items.map((it) => ({ ...EMPTY_ITEM, ...it })) }));
  const [page, setPage] = useState(0);
  const [pages, setPages] = useState(1);
  const [imgError, setImgError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileUrl = `/api/orders/import/${token}/${index}/file`;

  const [img, setImg] = useState<string | null>(null);
  useEffect(() => {
    let url: string | null = null;
    let live = true;
    setImgError(false);
    setImg(null);
    fetch(`${fileUrl}?image=true&page=${page}`, { credentials: "include" })
      .then(async (r) => {
        if (!r.ok) throw new Error("no image");
        const n = Number(r.headers.get("X-Page-Count") || 1);
        const blob = await r.blob();
        if (!live) return;
        url = URL.createObjectURL(blob);
        setPages(Math.max(1, n));
        setImg(url);
      })
      .catch(() => live && setImgError(true));
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [fileUrl, page]);

  const set = (k: keyof Draft) => (v: string) => setD((p) => ({ ...p, [k]: v }));
  const setItem = (i: number, k: keyof DraftItem, v: unknown) =>
    setD((p) => ({ ...p, items: p.items.map((it, n) => (n === i ? { ...it, [k]: v } : it)) }));
  const itemsSum = d.items.reduce((a, it) => a + (Number(it.amount) || 0), 0);

  async function save() {
    setError(null);
    if (!salesperson) { setError("Choose the salesperson."); return; }
    setBusy(true);
    try {
      const values = {
        ...d,
        items: d.items.map((it) => ({ ...it, quantity: it.quantity === "" || it.quantity === null ? null : Number(it.quantity) })),
      };
      const out = await api<CheckOut>("/orders/import/check", { method: "POST", body: { token, index, values, other_nos: otherNos } });
      onSaved(values as Draft, out);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const t = (k: keyof Draft, label: string, extra?: { className?: string; type?: string; area?: boolean }) => (
    <L label={label} className={extra?.className}>
      {extra?.area ? (
        <textarea rows={2} className={inp} value={(d[k] as string) ?? ""} onChange={(e) => set(k)(e.target.value)} />
      ) : (
        <input type={extra?.type ?? "text"} className={inp} value={(d[k] as string) ?? ""} onChange={(e) => set(k)(e.target.value)} />
      )}
    </L>
  );

  return (
    <Modal open size="xl" title={`Correct before import — ${filename}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={() => void save()}>Save corrections</Button></>}>
      <div className="grid gap-4 lg:grid-cols-[1fr_1.1fr]">
        {/* the original PDF */}
        <div className="order-2 lg:order-1">
          <div className="mb-2 flex items-center gap-2 text-sm">
            <span className="font-medium text-slate-700">Original PDF</span>
            {pages > 1 && (
              <span className="flex items-center gap-1">
                <button type="button" disabled={page === 0} onClick={() => setPage((p) => p - 1)} className="rounded p-0.5 disabled:opacity-30" aria-label="Previous page"><ChevronLeft className="h-4 w-4" /></button>
                page {page + 1} of {pages}
                <button type="button" disabled={page >= pages - 1} onClick={() => setPage((p) => p + 1)} className="rounded p-0.5 disabled:opacity-30" aria-label="Next page"><ChevronRight className="h-4 w-4" /></button>
              </span>
            )}
            <a href={fileUrl} target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-1 text-navy-700 underline">
              Open PDF <ExternalLink className="h-3.5 w-3.5" aria-hidden />
            </a>
          </div>
          <div className="max-h-[70vh] overflow-auto rounded-lg border border-slate-200 bg-slate-50">
            {imgError ? (
              <p className="p-6 text-center text-sm text-slate-500">This PDF can&apos;t be shown here. Use &quot;Open PDF&quot;.</p>
            ) : !img ? (
              <p className="p-6 text-center text-sm text-slate-500">Loading the PDF…</p>
            ) : (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={img} alt={`Page ${page + 1} of ${filename}`} className="w-full" />
            )}
          </div>
        </div>

        {/* the form */}
        <div className="order-1 space-y-4 lg:order-2">
          {error && <Alert>{error}</Alert>}
          <div className="grid gap-3 sm:grid-cols-3">
            {t("old_order_no", "Old order no.")}
            {t("old_order_date", "Old order date", { type: "date" })}
            <L label="Salesperson">
              <select className={cx(inp, "bg-white", !salesperson && "border-amber-400 bg-amber-50")} value={salesperson ?? ""}
                onChange={(e) => onSalesperson(Number(e.target.value))}>
                <option value="">Choose…</option>
                {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </L>
          </div>

          <fieldset className="space-y-3">
            <legend className="mb-1 text-sm font-semibold text-slate-800">Customer</legend>
            <div className="grid gap-3 sm:grid-cols-2">
              {t("customer_name", "Name")}
              {t("customer_phone", "Phone")}
              {t("customer_company", "Company / clinic")}
              {t("gstin", "GSTIN")}
              {t("billing_address", "Billing address", { area: true })}
              {t("shipping_address", "Shipping address", { area: true })}
              {t("city", "City")}
              {t("state", "State")}
              {t("pincode", "Pincode")}
              {t("delivery_mode", "Delivery mode")}
            </div>
          </fieldset>

          <fieldset>
            <legend className="mb-2 text-sm font-semibold text-slate-800">Products</legend>
            <div className="space-y-3">
              {d.items.map((it, i) => (
                <div key={i} className="rounded-lg border border-slate-200 p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-500">Product {i + 1}</span>
                    {d.items.length > 1 && (
                      <button type="button" onClick={() => setD((p) => ({ ...p, items: p.items.filter((_, n) => n !== i) }))}
                        className="rounded p-1 text-red-500 hover:bg-red-50" aria-label={`Remove product ${i + 1}`}><Trash2 className="h-4 w-4" /></button>
                    )}
                  </div>
                  <div className="grid gap-2 sm:grid-cols-4">
                    <L label="Product" className="sm:col-span-2"><input className={inp} value={it.product ?? ""} onChange={(e) => setItem(i, "product", e.target.value)} /></L>
                    <L label="Quantity"><input type="number" min={1} className={inp} value={it.quantity ?? ""} onChange={(e) => setItem(i, "quantity", e.target.value)} /></L>
                    <L label="Unit"><input className={inp} value={it.unit ?? ""} onChange={(e) => setItem(i, "unit", e.target.value)} /></L>
                    <L label="Size"><input className={inp} value={it.finished_size ?? ""} onChange={(e) => setItem(i, "finished_size", e.target.value)} /></L>
                    <L label="Paper"><input className={inp} value={it.paper_type ?? ""} onChange={(e) => setItem(i, "paper_type", e.target.value)} /></L>
                    <L label="GSM"><input className={inp} value={it.gsm ?? ""} onChange={(e) => setItem(i, "gsm", e.target.value)} /></L>
                    <L label="Colours"><input className={inp} value={it.printing_colours ?? ""} onChange={(e) => setItem(i, "printing_colours", e.target.value)} /></L>
                    <L label="Sides">
                      <select className={cx(inp, "bg-white")} value={it.printing_sides ?? ""} onChange={(e) => setItem(i, "printing_sides", e.target.value)}>
                        {SIDES.map((s) => <option key={s} value={s}>{s || "—"}</option>)}
                      </select>
                    </L>
                    <L label="Lamination">
                      <select className={cx(inp, "bg-white")} value={it.lamination ?? ""} onChange={(e) => setItem(i, "lamination", e.target.value)}>
                        {(LAMINATION.includes(it.lamination ?? "") ? LAMINATION : [...LAMINATION, it.lamination ?? ""]).map((s) => <option key={s} value={s}>{s || "—"}</option>)}
                      </select>
                    </L>
                    {hasLam(it.lamination) && (
                      <L label="Lamination sides *">
                        <select className={cx(inp, "bg-white", !it.lamination_sides && "border-amber-400")} value={it.lamination_sides ?? ""}
                          onChange={(e) => setItem(i, "lamination_sides", e.target.value)}>
                          <option value="">Choose…</option>
                          {LAM_SIDES.map((s) => <option key={s} value={s}>{s}</option>)}
                        </select>
                      </L>
                    )}
                    <L label="Rate (₹)"><input type="number" min={0} step="0.01" className={inp} value={it.rate ?? ""} onChange={(e) => setItem(i, "rate", e.target.value)} /></L>
                    <L label="Amount (₹)"><input type="number" min={0} step="0.01" className={inp} value={it.amount ?? ""} onChange={(e) => setItem(i, "amount", e.target.value)} /></L>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-700">
                    {FILE_OPTIONS.map(([k, label]) => (
                      <label key={k} className="inline-flex items-center gap-1">
                        <input type="checkbox" checked={(it.file_options ?? []).includes(k)}
                          onChange={(e) => setItem(i, "file_options", e.target.checked ? [...(it.file_options ?? []), k] : (it.file_options ?? []).filter((x) => x !== k))} />
                        {label}
                      </label>
                    ))}
                  </div>
                </div>
              ))}
              <Button variant="secondary" onClick={() => setD((p) => ({ ...p, items: [...p.items, { ...EMPTY_ITEM }] }))}>
                <Plus className="h-4 w-4" aria-hidden /> Add product
              </Button>
            </div>
          </fieldset>

          <div className="grid gap-3 sm:grid-cols-2">
            <L label="Order total (₹)">
              <input type="number" min={0} step="0.01" className={inp} value={d.amount_total ?? ""} onChange={(e) => set("amount_total")(e.target.value)} />
              {itemsSum > 0 && Number(d.amount_total || 0) !== itemsSum && (
                <span className="mt-0.5 block text-xs text-amber-700">
                  Products add up to ₹{itemsSum.toLocaleString("en-IN")}.{" "}
                  <button type="button" className="underline" onClick={() => set("amount_total")(String(itemsSum))}>Use that</button>
                </span>
              )}
            </L>
            {t("advance", "Advance received (₹)", { type: "number" })}
          </div>
          {t("special_instructions", "Notes", { area: true })}
        </div>
      </div>
    </Modal>
  );
}
