"use client";

/** v2.71: the bill document — Classic (bills made before v2.71, or when chosen), Modern or Bold, in the
 * business's own colour and logo. The look is copied onto each bill when it is made (seller.theme_*), so
 * changing it later never changes bills already made. */
import type { CSSProperties } from "react";

import { cx } from "@/components/ui";
import { formatDate } from "@/lib/taskMeta";
import { rupees, type Bill } from "@/services/bills";

const n2 = (v: number | string) => Number(v).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const DEFAULT_BILL_COLOR = "#1e3a8a";
const tint = (c: string, pct: number) => `color-mix(in srgb, ${c} ${pct}%, white)`;

function T({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt>{k}</dt>
      <dd className="tabular-nums">{v}</dd>
    </div>
  );
}

/** The themed bill is always a white page, also in dark mode (which re-maps the slate colours). */
const LIGHT = {
  background: "#fff", color: "#0f172a",
  "--color-slate-200": "#e2e8f0", "--color-slate-400": "#94a3b8", "--color-slate-500": "#64748b",
  "--color-slate-600": "#475569", "--color-slate-700": "#334155", "--color-slate-900": "#0f172a",
} as CSSProperties;

type Props = { bill: Bill; advance?: number | null };

/** v2.74: quantity × rate (before the discount on the total) */
const gross = (it: Bill["items"][number]) => Math.round(Number(it.quantity) * Number(it.rate) * 100) / 100;
const discount = (bill: Bill) => Math.round(bill.items.reduce((a, it) => a + Number(it.discount || 0), 0) * 100) / 100;

function hsnSummary(bill: Bill) {
  const hsn = new Map<string, { taxable: number; rate: number; cgst: number; sgst: number; igst: number }>();
  for (const it of bill.items) {
    const k = `${it.hsn ?? "—"}|${it.gst_rate}`;
    const r = hsn.get(k) ?? { taxable: 0, rate: Number(it.gst_rate), cgst: 0, sgst: 0, igst: 0 };
    r.taxable += Number(it.taxable);
    r.cgst += Number(it.cgst);
    r.sgst += Number(it.sgst);
    r.igst += Number(it.igst);
    hsn.set(k, r);
  }
  return hsn;
}

export function BillDocument({ bill, advance = null }: Props) {
  const design = bill.seller.theme_design;
  if (design === "modern" || design === "bold") return <ThemedBill bill={bill} advance={advance} bold={design === "bold"} />;
  return <ClassicBill bill={bill} advance={advance} />;
}

