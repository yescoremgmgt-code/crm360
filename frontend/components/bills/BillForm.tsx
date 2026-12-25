"use client";

import { Plus, ReceiptText, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { Alert, Badge, Button, Card, cx, Field, PageHeader, SelectField, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { DELIVERY_CHARGES } from "@/services/orders";
import { dmService, type DmServices } from "@/services/productList";
import { billsService, rupees, type TotalDiscount, type BillIn, type BillMeta, type BillPreview } from "@/services/bills";

interface Line {
  description: string;
  hsn: string;
  quantity: string;
  unit: string;
  rate: string;
  discount: string;
  gst_rate: string;
}

const blank = (hsn = "", gst = "18"): Line => ({ description: "", hsn, quantity: "1", unit: "pcs", rate: "", discount: "", gst_rate: gst });

/** Make a GST bill: from a sales order (filled in) or on its own (other businesses). */
export function BillForm({ base, orderId, editId = null }: { base: string; orderId: number | null; editId?: number | null }) {
  const router = useRouter();
  const { user } = useAuth();
  const [meta, setMeta] = useState<BillMeta | null>(null);
  const [orderCode, setOrderCode] = useState<string | null>(null);
  const [existing, setExisting] = useState<{ id: number; invoice_no: string } | null>(null);
  const [blocked, setBlocked] = useState<string | null>(null);
  const [needDc, setNeedDc] = useState(false); // v2.85
  const [dc, setDc] = useState("");
  const [paidInfo, setPaidInfo] = useState<{ amount: number; received: number; balance: number } | null>(null); // v2.54
  const [business, setBusiness] = useState("yes_print");
  const [origBusiness, setOrigBusiness] = useState<string | null>(null);
  // v2.88 (Boss, 23 Dec 2026): a direct bill is for Printing or Digital Marketing (any business)
  const [billType, setBillType] = useState<"printing" | "digital">("printing");
  const [hasOrder, setHasOrder] = useState(false);
  const [dmList, setDmList] = useState<DmServices | null>(null); // v2.86: editing — the bill's own business
  const [date, setDate] = useState("");
  const [c, setC] = useState({ name: "", company: "", address: "", gstin: "", phone: "", state: "", ship: "" });
  const [lines, setLines] = useState<Line[]>([blank()]);
  const [notes, setNotes] = useState("");
  const [preview, setPreview] = useState<BillPreview | null>(null);
  const [previewErr, setPreviewErr] = useState<string | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // v2.16: editing an existing bill
  const [editing, setEditing] = useState<{ no: string; why: string | null } | null>(null);
  const [reason, setReason] = useState("");
  // v2.72: discount on the whole bill (the per-line discount box is gone)
  const [dMode, setDMode] = useState<TotalDiscount["mode"]>("amount");
  const [dValue, setDValue] = useState("");
  // v2.74: "Set bill total" — the rates are worked out and the rest is a discount on the total
  const [target, setTarget] = useState("");
  const [fitBusy, setFitBusy] = useState(false);
  const [fitMsg, setFitMsg] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const m = await billsService.meta();
        setMeta(m);
        setDate(m.today);
        if (editId) {
          const b = await billsService.get(editId);
          setEditing({ no: b.invoice_no, why: b.edit_info && !b.edit_info.edit.can_edit ? (b.edit_info.edit.why ?? "Not allowed.") : null });
          setOrderCode(b.order_code);
          setBusiness(b.business);
          setOrigBusiness(b.business);
          setDc(b.delivery_charges ?? "");
          setBillType(b.bill_type === "digital" ? "digital" : "printing");
          setHasOrder(!!b.order_id);
          setDate(b.invoice_date);
          setC({
            name: b.customer_name, company: b.customer_company ?? "", address: b.customer_address ?? "",
            gstin: b.customer_gstin ?? "", phone: b.customer_phone ?? "", state: b.customer_state ?? "",
            ship: b.ship_to && b.ship_to !== b.customer_address ? b.ship_to : "",
          });
          setLines(b.items.map((i) => ({
            description: i.description, hsn: i.hsn ?? "", quantity: String(Number(i.quantity)), unit: i.unit,
            rate: String(Number(i.rate)), discount: "", gst_rate: String(Number(i.gst_rate)),
          })));
          // v2.72: the bill's discounts are shown as one discount on the total
          const off = b.items.reduce((sum, i) => sum + Number(i.discount || 0), 0);
          if (off > 0) { setDMode("amount"); setDValue(String(Math.round(off * 100) / 100)); }
          setNotes(b.notes ?? "");
        } else if (orderId) {
          const d = await billsService.draft(orderId);
          setOrderCode(d.order_code);
          setExisting(d.existing);
          setBlocked(d.blocked ?? null);
          setNeedDc(!!d.needs_delivery_charges);
          setDc(d.delivery_charges ?? "");
          if (d.order_amount != null && d.balance != null && Number(d.balance) > 0) {
            setPaidInfo({ amount: Number(d.order_amount), received: Number(d.received ?? 0), balance: Number(d.balance) });
          }
          setBusiness(d.business);
          setC({
            name: d.customer_name ?? "", company: d.customer_company ?? "", address: d.customer_address ?? "",
            gstin: d.customer_gstin ?? "", phone: d.customer_phone ?? "", state: d.customer_state ?? "",
            ship: d.ship_to && d.ship_to !== d.customer_address ? d.ship_to : "",
          });
          setHasOrder(true);
          setBillType(d.order_type === "digital" ? "digital" : "printing");
          setLines(d.items.map((i) => ({
            description: i.description, hsn: i.hsn ?? "", quantity: String(i.quantity), unit: i.unit,
            rate: i.rate === null ? "" : String(i.rate), discount: "", gst_rate: String(i.gst_rate),
          })));
          // v2.74: the paise from rounding the rates up are one discount on the total
          const off = Number((d as { discount_on_total?: number }).discount_on_total ?? 0);
          if (off > 0) { setDMode("amount"); setDValue(String(Math.round(off * 100) / 100)); }
        } else {
          const p = m.businesses.find((b) => b.key === "yes_print")?.profile;
          setLines([blank(p?.default_hsn ?? "", String(p?.default_gst ?? 18))]);
        }
      } catch (e) {
        setLoadErr(errorMessage(e));
      }
    })();
  }, [orderId, editId]);

  useEffect(() => {
    if (billType !== "digital" || dmList) return;
    dmService.services().then(setDmList).catch(() => setDmList({ fixed: [], packages: [] })); // not everyone may see it
  }, [billType, dmList]);
  const pickType = (t: "printing" | "digital") => {
    setBillType(t);
    if (editId) return; // editing: only the tag changes
    const b = t === "digital" ? "yce_network" : "yes_print";
    setBusiness(b);
    const p = meta?.businesses.find((x) => x.key === b)?.profile;
    const unit = t === "digital" ? "service" : "pcs";
    setLines((ls) => ls.map((l) => (l.description.trim() || l.rate ? { ...l, unit: l.unit === "pcs" || l.unit === "service" ? unit : l.unit }
      : { ...blank(p?.default_hsn ?? "", String(p?.default_gst ?? 18)), unit })));
  };
  const addService = (name: string, price?: string | null) => {
    const line = { ...blank(profile?.default_hsn ?? "", String(profile?.default_gst ?? 18)), description: name, unit: "service", rate: price ? String(Number(price)) : "" };
    setLines((ls) => (ls.length === 1 && !ls[0].description.trim() && !ls[0].rate ? [line] : [...ls, line]));
  };

  const profile = meta?.businesses.find((b) => b.key === business)?.profile ?? null;
  const ready = !!profile && profile.is_active !== false;

  const items: BillIn["items"] = useMemo(
    () => lines.map((l) => ({
      description: l.description.trim(), hsn: l.hsn.trim() || null, quantity: l.quantity || "0", unit: l.unit.trim() || "pcs",
      rate: l.rate || "0", discount: l.discount || "0", gst_rate: Number(l.gst_rate),
    })),
    [lines],
  );

  const totalDiscount: TotalDiscount | null = useMemo(
    () => (Number(dValue) > 0 ? { mode: dMode, value: dValue } : null),
    [dMode, dValue],
  );

  // Live totals from the server (same maths as the saved bill).
  useEffect(() => {
    if (!ready) return;
    const usable = items.every((i) => Number(i.quantity) > 0 && i.description.length >= 2 && lines.every((l) => l.rate !== ""));
    if (!usable) {
      setPreview(null);
      return;
    }
    const t = setTimeout(() => {
      billsService.preview({ business, customer_gstin: c.gstin || null, customer_state: c.state || null, items, total_discount: totalDiscount })
        .then((p) => { setPreview(p); setPreviewErr(null); })
        .catch((e) => { setPreview(null); setPreviewErr(errorMessage(e)); });
    }, 400);
    return () => clearTimeout(t);
  }, [business, c.gstin, c.state, items, lines, ready, totalDiscount]);

  function set(i: number, k: keyof Line, v: string) {
    setLines((ls) => ls.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
  }

  async function fitTotal() {
    setFitMsg(null);
    if (!(Number(target) > 0)) { setFitMsg("Type the bill total first."); return; }
    setFitBusy(true);
    try {
      const r = await billsService.fitTotal({ business, customer_gstin: c.gstin || null, customer_state: c.state || null, items, target });
      setLines((ls) => ls.map((l, k) => ({ ...l, rate: r.rates[k] ?? l.rate, discount: "" })));
      setDMode("final");
      setDValue(String(Math.round(Number(target))));
      setFitMsg(`Rates set. Discount on total ₹${Number(r.discount).toLocaleString("en-IN", { minimumFractionDigits: 2 })} — bill ₹${Number(r.grand_total).toLocaleString("en-IN")}.`);
    } catch (e) {
      setFitMsg(errorMessage(e));
    } finally {
      setFitBusy(false);
    }
  }

  async function submit() {
    if (!editId && needDc && !dc) { setError("Choose the Delivery charges first (box at the top)."); return; }
    setBusy(true);
    setError(null);
    try {
      if (editId) {
        const moving = !!origBusiness && business !== origBusiness;
        if (moving && !window.confirm(`Cancel bill ${editing?.no ?? ""} and make a new bill under ${meta?.businesses.find((b) => b.key === business)?.label ?? business}?`)) {
          setBusy(false);
          return;
        }
        const r = await billsService.edit(editId, {
          invoice_date: date || null, customer_name: c.name.trim(), customer_company: c.company || null,
          customer_address: c.address || null, customer_gstin: c.gstin || null, customer_phone: c.phone || null,
          customer_state: c.state || null, ship_to: c.ship || null, notes: notes || null, items, reason: reason.trim(),
          total_discount: totalDiscount, business: moving ? business : null, bill_type: hasOrder ? null : billType,
          delivery_charges: billType === "printing" ? dc || null : null,
        });
        router.push(`${base}/bills/${r.id}`); // v2.86: a moved bill opens the new one
        return;
      }
      const r = await billsService.create({
        business, order_id: orderId, delivery_charges: billType === "printing" ? dc || null : null, bill_type: orderId ? null : billType,
        invoice_date: date || null, customer_name: c.name.trim(),
        customer_company: c.company || null, customer_address: c.address || null, customer_gstin: c.gstin || null,
        customer_phone: c.phone || null, customer_state: c.state || null, ship_to: c.ship || null, notes: notes || null, items,
        total_discount: totalDiscount,
      });
      router.push(`${base}/bills/${r.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  if (loadErr) return <Alert>{loadErr}</Alert>;
  if (!meta) return <Spinner />;
  if (!meta.can_make) return <Alert>Only salespeople, management and the Boss can make bills.</Alert>;

  const stateOpts = [{ value: "", label: "Choose state…" }, ...meta.states.map((s) => ({ value: s.name, label: `${s.name} (${s.code})` }))];
  const gstOpts = meta.gst_rates.map((r) => ({ value: String(r), label: `${r}%` }));
  const gstinState = c.gstin.length >= 2 ? meta.states.find((s) => s.code === c.gstin.slice(0, 2))?.name : undefined;

  return (
    <>
      <PageHeader
        title={editing ? `Edit bill ${editing.no}` : orderCode ? `Make bill — ${orderCode}` : "Make a bill"}
        subtitle={editing
          ? "The bill number stays the same. The previous version is kept in the bill's history."
          : "GST tax invoice. The bill is its own record: any amount can be entered; changes to the order later don't change it."}
      />
      {editing?.why && <div className="mb-4"><Alert tone="amber">{editing.why}</Alert></div>}
      {blocked && !existing && (
        <div className="mb-4">
          <Alert tone="amber">{blocked}</Alert>
        </div>
      )}
      {!blocked && !existing && needDc && !editing && (
        <div className="mb-4 rounded-xl border border-amber-300 bg-amber-50 p-4">
          <p className="mb-2 text-sm text-amber-900">This order has no <b>Delivery charges</b> yet — choose them to make the bill (saved on the order).</p>
          <div className="max-w-xs">
            <SelectField label="Delivery charges *" name="delivery_charges" value={dc} onChange={setDc}
              options={[{ value: "", label: "Choose…" }, ...DELIVERY_CHARGES.map(([value, label]) => ({ value, label }))]} />
          </div>
        </div>
      )}
      {!blocked && !existing && paidInfo && (
        <div className="mb-4">
          <Alert tone="amber">
            Not fully paid yet: order ₹{paidInfo.amount.toLocaleString("en-IN")} · received ₹{paidInfo.received.toLocaleString("en-IN")} ·
            balance <b>₹{paidInfo.balance.toLocaleString("en-IN")}</b>. The bill won&apos;t show this — the balance stays in the client ledger.
          </Alert>
        </div>
      )}
      {existing && (
        <div className="mb-4">
          <Alert tone="amber">
            This order already has bill <Link className="font-medium underline" href={`${base}/bills/${existing.id}`}>{existing.invoice_no}</Link>.
            It must be cancelled before a new one can be made.
          </Alert>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
        <div className="space-y-5">
          <Card className="p-5">
            {!hasOrder && (
              <div className="mb-4">
                <p className="mb-1.5 text-sm font-medium text-slate-700">Bill for</p>
                <div className="inline-flex rounded-lg bg-slate-100 p-1" role="group" aria-label="Bill for">
                  {([["printing", "Printing"], ["digital", "Digital Marketing"]] as const).map(([k, label]) => (
                    <button key={k} type="button" onClick={() => pickType(k)}
                      className={cx("rounded-md px-4 py-1.5 text-sm font-medium", billType === k ? "bg-white text-navy-900 shadow-sm" : "text-slate-600 hover:text-slate-900")}>
                      {label}
                    </button>
                  ))}
                </div>
                {billType === "digital" && !editId && <p className="mt-1 text-xs text-slate-500">YCE Network is chosen — you can switch to Yes Print below.</p>}
              </div>
            )}
            {/* v2.91: printed on the bill (printing bills only) */}
            {billType === "printing" && !(needDc && !editing) && (
              <div className="mb-4 max-w-xs">
                <SelectField label="Delivery charges (printed on the bill)" name="bill_dc" value={dc} onChange={setDc}
                  options={[{ value: "", label: hasOrder ? "Not set" : "Not shown on the bill" }, ...DELIVERY_CHARGES.map(([value, label]) => ({ value, label }))]} />
              </div>
            )}
            {hasOrder && <p className="mb-3"><Badge tone={billType === "digital" ? "blue" : "slate"}>{billType === "digital" ? "Digital Marketing" : "Printing"} — from the order</Badge></p>}
            <h2 className="mb-3 text-base font-semibold text-slate-900">Billing from</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <SelectField
                label="Business"
                name="business"
                value={business}
                onChange={(v) => {
                  setBusiness(v);
                  const p = meta.businesses.find((b) => b.key === v)?.profile;
                  if (p && !orderId) setLines((ls) => ls.map((l) => ({ ...l, hsn: l.hsn || p.default_hsn || "", gst_rate: String(p.default_gst ?? l.gst_rate) })));
                }}
                options={meta.businesses.filter((b) => b.key !== "other" || b.profile).map((b) => ({ value: b.key, label: b.label + (b.profile ? "" : " — not set up") }))}
              />
              <Field label="Bill date" name="bill-date" type="date" value={date} max={meta.today} onChange={(e) => setDate(e.target.value)} />
            </div>
            {editId && origBusiness && business !== origBusiness && (
              <div className="mt-3">
                <Alert tone="amber">
                  Moving this bill to <b>{meta.businesses.find((b) => b.key === business)?.label}</b>: bill {editing?.no} will be
                  <b> cancelled</b> (&ldquo;Moved to …&rdquo;) and a <b>new bill</b> made with {meta.businesses.find((b) => b.key === business)?.label}&apos;s
                  next number, GSTIN and bank details — same customer, products and order. The reason below is saved on both.
                </Alert>
              </div>
            )}
            {!ready ? (
              <div className="mt-3">
                <Alert tone="amber">
                  This business&apos;s billing details (company name, address, GSTIN, bank) aren&apos;t set up yet.
                  {user?.role === "admin" ? <> Add them in <Link href="/admin/settings#billing" className="underline">Settings → Billing businesses</Link>.</> : " Ask the Boss to add them in Settings → Billing businesses."}
                </Alert>
              </div>
            ) : (
              <p className="mt-2 text-xs text-slate-500">{profile.legal_name} · {profile.state} ({profile.state_code}) · bill numbers run on: 3861, 3862 …</p>
            )}
          </Card>

          <Card className="p-5">
            <h2 className="mb-3 text-base font-semibold text-slate-900">Customer (bill to)</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Customer name *" name="c-name" value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} maxLength={200} />
              <Field label="Company / clinic" name="c-company" value={c.company} onChange={(e) => setC({ ...c, company: e.target.value })} maxLength={200} />
              <Field label="GSTIN" name="c-gstin" value={c.gstin} onChange={(e) => setC({ ...c, gstin: e.target.value.toUpperCase().replace(/\s/g, "") })} maxLength={15}
                hint={gstinState ? `State from GSTIN: ${gstinState}` : "Leave empty for an unregistered customer"} />
              <Field label="Phone" name="c-phone" value={c.phone} onChange={(e) => setC({ ...c, phone: e.target.value })} maxLength={40} />
              <SelectField label={c.gstin.length === 15 ? "State (taken from GSTIN)" : "State (place of supply) *"} name="c-state" value={gstinState ?? c.state} onChange={(v) => setC({ ...c, state: v })} options={stateOpts} />
              <div />
              <TextAreaField label="Billing address" name="c-address" value={c.address} onChange={(e) => setC({ ...c, address: e.target.value })} rows={2} maxLength={1000} />
              <TextAreaField label="Ship to (if different)" name="c-ship" value={c.ship} onChange={(e) => setC({ ...c, ship: e.target.value })} rows={2} maxLength={1000} />
            </div>
          </Card>

          <Card className="p-5">
            <h2 className="mb-3 text-base font-semibold text-slate-900">Items</h2>
            <ol className="space-y-4">
              {lines.map((l, i) => (
                <li key={i} className="rounded-lg border border-slate-200 p-3">
                  <div className="mb-2 flex items-center justify-between text-xs font-medium text-slate-500">
                    <span>Line {i + 1}{preview?.lines[i] ? ` · ${rupees(preview.lines[i].total)} incl. GST` : ""}</span>
                    {lines.length > 1 && (
                      <button onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))} className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600" aria-label={`Remove line ${i + 1}`}>
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                  <TextAreaField label="Description *" name={`d${i}`} value={l.description} onChange={(e) => set(i, "description", e.target.value)} rows={2} maxLength={1000} />
                  <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-5">
                    <Field label="HSN/SAC" name={`h${i}`} value={l.hsn} onChange={(e) => set(i, "hsn", e.target.value)} maxLength={10} />
                    <Field label="Qty *" name={`q${i}`} type="number" min={0} step="any" value={l.quantity} onChange={(e) => set(i, "quantity", e.target.value)} />
                    <Field label="Unit" name={`u${i}`} value={l.unit} onChange={(e) => set(i, "unit", e.target.value)} maxLength={20} />
                    <Field label="Rate (₹) *" name={`r${i}`} type="number" min={0} step="0.01" value={l.rate} onChange={(e) => set(i, "rate", e.target.value)} />
                    <SelectField label="GST" name={`g${i}`} value={l.gst_rate} onChange={(v) => set(i, "gst_rate", v)} options={gstOpts} />
                  </div>
                </li>
              ))}
            </ol>
            {lines.length < 30 && (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Button variant="secondary" onClick={() => setLines((ls) => [...ls, { ...blank(profile?.default_hsn ?? "", String(profile?.default_gst ?? 18)), unit: billType === "digital" ? "service" : "pcs" }])}>
                  <Plus className="mr-1 h-4 w-4" aria-hidden /> Add line
                </Button>
                {/* v2.88: Digital Marketing services (the same list as the DM sales order) */}
                {billType === "digital" && !hasOrder && dmList && (dmList.fixed.length > 0 || dmList.packages.length > 0) && (
                  <select value="" aria-label="Add a service"
                    onChange={(e) => {
                      const v = e.target.value;
                      if (!v) return;
                      const pk = dmList.packages.find((x) => `p${x.id}` === v);
                      addService(pk ? pk.name : v, pk?.default_price);
                    }}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                    <option value="">+ Add service…</option>
                    {dmList.fixed.map((n) => <option key={n} value={n}>{n}</option>)}
                    {dmList.packages.map((p) => <option key={p.id} value={`p${p.id}`}>{p.name}{p.default_price ? ` — ₹${Number(p.default_price).toLocaleString("en-IN")}` : ""}</option>)}
                  </select>
                )}
              </div>
            )}
            <div className="mt-4">
              <TextAreaField label="Notes on the bill (optional)" name="notes" value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} maxLength={2000} />
            </div>
          </Card>
        </div>

        <div>
          <Card className="sticky top-20 p-5">
            <h2 className="mb-3 flex items-center gap-2 text-base font-semibold text-slate-900">
              <ReceiptText className="h-4 w-4 text-slate-400" aria-hidden /> Total
            </h2>
            {previewErr && <Alert>{previewErr}</Alert>}
            {!preview ? (
              <p className="text-sm text-slate-500">Fill each line&apos;s description, quantity and rate to see the total.</p>
            ) : (
              <dl className="space-y-1.5 text-sm">
                {Number(preview.discount_total ?? 0) > 0 && (
                  <>
                    <Row k="Amount before discount" v={rupees(Number(preview.taxable_total) + Number(preview.discount_total))} />
                    <Row k="Less discount" v={`− ${rupees(preview.discount_total ?? 0)}`} />
                  </>
                )}
                <Row k="Taxable value" v={rupees(preview.taxable_total)} />
                {preview.supply_type === "intra" ? (
                  <>
                    <Row k="CGST" v={rupees(preview.cgst_total)} />
                    <Row k="SGST" v={rupees(preview.sgst_total)} />
                  </>
                ) : (
                  <Row k="IGST" v={rupees(preview.igst_total)} />
                )}
                {Number(preview.round_off) !== 0 && <Row k="Round off" v={rupees(preview.round_off)} />}
                <div className="flex justify-between border-t border-slate-200 pt-2 text-base font-semibold text-slate-900">
                  <span>Grand total</span>
                  <span>{rupees(preview.grand_total)}</span>
                </div>
                <p className="text-xs text-slate-500">{preview.amount_in_words}</p>
                <div className="pt-1">
                  <Badge tone="navy">{preview.supply_type === "intra" ? "Same state: CGST + SGST" : "Other state: IGST"}</Badge>
                  {!preview.state_known && <p className="mt-1 text-xs text-amber-700">Choose the customer&apos;s state to be sure of the tax type.</p>}
                </div>
              </dl>
            )}
            <div className="mt-4 border-t border-slate-200 pt-3">
              <label className="mb-1 block text-sm font-medium text-slate-700">Set bill total (incl. GST)</label>
              <div className="flex gap-2">
                <input type="number" min={1} step="1" value={target} onChange={(e) => setTarget(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void fitTotal(); } }}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" placeholder="e.g. 1050" />
                <Button variant="secondary" loading={fitBusy} onClick={() => void fitTotal()}>Apply</Button>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Works out each product&apos;s rate from its quantity (rounded up to paise); the few rupees over become
                one discount on the total, so the bill is exactly this amount.
              </p>
              {fitMsg && <p className="mt-1 text-xs font-medium text-slate-700">{fitMsg}</p>}
            </div>
            <div className="mt-4 border-t border-slate-200 pt-3">
              <label className="mb-1 block text-sm font-medium text-slate-700">Discount on the total</label>
              {dMode === "final" && Number(dValue) > 0 ? (
                <div className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2 text-sm">
                  <span>Worked out so the bill is <b>₹{Number(dValue).toLocaleString("en-IN")}</b>
                    {preview && Number(preview.discount_total ?? 0) > 0 && <> · discount ₹{Number(preview.discount_total).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</>}</span>
                  <Button variant="secondary" onClick={() => { setDValue(""); setDMode("amount"); setFitMsg(null); }}>Clear</Button>
                </div>
              ) : (
                <>
                  <div className="mb-2 flex flex-wrap gap-1">
                    {([["amount", "₹ off"], ["percent", "% off"]] as const).map(([m, label]) => (
                      <button key={m} type="button" onClick={() => setDMode(m)}
                        className={cx("rounded-full border px-3 py-1 text-xs font-medium", dMode === m ? "border-navy-600 bg-navy-600 text-white" : "border-slate-300 text-slate-700 hover:bg-slate-50")}>
                        {label}
                      </button>
                    ))}
                  </div>
                  <div className="flex gap-2">
                    <input type="number" min={0} step="0.01" value={dValue} onChange={(e) => setDValue(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      placeholder={dMode === "percent" ? "e.g. 10" : "e.g. 500"} />
                    {dValue && <Button variant="secondary" onClick={() => setDValue("")}>Clear</Button>}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {dMode === "percent" ? "Percent off the bill before GST. It shows as one discount on the total; GST is worked out after."
                      : "Rupees off the bill before GST. It shows as one discount on the total; GST is worked out after."}
                  </p>
                </>
              )}
            </div>
            {editId && (
              <div className="mt-3">
                <TextAreaField label="Why is the bill being changed? *" name="bill-edit-reason" value={reason}
                  onChange={(e) => setReason(e.target.value)} rows={2} maxLength={1000} placeholder="e.g. Customer asked for the amount as agreed on call" />
              </div>
            )}
            {error && <div className="mt-3"><Alert>{error}</Alert></div>}
            <Button className="mt-4 w-full" onClick={submit} loading={busy}
              disabled={!ready || (!editId && (!!existing || !!blocked)) || !!editing?.why || !preview || c.name.trim().length < 2
                || (!c.state && c.gstin.length !== 15) || (!!editId && reason.trim().length < 3)}>
              {editId ? "Save changes" : "Save bill"}
            </Button>
            <p className="mt-2 text-xs text-slate-500">
              {editId ? "Every edit is recorded with who, when and why." : "The bill number is given when you save. It can be edited later, with a reason."}
            </p>
          </Card>
        </div>
      </div>
    </>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between">
      <dt className="text-slate-500">{k}</dt>
      <dd className="tabular-nums text-slate-900">{v}</dd>
    </div>
  );
}
