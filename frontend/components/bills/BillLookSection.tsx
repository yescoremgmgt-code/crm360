"use client";

/** v2.71: Settings → Billing → a business → "Bill look": logo, design, colour, bank details, live preview. */
import { Check, ImageUp } from "lucide-react";
import { useRef, useState } from "react";

import { BillDocument, DEFAULT_BILL_COLOR } from "@/components/bills/BillDocument";
import { Button, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { billsService, type Bill, type BillingProfile } from "@/services/bills";

export type Look = { theme_design: "classic" | "modern" | "bold"; theme_color: string; show_bank: boolean };

const DESIGNS: { value: Look["theme_design"]; label: string; note: string }[] = [
  { value: "classic", label: "Classic", note: "Plain black & white (as now)" },
  { value: "modern", label: "Modern", note: "Colour header, soft tints, rounded total" },
  { value: "bold", label: "Bold", note: "Full-colour strips, big title, faint logo behind" },
];

/** A made-up bill used only for the preview (nothing is saved). */
function sampleBill(seller: Partial<BillingProfile>, signature: number | null): Bill {
  const item = (description: string, quantity: number, rate: number) => {
    const taxable = quantity * rate;
    return { description, hsn: seller.default_hsn || "4911", quantity, unit: "pcs", rate, discount: 0, taxable, gst_rate: 18,
      cgst: taxable * 0.09, sgst: taxable * 0.09, igst: 0, total: taxable * 1.18 };
  };
  const items = [item("Sample product A (preview only)", 1000, 4.5), item("Sample product B (preview only)", 500, 2)];
  const taxable = items.reduce((a, i) => a + i.taxable, 0);
  return {
    id: 0, invoice_no: `${seller.invoice_prefix || "YP"}/2026-27/0001`, business: seller.business ?? "", business_label: "",
    invoice_date: new Date().toISOString().slice(0, 10), order_id: null, order_code: null,
    seller: seller as BillingProfile, customer_name: "Sample Customer", customer_company: "Sample Clinic",
    customer_address: "Customer address line", customer_gstin: null, customer_phone: null,
    customer_state: seller.state || "Punjab", customer_state_code: seller.state_code || "03", ship_to: null,
    supply_type: "intra", taxable_total: taxable, cgst_total: taxable * 0.09, sgst_total: taxable * 0.09, igst_total: 0,
    round_off: 0, grand_total: taxable * 1.18, amount_in_words: "(amount in words)", notes: null, status: "issued",
    cancelled_at: null, cancel_reason: null, cancelled_by: null, created_by: null, created_at: "", items,
    can_cancel: false, signature,
  };
}

export function BillLookSection({ business, saved, look, onLook, seller, presets, signature, onLogoChanged }: {
  business: string;
  /** false while the business's details are not saved yet (logo needs a saved business) */
  saved: boolean;
  look: Look;
  onLook: (l: Look) => void;
  /** the details as typed in the form, for the preview */
  seller: Partial<BillingProfile>;
  presets: Record<string, string>;
  signature: number | null;
  onLogoChanged: (file: string | null) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [preview, setPreview] = useState(true);
  const input = useRef<HTMLInputElement>(null);
  const logo = seller.logo_file ?? null;
  const color = look.theme_color || DEFAULT_BILL_COLOR;

  async function upload(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setErr(null);
    try {
      onLogoChanged((await billsService.uploadLogo(business, file)).logo_file);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  async function remove() {
    if (!window.confirm("Remove the logo from new bills?")) return;
    setBusy(true);
    try {
      await billsService.removeLogo(business);
      onLogoChanged(null);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-5 rounded-lg border border-slate-200 p-4">
      <h3 className="text-sm font-semibold text-slate-900">Bill look</h3>
      <p className="mb-3 text-xs text-slate-500">
        Used on bills made from now on. Bills already made keep the look they were made with.
      </p>

      {/* Logo */}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex h-14 w-24 items-center justify-center rounded-md bg-white ring-1 ring-slate-200">
          {logo ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={`/api/bills/logo/${logo}`} alt="Logo" className="max-h-12 max-w-[88px] object-contain" />
          ) : <span className="text-[11px] text-slate-400">No logo</span>}
        </div>
        {saved ? (
          <div className="flex gap-2">
            <Button variant="secondary" loading={busy} onClick={() => input.current?.click()}>
              <ImageUp className="mr-1 h-4 w-4" aria-hidden /> {logo ? "Replace logo" : "Upload logo"}
            </Button>
            {logo && <Button variant="ghost" disabled={busy} onClick={() => void remove()}>Remove</Button>}
          </div>
        ) : <span className="text-xs text-slate-500">Save the details first, then upload the logo.</span>}
        <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => void upload(e.target.files?.[0])} />
        <p className="w-full text-[11px] text-slate-500">PNG (best, with see-through background) or JPG; a white JPG background is removed automatically. Saved at once.</p>
      </div>
      {err && <p className="mb-3 text-xs text-red-600">{err}</p>}

      {/* Design */}
      <div className="mb-4 grid gap-2 sm:grid-cols-3">
        {DESIGNS.map((d) => (
          <button
            key={d.value}
            type="button"
            onClick={() => onLook({ ...look, theme_design: d.value })}
            className={cx("rounded-lg border p-2.5 text-left", look.theme_design === d.value ? "border-navy-600 ring-2 ring-navy-200" : "border-slate-300 hover:bg-slate-50")}
          >
            <div className="text-sm font-medium text-slate-900">{d.label}</div>
            <div className="text-[11px] text-slate-500">{d.note}</div>
          </button>
        ))}
      </div>

      {/* Colour */}
      {look.theme_design !== "classic" && (
        <div className="mb-4">
          <div className="mb-1.5 text-xs font-medium text-slate-700">Colour</div>
          <div className="flex flex-wrap items-center gap-2">
            {Object.entries(presets).map(([name, hex]) => (
              <button
                key={hex}
                type="button"
                title={name}
                aria-label={name}
                onClick={() => onLook({ ...look, theme_color: hex })}
                className="flex h-8 w-8 items-center justify-center rounded-full ring-offset-2"
                style={{ background: hex, boxShadow: color === hex ? `0 0 0 2px #fff, 0 0 0 4px ${hex}` : undefined }}
              >
                {color === hex && <Check className="h-4 w-4 text-white" aria-hidden />}
              </button>
            ))}
            <label className="ml-1 flex items-center gap-1.5 text-xs text-slate-600">
              or any colour
              <input type="color" value={color} onChange={(e) => onLook({ ...look, theme_color: e.target.value })} className="h-8 w-10 cursor-pointer rounded border border-slate-300" />
            </label>
          </div>
        </div>
      )}

      <label className="mb-3 flex items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" checked={look.show_bank} onChange={(e) => onLook({ ...look, show_bank: e.target.checked })} />
        Show bank details (and UPI ID) on the bill
      </label>

      <button type="button" className="text-xs font-medium text-navy-700 hover:underline" onClick={() => setPreview((p) => !p)}>
        {preview ? "Hide preview" : "Show preview"}
      </button>
      {preview && (
        <div className="mt-2 max-h-[520px] overflow-auto rounded-lg bg-slate-100 p-3">
          <div className="origin-top-left" style={{ zoom: 0.62 }}>
            <BillDocument bill={sampleBill({ ...seller, ...look, theme_color: color }, signature)} />
          </div>
        </div>
      )}
      <p className="mt-2 text-[11px] text-slate-500">Design, colour and bank details are saved with the <b>Save</b> button below.</p>
    </div>
  );
}