function ClassicBill({ bill, advance = null }: Props) {
  const s = bill.seller;
  const intra = bill.supply_type === "intra";
  const cancelled = bill.status === "cancelled";
  const hsn = hsnSummary(bill);
  const tot = !!s.discount_on_total; // v2.74: one discount on the total (bills made from v2.74)
  return (
    <article className="bill-print relative mx-auto max-w-[210mm] bg-white p-6 text-[13px] text-slate-900 shadow-xs ring-1 ring-slate-200 print:p-0 print:shadow-none print:ring-0">
      {cancelled && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <span className="rotate-[-25deg] rounded border-4 border-red-500/60 px-6 py-2 text-5xl font-bold text-red-500/60">CANCELLED</span>
        </div>
      )}
      <header className="flex items-start justify-between gap-4 border-b-2 border-slate-800 pb-3">
        <div>
          <div className="text-lg font-bold">{s.trade_name || s.legal_name}</div>
          {s.trade_name && <div className="text-xs">{s.legal_name}</div>}
          <div className="whitespace-pre-line text-xs">{s.address}</div>
          <div className="text-xs">
            {s.state} (State code {s.state_code}){s.phone && <> · {s.phone}</>}{s.email && <> · {s.email}</>}
          </div>
          {s.gstin && <div className="text-xs font-semibold">GSTIN: {s.gstin}</div>}
          {s.pan && <div className="text-xs">PAN: {s.pan}</div>}
        </div>
        <div className="text-right">
          <div className="text-base font-bold tracking-wide">TAX INVOICE</div>
          <div className="mt-1 text-xs">Invoice no: <b>{bill.invoice_no}</b></div>
          <div className="text-xs">Date: <b>{formatDate(bill.invoice_date)}</b></div>
          {bill.order_code && <div className="text-xs">Order: {bill.order_code}</div>}
          <div className="text-xs">Place of supply: {bill.customer_state} ({bill.customer_state_code})</div>
        </div>
      </header>

      <section className="grid grid-cols-2 gap-4 border-b border-slate-300 py-3 text-xs">
        <div>
          <div className="font-semibold uppercase text-slate-500">Bill to</div>
          <div className="text-sm font-semibold">{bill.customer_company || bill.customer_name}</div>
          {bill.customer_company && <div>{bill.customer_name}</div>}
          {bill.customer_address && <div className="whitespace-pre-line">{bill.customer_address}</div>}
          <div>{bill.customer_state} ({bill.customer_state_code})</div>
          {bill.customer_phone && <div>Phone: {bill.customer_phone}</div>}
          <div>GSTIN: {bill.customer_gstin || "Unregistered"}</div>
        </div>
        {bill.ship_to && (
          <div>
            <div className="font-semibold uppercase text-slate-500">Ship to</div>
            <div className="whitespace-pre-line">{bill.ship_to}</div>
          </div>
        )}
      </section>

      <table className="mt-3 w-full border-collapse text-xs">
        <thead>
          <tr className="border-y border-slate-800 text-left">
            <th className="py-1.5 pr-2">#</th>
            <th className="py-1.5 pr-2">Description</th>
            <th className="py-1.5 pr-2">HSN/SAC</th>
            <th className="py-1.5 pr-2 text-right">Qty</th>
            <th className="py-1.5 pr-2 text-right">Rate</th>
            {!tot && <th className="py-1.5 pr-2 text-right">Disc.</th>}
            {!tot && <th className="py-1.5 pr-2 text-right">Taxable</th>}
            <th className="py-1.5 pr-2 text-right">GST</th>
            <th className="py-1.5 text-right">Amount</th>
          </tr>
        </thead>
        <tbody>
          {bill.items.map((it, i) => (
            <tr key={i} className="border-b border-slate-200 align-top">
              <td className="py-1.5 pr-2">{i + 1}</td>
              <td className="whitespace-pre-line py-1.5 pr-2">{it.description}</td>
              <td className="py-1.5 pr-2">{it.hsn ?? "—"}</td>
              <td className="py-1.5 pr-2 text-right tabular-nums">{Number(it.quantity).toLocaleString("en-IN")} {it.unit}</td>
              <td className="py-1.5 pr-2 text-right tabular-nums">{n2(it.rate)}</td>
              {!tot && <td className="py-1.5 pr-2 text-right tabular-nums">{Number(it.discount) ? n2(it.discount) : "—"}</td>}
              {!tot && <td className="py-1.5 pr-2 text-right tabular-nums">{n2(it.taxable)}</td>}
              <td className="py-1.5 pr-2 text-right tabular-nums">{Number(it.gst_rate)}%</td>
              <td className="py-1.5 text-right tabular-nums">{n2(tot ? gross(it) : it.total)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <section className="mt-3 grid grid-cols-[1fr_auto] gap-6">
        <table className="self-start text-[11px]">
          <thead>
            <tr className="border-b border-slate-300 text-left text-slate-500">
              <th className="pr-3">HSN/SAC</th>
              <th className="pr-3 text-right">Taxable</th>
              {intra ? (<><th className="pr-3 text-right">CGST</th><th className="pr-3 text-right">SGST</th></>) : <th className="pr-3 text-right">IGST</th>}
            </tr>
          </thead>
          <tbody>
            {[...hsn.entries()].map(([k, r]) => (
              <tr key={k}>
                <td className="pr-3">{k.split("|")[0]}</td>
                <td className="pr-3 text-right tabular-nums">{n2(r.taxable)}</td>
                {intra ? (
                  <>
                    <td className="pr-3 text-right tabular-nums">{n2(r.cgst)} @{r.rate / 2}%</td>
                    <td className="pr-3 text-right tabular-nums">{n2(r.sgst)} @{r.rate / 2}%</td>
                  </>
                ) : (
                  <td className="pr-3 text-right tabular-nums">{n2(r.igst)} @{r.rate}%</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        <dl className="min-w-[220px] space-y-1 text-xs">
          {tot && discount(bill) > 0 && (
            <>
              <T k="Amount" v={n2(Number(bill.taxable_total) + discount(bill))} />
              <T k="Less: discount" v={`− ${n2(discount(bill))}`} />
            </>
          )}
          <T k="Taxable value" v={n2(bill.taxable_total)} />
          {intra ? (<><T k="CGST" v={n2(bill.cgst_total)} /><T k="SGST" v={n2(bill.sgst_total)} /></>) : <T k="IGST" v={n2(bill.igst_total)} />}
          {Number(bill.round_off) !== 0 && <T k="Round off" v={n2(bill.round_off)} />}
          <div className="flex justify-between border-t-2 border-slate-800 pt-1 text-sm font-bold">
            <span>Grand total</span><span className="tabular-nums">{rupees(bill.grand_total)}</span>
          </div>
          {advance !== null && !cancelled && (
            <>
              {/* v2.43.1: "Advance received" / "Balance received" removed from the bill (Boss, 3 Dec 2026) */}
              <div className="flex justify-between border-t border-slate-400 pt-1 text-xs font-bold">
                <span>Balance due · PAID</span><span className="tabular-nums">{n2("0")}</span>
              </div>
            </>
          )}
        </dl>
      </section>
      <p className="mt-2 text-xs"><b>Amount in words:</b> {bill.amount_in_words}</p>
      {/* v2.91 (Boss, 25 Dec 2026): delivery charges printed on the bill */}
      {bill.delivery_charges_label && <p className="mt-1 text-xs"><b>Delivery charges:</b> {bill.delivery_charges_label}</p>}
      {bill.notes && <p className="mt-1 whitespace-pre-line text-xs"><b>Notes:</b> {bill.notes}</p>}

      <footer className="mt-4 grid grid-cols-2 gap-4 border-t border-slate-300 pt-3 text-xs">
        <div>
          {s.show_bank !== false && (s.bank_name || s.account_no) && (
            <>
              <div className="font-semibold">Bank details</div>
              {s.account_name && <div>A/c name: {s.account_name}</div>}
              {s.bank_name && <div>Bank: {s.bank_name}{s.branch ? `, ${s.branch}` : ""}</div>}
              {s.account_no && <div>A/c no: {s.account_no}</div>}
              {s.ifsc && <div>IFSC: {s.ifsc}</div>}
            </>
          )}
          {s.show_bank !== false && s.upi_id && <div>UPI: {s.upi_id}</div>}
          {s.terms && <div className="mt-2 whitespace-pre-line text-[11px] text-slate-600">{s.terms}</div>}
        </div>
        <div className="flex flex-col items-end justify-between">
          <div className="font-semibold">For {s.trade_name || s.legal_name}</div>
          {bill.signature ? (
            // v2.23: the Boss's signature, uploaded once in Settings → Billing
            // eslint-disable-next-line @next/next/no-img-element
            <img src={`/api/bills/signature?v=${bill.signature}`} alt="Signature" className="mt-2 h-14 max-w-[180px] object-contain" />
          ) : null}
          <div className={cx("border-t border-slate-400 pt-1", bill.signature ? "mt-1" : "mt-10")}>Authorised signatory</div>
        </div>
      </footer>
      <p className="mt-3 text-center text-[10px] text-slate-400">This is a computer-generated invoice.</p>
    </article>
  );
}

function ThemedBill({ bill, advance = null, bold }: Props & { bold: boolean }) {
  const s = bill.seller;
  const c = s.theme_color || DEFAULT_BILL_COLOR;
  const intra = bill.supply_type === "intra";
  const cancelled = bill.status === "cancelled";
  const hsn = hsnSummary(bill);
  const tot = !!s.discount_on_total; // v2.74
  const logo = s.logo_file ? `/api/bills/logo/${s.logo_file}` : null;
  const showBank = s.show_bank !== false && (s.bank_name || s.account_no || s.upi_id);
  const name = s.trade_name || s.legal_name;
  const label = { color: c };

  return (
    <article
      className="bill-print bill-themed relative mx-auto max-w-[210mm] overflow-hidden text-[13px] text-slate-900 shadow-xs ring-1 ring-slate-200 print:shadow-none print:ring-0"
      style={LIGHT}
    >
      {cancelled && (
        <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center">
          <span className="rotate-[-25deg] rounded border-4 border-red-500/60 px-6 py-2 text-5xl font-bold text-red-500/60">CANCELLED</span>
        </div>
      )}
      {bold && logo && (
        // faint logo behind the bill
        // eslint-disable-next-line @next/next/no-img-element
        <img src={logo} alt="" aria-hidden className="pointer-events-none absolute left-1/2 top-1/2 z-0 w-[60%] max-w-[110mm] -translate-x-1/2 -translate-y-1/2 opacity-[0.05]" />
      )}

      {/* Header band */}
      <header
        className={cx("relative z-10 flex items-stretch justify-between gap-4 text-white", bold ? "px-7 py-6" : "m-5 mb-0 rounded-xl px-5 py-4")}
        style={{ background: bold ? c : `linear-gradient(120deg, ${c}, color-mix(in srgb, ${c} 70%, black))` }}
      >
        <div className="flex min-w-0 items-center gap-4">
          {logo && (
            <div className={cx("flex shrink-0 items-center justify-center rounded-lg p-1.5", bold ? "h-20 w-20" : "h-16 w-16")} style={{ background: "#fff" }}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={logo} alt={name} className="max-h-full max-w-full object-contain" />
            </div>
          )}
          <div className="min-w-0">
            <div className={cx("font-bold leading-tight", bold ? "text-2xl" : "text-xl")}>{name}</div>
            {s.trade_name && <div className="text-[11px] opacity-90">{s.legal_name}</div>}
            <div className="mt-1 whitespace-pre-line text-[11px] leading-snug opacity-90">{s.address}</div>
            <div className="text-[11px] opacity-90">
              {s.state} (State code {s.state_code}){s.phone && <> · {s.phone}</>}{s.email && <> · {s.email}</>}
            </div>
            <div className="text-[11px]">
              {s.gstin && <b>GSTIN: {s.gstin}</b>}{s.pan && <span className="opacity-90"> · PAN: {s.pan}</span>}
            </div>
          </div>
        </div>
        <div className="shrink-0 text-right">
          <div className={cx("font-extrabold tracking-wider", bold ? "text-3xl" : "text-lg")}>TAX INVOICE</div>
          <div className={cx("mt-2 inline-block rounded-md px-3 py-1.5 text-left text-[11px] leading-relaxed", bold ? "bg-white/15" : "bg-white/10")}>
            <div>Invoice no: <b>{bill.invoice_no}</b></div>
            <div>Date: <b>{formatDate(bill.invoice_date)}</b></div>
            {bill.order_code && <div>Order: {bill.order_code}</div>}
          </div>
        </div>
      </header>

      <div className="relative z-10 px-5 pb-5 pt-4">
        {/* Bill to / Ship to */}
        <section className="grid grid-cols-2 gap-3 text-xs">
          <div className="rounded-lg p-3" style={{ background: tint(c, 7), borderLeft: `3px solid ${c}` }}>
            <div className="mb-0.5 text-[10px] font-bold uppercase tracking-wider" style={label}>Bill to</div>
            <div className="text-sm font-semibold">{bill.customer_company || bill.customer_name}</div>
            {bill.customer_company && <div>{bill.customer_name}</div>}
            {bill.customer_address && <div className="whitespace-pre-line">{bill.customer_address}</div>}
            <div>{bill.customer_state} ({bill.customer_state_code})</div>
            {bill.customer_phone && <div>Phone: {bill.customer_phone}</div>}
            <div>GSTIN: {bill.customer_gstin || "Unregistered"}</div>
          </div>
          <div className="rounded-lg p-3" style={{ background: tint(c, 7), borderLeft: `3px solid ${c}` }}>
            {bill.ship_to ? (
              <>
                <div className="mb-0.5 text-[10px] font-bold uppercase tracking-wider" style={label}>Ship to</div>
                <div className="whitespace-pre-line">{bill.ship_to}</div>
              </>
            ) : (
              <>
                <div className="mb-0.5 text-[10px] font-bold uppercase tracking-wider" style={label}>Place of supply</div>
                <div className="text-sm font-semibold">{bill.customer_state} ({bill.customer_state_code})</div>
                <div>{intra ? "Within the state — CGST + SGST" : "Other state — IGST"}</div>
              </>
            )}
          </div>
        </section>
        {bill.ship_to && (
          <p className="mt-1.5 text-[11px] text-slate-600">Place of supply: {bill.customer_state} ({bill.customer_state_code})</p>
        )}

        {/* Items */}
        <table className="mt-4 w-full border-collapse overflow-hidden rounded-lg text-xs">
          <thead>
            <tr className="text-left" style={bold ? { background: c, color: "#fff" } : { background: tint(c, 14), color: c }}>
              <th className="rounded-l-md px-2 py-2">#</th>
              <th className="px-2 py-2">Description</th>
              <th className="px-2 py-2">HSN/SAC</th>
              <th className="px-2 py-2 text-right">Qty</th>
              <th className="px-2 py-2 text-right">Rate</th>
              {!tot && <th className="px-2 py-2 text-right">Disc.</th>}
              {!tot && <th className="px-2 py-2 text-right">Taxable</th>}
              <th className="px-2 py-2 text-right">GST</th>
              <th className="rounded-r-md px-2 py-2 text-right">Amount</th>
            </tr>
          </thead>
          <tbody>
            {bill.items.map((it, i) => (
              <tr key={i} className="align-top" style={{ background: i % 2 ? tint(c, 4) : undefined, borderBottom: `1px solid ${tint(c, 18)}` }}>
                <td className="px-2 py-1.5">{i + 1}</td>
                <td className="whitespace-pre-line px-2 py-1.5">{it.description}</td>
                <td className="px-2 py-1.5">{it.hsn ?? "—"}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{Number(it.quantity).toLocaleString("en-IN")} {it.unit}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{n2(it.rate)}</td>
                {!tot && <td className="px-2 py-1.5 text-right tabular-nums">{Number(it.discount) ? n2(it.discount) : "—"}</td>}
                {!tot && <td className="px-2 py-1.5 text-right tabular-nums">{n2(it.taxable)}</td>}
                <td className="px-2 py-1.5 text-right tabular-nums">{Number(it.gst_rate)}%</td>
                <td className="px-2 py-1.5 text-right font-medium tabular-nums">{n2(tot ? gross(it) : it.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        {/* Tax summary + totals */}
        <section className="mt-4 grid grid-cols-[1fr_auto] gap-6">
          <div className="self-start">
            <div className="mb-1 text-[10px] font-bold uppercase tracking-wider" style={label}>Tax summary</div>
            <table className="text-[11px]">
              <thead>
                <tr className="text-left text-slate-500" style={{ borderBottom: `1px solid ${tint(c, 25)}` }}>
                  <th className="pr-3">HSN/SAC</th>
                  <th className="pr-3 text-right">Taxable</th>
                  {intra ? (<><th className="pr-3 text-right">CGST</th><th className="pr-3 text-right">SGST</th></>) : <th className="pr-3 text-right">IGST</th>}
                </tr>
              </thead>
              <tbody>
                {[...hsn.entries()].map(([k, r]) => (
                  <tr key={k}>
                    <td className="pr-3">{k.split("|")[0]}</td>
                    <td className="pr-3 text-right tabular-nums">{n2(r.taxable)}</td>
                    {intra ? (
                      <>
                        <td className="pr-3 text-right tabular-nums">{n2(r.cgst)} @{r.rate / 2}%</td>
                        <td className="pr-3 text-right tabular-nums">{n2(r.sgst)} @{r.rate / 2}%</td>
                      </>
                    ) : (
                      <td className="pr-3 text-right tabular-nums">{n2(r.igst)} @{r.rate}%</td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <dl className="min-w-[240px] space-y-1 text-xs">
            {tot && discount(bill) > 0 && (
            <>
              <T k="Amount" v={n2(Number(bill.taxable_total) + discount(bill))} />
              <T k="Less: discount" v={`− ${n2(discount(bill))}`} />
            </>
          )}
          <T k="Taxable value" v={n2(bill.taxable_total)} />
            {intra ? (<><T k="CGST" v={n2(bill.cgst_total)} /><T k="SGST" v={n2(bill.sgst_total)} /></>) : <T k="IGST" v={n2(bill.igst_total)} />}
            {Number(bill.round_off) !== 0 && <T k="Round off" v={n2(bill.round_off)} />}
            <div className="!mt-2 flex items-center justify-between rounded-lg px-3 py-2 text-sm font-bold text-white" style={{ background: c }}>
              <span>Grand total</span><span className="tabular-nums">{rupees(bill.grand_total)}</span>
            </div>
            {advance !== null && !cancelled && (
              <div className="flex justify-between px-1 pt-1 text-xs font-bold">
                <span>Balance due · PAID</span><span className="tabular-nums">{n2("0")}</span>
              </div>
            )}
          </dl>
        </section>
        <p className="mt-3 text-xs"><b>Amount in words:</b> {bill.amount_in_words}</p>
        {bill.delivery_charges_label && <p className="mt-1 text-xs"><b>Delivery charges:</b> {bill.delivery_charges_label}</p>}
        {bill.notes && <p className="mt-1 whitespace-pre-line text-xs"><b>Notes:</b> {bill.notes}</p>}

        {/* Bank details + signature */}
        <footer className="mt-4 grid grid-cols-2 gap-4 text-xs">
          <div>
            {showBank && (
              <div className="rounded-lg p-3" style={{ border: `1px solid ${tint(c, 30)}`, background: tint(c, 4) }}>
                <div className="mb-1 text-[10px] font-bold uppercase tracking-wider" style={label}>Bank details</div>
                {s.account_name && <div>A/c name: <b>{s.account_name}</b></div>}
                {s.bank_name && <div>Bank: {s.bank_name}{s.branch ? `, ${s.branch}` : ""}</div>}
                {s.account_no && <div>A/c no: <b>{s.account_no}</b></div>}
                {s.ifsc && <div>IFSC: <b>{s.ifsc}</b></div>}
                {s.upi_id && <div>UPI: <b>{s.upi_id}</b></div>}
              </div>
            )}
            {s.terms && <div className="mt-2 whitespace-pre-line text-[11px] text-slate-600">{s.terms}</div>}
          </div>
          <div className="flex flex-col items-end justify-between">
            <div className="font-semibold">For {name}</div>
            {bill.signature ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={`/api/bills/signature?v=${bill.signature}`} alt="Signature" className="mt-2 h-14 max-w-[180px] object-contain" />
            ) : null}
            <div className={cx("pt-1", bill.signature ? "mt-1" : "mt-10")} style={{ borderTop: `1px solid ${c}` }}>Authorised signatory</div>
          </div>
        </footer>
        <p className="mt-3 text-center text-[10px] text-slate-400">This is a computer-generated invoice.</p>
      </div>
      {bold ? (
        <div className="relative z-10 px-7 py-2 text-center text-[11px] text-white" style={{ background: c }}>
          {name}{s.phone && <> · {s.phone}</>}{s.email && <> · {s.email}</>}
        </div>
      ) : (
        <div className="h-1.5" style={{ background: `linear-gradient(90deg, ${c}, ${tint(c, 40)})` }} />
      )}
    </article>
  );
}
