"use client";

import { History, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";

import { useAuth } from "@/components/AuthProvider";
import { DigitalItems, emptyDigitalItem } from "@/components/orders/DigitalItems";
import { MultiPaymentFields, rowsReady, saveRows, type PayRow } from "@/components/orders/PaymentsPanel";
import { Alert, Button, Card, cx, Field, SelectField, TextAreaField } from "@/components/ui";
import { ApiError, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import {
  emptyItem, itemAmount, itemFromApi, itemsPayload, itemsTaxTotals, itemsTotal, ProductItems, rupees, type ItemDraft,
} from "@/components/orders/ProductItems";
import {
  DELIVERY_CHARGES,
  ordersService,
  type CustomerHit,
  type Order,
  type OrderFields,
  type OrderMeta,
  type TaxMode,
} from "@/services/orders";

type Mode = "create" | "edit" | "modify";
type FormState = Record<string, string | boolean>;

const TEXT_FIELDS = [
  "customer_name", "customer_company", "customer_phone", "customer_alt_phone", "customer_email",
  "billing_address", "shipping_address", "city", "state", "pincode", "gstin",
  "design_type", "design_requirements",
  "reference_order_code", "delivery_mode", "delivery_instructions", "special_instructions", "priority",
  "delivery_charges", // v2.85
  "amount_total", "advance", "tax_mode",
] as const;

// v2.85: taken off the form — an older order's text still shows (editable, with Remove)
const OLD_NOTE_FIELDS: ["design_requirements" | "delivery_instructions" | "special_instructions", string][] = [
  ["design_requirements", "Design requirements"], ["delivery_instructions", "Delivery instructions"],
  ["special_instructions", "Special instructions"],
];

// v2.54: what a Repeat Order carries over from the earlier order (never its products, prices or payments)
const CLIENT_FIELDS = [
  "customer_name", "customer_phone", "customer_alt_phone", "customer_email", "billing_address", "shipping_address",
  "city", "state", "pincode", "gstin",
] as const;

function initial(order?: Order, repeatFrom?: Order): FormState {
  const s: FormState = {};
  for (const f of TEXT_FIELDS) {
    const v = order ? (order as unknown as Record<string, unknown>)[f] : undefined;
    s[f] = v === null || v === undefined ? "" : String(v);
  }
  if (!order) {
    s.priority = "normal";
    s.design_type = "new_design";
  }
  if (!order && repeatFrom) {
    const r = repeatFrom as unknown as Record<string, unknown>;
    for (const f of CLIENT_FIELDS) s[f] = r[f] === null || r[f] === undefined ? "" : String(r[f]);
    // v2.42: one party name — the firm name of an older order if it had one
    if (r.customer_company && !s.customer_name) s.customer_name = String(r.customer_company);
    if (repeatFrom.order_type !== "digital") {
      s.design_type = "repeat_order";
      s.reference_order_code = repeatFrom.order_code;
    }
    s.tax_mode = r.tax_mode ? String(r.tax_mode) : "";
  }
  return s;
}

function initialItems(order?: Order, digital = false): ItemDraft[] {
  return order?.items?.length ? order.items.map(itemFromApi) : [digital ? emptyDigitalItem() : emptyItem()];
}

/** The order amount the products add up to (with GST when the tax mode is chosen), or null if a product has no price. */
function productsSum(s: FormState, items: ItemDraft[]): number | null {
  const mode = (s.tax_mode || null) as TaxMode | null;
  const t = itemsTaxTotals(items, mode);
  return t ? t.total : itemsTotal(items);
}

function toPayload(s: FormState, items: ItemDraft[], useSum = true): OrderFields {
  const out: Record<string, unknown> = {};
  for (const f of TEXT_FIELDS) out[f] = String(s[f] ?? "").trim() || null;
  out.items = itemsPayload(items);
  // v2.15.1: when every product has a price, the order amount is always their total (also when editing an
  // older order whose saved amount was wrong). `useSum = false` gives the saved values, to compare against.
  const sum = useSum ? productsSum(s, items) : null;
  if (sum !== null) out.amount_total = sum.toFixed(2);
  return out as OrderFields;
}

function diff(before: OrderFields, after: OrderFields): OrderFields {
  const out: Record<string, unknown> = {};
  const b = before as Record<string, unknown>;
  for (const [k, v] of Object.entries(after)) {
    const same = typeof v === "object" && v !== null ? JSON.stringify(v) === JSON.stringify(b[k]) : b[k] === v;
    if (!same) out[k] = v;
  }
  return out as OrderFields;
}

export function OrderForm({
  mode,
  order,
  meta,
  base,
  repeatFrom,
}: {
  mode: Mode;
  order?: Order;
  meta: OrderMeta;
  base: "/admin/orders" | "/employee/orders";
  repeatFrom?: Order; // v2.54: Repeat Order — client details carried over, products from scratch
}) {
  const router = useRouter();
  const { user } = useAuth();
  // v2.54: Printing or Digital Marketing (the latter only for the Boss, Satish and Lalan)
  const canDigital = meta.is_management || meta.my_roles.includes("*");
  const [orderType, setOrderType] = useState<"printing" | "digital">(() =>
    order?.order_type === "digital" || (!order && repeatFrom?.order_type === "digital" && canDigital) ? "digital" : "printing");
  const digital = orderType === "digital";
  const [s, setS] = useState<FormState>(() => initial(order, repeatFrom));
  const [items, setItems] = useState<ItemDraft[]>(() => initialItems(order, digital));
  function switchType(t: "printing" | "digital") {
    if (t === orderType) return;
    setOrderType(t);
    setItems([t === "digital" ? emptyDigitalItem() : emptyItem()]);
    setS((p) => ({ ...p, amount_total: "" }));
  }
  const original = useMemo(() => toPayload(initial(order), initialItems(order), false), [order]);
  const effectiveTotal = String(productsSum(s, items) ?? s.amount_total ?? "");
  const taxMode = (s.tax_mode || null) as TaxMode | null;
  const taxTotals = itemsTaxTotals(items, taxMode);
  const plainSum = taxTotals ? null : itemsTotal(items);
  const unpriced = items.map((it, i) => (itemAmount(it) === null ? i + 1 : 0)).filter(Boolean);
  function refreshAmount(next: ItemDraft[], mode: TaxMode | null) {
    const tt = itemsTaxTotals(next, mode);
    const t = tt ? tt.total : itemsTotal(next);
    if (t !== null) setS((p) => ({ ...p, amount_total: String(t) }));
  }
  function changeItems(next: ItemDraft[]) {
    setItems(next);
    refreshAmount(next, taxMode);
  }
  function changeTaxMode(mode: TaxMode) {
    setS((p) => ({ ...p, tax_mode: mode }));
    refreshAmount(items, mode);
  }
  const [remarks, setRemarks] = useState("");
  // v2.45: a salesperson modifying with an approved request — the approved reason is used, a note is optional
  const spApproved = mode === "modify" && (!!order?.can.modify_by_request || !!order?.can.modify_review); // v2.97
  const spFree = mode === "modify" && !!order?.can.modify_free; // v2.73
  const [salespersonId, setSalespersonId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<"" | "draft" | "submit">("");
  const [isOld, setIsOld] = useState(false);
  const [advance, setAdvance] = useState<PayRow[]>([]); // v2.99: several screenshots, each its own payment
  // v2.68: credit order straight from the form — Boss, Satish Sir, Lallan Sir only
  const canCredit = meta.is_management || meta.my_roles.includes("*");
  const [credit, setCredit] = useState(false);
  const [creditReason, setCreditReason] = useState("");
  const [oldNo, setOldNo] = useState("");
  const [oldDate, setOldDate] = useState("");
  const [history, setHistory] = useState<CustomerHit[]>([]);

  const isSalesperson = meta.my_roles.includes("*") || meta.my_roles.includes("salesperson");
  const canPickSalesperson = mode === "create" && (meta.is_management || meta.my_roles.includes("*"));
  useEffect(() => {
    if (canPickSalesperson && !isSalesperson && meta.salespeople[0]) setSalespersonId(String(meta.salespeople[0].id));
  }, [canPickSalesperson, isSalesperson, meta.salespeople]);

  const set = (k: string) => (v: string | boolean) => setS((p) => ({ ...p, [k]: v }));
  const text = (k: string) => ({
    name: k,
    value: String(s[k] ?? ""),
    onChange: (e: { target: { value: string } }) => set(k)(e.target.value),
    error: fieldErrors[k],
  });

  async function lookupPhone() {
    const phone = String(s.customer_phone || "");
    if (mode !== "create" || phone.replace(/\D/g, "").length < 10) return;
    try {
      setHistory(await ordersService.customerHistory(phone));
    } catch {
      /* lookup is only a convenience */
    }
  }

  function applyHit(h: CustomerHit) {
    setS((p) => ({
      ...p,
      // v2.42: one party name — the firm/clinic name from the earlier order if it had one, else the customer name
      customer_name: p.customer_name || h.customer_company || h.customer_name,
      customer_email: p.customer_email || h.customer_email || "",
      billing_address: p.billing_address || h.billing_address || "",
      shipping_address: p.shipping_address || h.shipping_address || "",
      city: p.city || h.city || "",
      state: p.state || h.state || "",
      pincode: p.pincode || h.pincode || "",
      gstin: p.gstin || h.gstin || "",
      reference_order_code: p.reference_order_code || h.order_code,
    }));
    setHistory([]);
  }

  async function save(e: FormEvent | null, submit: boolean) {
    e?.preventDefault();
    setError(null);
    setFieldErrors({});
    const payload = toPayload(s, items);
    setSaving(submit ? "submit" : "draft");
    try {
      let saved: Order;
      if (mode === "create") {
        const hasProof = !credit && advance.length > 0;
        if (hasProof && !rowsReady(advance)) throw new Error("Fill the amount, date, UTR / reference and Approved by of every payment (Payment section), or remove it. A non-cash payment without a screenshot needs a note.");
        if (submit && !taxMode) throw new Error(`Choose 'Inclusive of tax' or 'Exclusive of tax' in the ${digital ? "Services" : "Products"} section.`);
        if (submit && !hasProof && !digital && !credit) throw new Error("Attach the advance payment proof (Advance payment section) before submitting.");
        if (credit && creditReason.trim().length < 3) throw new Error("Write a short reason for the credit order (Payment section).");
        // Save as a draft first, attach the advance proof, then submit (the server checks the proof).
        saved = await ordersService.create({
          ...payload,
          submit: false,
          salesperson_id: salespersonId ? Number(salespersonId) : null,
          order_type: orderType, repeat_of_id: repeatFrom?.id ?? null, // v2.54
          ...(credit && canCredit ? { pay_later: true, pay_later_reason: creditReason.trim() } : {}), // v2.68
          ...(isOld && !digital ? { is_old: true, old_order_no: oldNo.trim() || null, old_order_date: oldDate || null } : {}),
        });
        try {
          if (hasProof) {
            const { failed } = await saveRows(saved.id, advance);
            if (failed.length) {
              throw new Error(`${advance.length - failed.length} of ${advance.length} payment proofs saved. Not saved: `
                + failed.map((f) => `${f.manual ? "Cash payment" : f.file?.name}: ${f.error}`).join("; ") + " — add them again on the order.");
            }
          }
          if (submit) saved = await ordersService.submit(saved.id);
        } catch (inner) {
          // The order is saved as a draft: open it so nothing is entered twice.
          router.push(`${base}/${saved.id}?error=${encodeURIComponent(errorMessage(inner))}`);
          return;
        }
      } else {
        const changes = diff(original, payload);
        if (mode === "modify") {
          if (Object.keys(changes).length === 0) throw new Error("Nothing was changed.");
          if (!spApproved && remarks.trim().length < 10) throw new Error("Write a proper reason for the modification (at least 10 characters).");
          saved = await ordersService.update(order!.id, { ...changes, remarks: remarks.trim() });
        } else {
          saved = Object.keys(changes).length ? await ordersService.update(order!.id, changes) : order!;
          if (submit) saved = await ordersService.submit(order!.id);
        }
      }
      router.push(`${base}/${saved.id}`);
    } catch (err) {
      if (err instanceof ApiError && err.fields?.length) {
        const fe: Record<string, string> = {};
        err.fields.forEach((f) => {
          if (!f.field) return;
          const k = f.field.startsWith("items") ? "items" : f.field.split(".").pop()!;
          fe[k] = fe[k] ? `${fe[k]} ${f.message}` : f.message;
        });
        setFieldErrors(fe);
      }
      setError(err instanceof Error && !(err instanceof ApiError) ? err.message : errorMessage(err));
      setSaving("");
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  return (
    <form onSubmit={(e) => save(e, mode !== "modify")} className="space-y-3 sm:space-y-5">
      {error && <Alert>{error}</Alert>}

      {mode === "modify" && (spApproved ? (
        <Alert tone="amber">
          Modification allowed for: <b>{order?.sp_modify_reason}</b>. You can save once, today. Every change is recorded
          with the old and new value, and the Boss, Satish Sir and Lalan Sir are informed.
        </Alert>
      ) : spFree ? (
        <Alert tone="amber">
          This is your <b>one change without approval</b> on this order. Write why it is changing. Every change is
          recorded, and the Boss, Satish Sir and Lalan Sir are informed. Any further change will need their approval.
        </Alert>
      ) : (
        <Alert tone="amber">
          You are modifying a submitted order. Every change is recorded with the old value, new value, your name and
          your remark, and {order?.salesperson.full_name} is informed.
        </Alert>
      ))}

      {repeatFrom && mode === "create" && (
        <Alert tone="amber">
          Repeat order of <b>{repeatFrom.order_code}</b>: the client&apos;s details are filled in. Add the products for this new order.
        </Alert>
      )}

      {mode === "create" && canDigital && (
        <Section title="Order type">
          <div className="grid gap-2 sm:grid-cols-2">
            {([
              ["printing", "Printing", "Yes Print products — design, plate, production and dispatch."],
              ["digital", "Digital Marketing", "YCE Network services — Meta Ads, Google Ads, packages, reel shoots. Payments and bill only."],
            ] as ["printing" | "digital", string, string][]).map(([v, label, hint]) => (
              <label key={v} className={cx("flex cursor-pointer gap-2 rounded-lg border p-3 text-sm",
                orderType === v ? "border-navy-700 bg-navy-50/40 ring-1 ring-navy-100" : "border-slate-300")}>
                <input type="radio" name="order_type" className="mt-0.5" checked={orderType === v} onChange={() => switchType(v)} />
                <span><b className="text-slate-900">{label}</b><span className="block text-xs text-slate-500">{hint}</span></span>
              </label>
            ))}
          </div>
        </Section>
      )}

      <Section title="Party">
        <div className="grid gap-3 sm:grid-cols-2">
          {/* v2.42: one "Party name" (saved as the customer name); the old company field is no longer asked */}
          <Field label="Party name *" {...text("customer_name")} maxLength={160} required />
          <div>
            <Field label={isOld || order?.is_old ? "Phone" : "Phone *"} type="tel" {...text("customer_phone")} onBlur={lookupPhone} maxLength={32} required={!(isOld || order?.is_old)} />
            {history.length > 0 && (
              <div className="mt-2 rounded-lg border border-navy-200 bg-navy-50 p-2.5 text-xs text-navy-900">
                <div className="mb-1 flex items-center gap-1.5 font-semibold">
                  <History className="h-3.5 w-3.5" aria-hidden /> Previous orders from this number
                </div>
                {history.map((h) => (
                  <div key={h.id} className="flex items-center justify-between gap-2 py-0.5">
                    <span>
                      {h.order_code} · {h.product} × {h.quantity} · {formatDate(h.created_at.slice(0, 10))}
                    </span>
                    <button type="button" onClick={() => applyHit(h)} className="font-semibold underline">
                      Use details
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
          <Field label="GSTIN" {...text("gstin")} maxLength={15} />
          <TextAreaField label="Billing address" {...text("billing_address")} rows={2} maxLength={2000} />
          <TextAreaField label="Shipping / delivery address" {...text("shipping_address")} rows={2} maxLength={2000} hint="Leave empty if same as billing." />
          <div className="grid grid-cols-3 gap-3 sm:col-span-2">
            <Field label="City" {...text("city")} maxLength={80} />
            <Field label="State" {...text("state")} maxLength={80} />
            <Field label="PIN code" inputMode="numeric" voice={false} {...text("pincode")} maxLength={6} />
          </div>
          <details className="sm:col-span-2" open={!!(s.customer_alt_phone || s.customer_email)}>
            <summary className="cursor-pointer select-none text-sm font-medium text-navy-700">More details (alternate phone, email)</summary>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Field label="Alternate phone" type="tel" {...text("customer_alt_phone")} maxLength={32} />
              <Field label="Email" type="email" {...text("customer_email")} maxLength={255} />
            </div>
          </details>
        </div>
      </Section>

      <Section title={digital ? `Digital Marketing services${items.length > 1 ? ` (${items.length})` : ""}`
        : items.length > 1 ? `Products (${items.length})` : "Product & specifications"}>
        <fieldset className="mb-4">
          <legend className="mb-1.5 text-sm font-medium text-slate-700">GST on these prices *</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {([
              ["inclusive", "Inclusive of tax", "The price already includes GST. ₹10,000 = ₹8,474.58 + ₹1,525.42 GST (18%)."],
              ["exclusive", "Exclusive of tax", "GST is added on top. ₹10,000 + 18% GST = ₹11,800."],
            ] as [TaxMode, string, string][]).map(([v, label, hint]) => (
              <label key={v} className={cx("flex cursor-pointer gap-2 rounded-lg border p-3 text-sm",
                taxMode === v ? "border-navy-700 bg-navy-50/40 ring-1 ring-navy-100" : "border-slate-300")}>
                <input type="radio" name="tax_mode" className="mt-0.5" checked={taxMode === v} onChange={() => changeTaxMode(v)} />
                <span><b className="text-slate-900">{label}</b><span className="block text-xs text-slate-500">{hint}</span></span>
              </label>
            ))}
          </div>
          {fieldErrors.tax_mode && <p className="mt-1 text-sm text-red-600">{fieldErrors.tax_mode}</p>}
        </fieldset>
        {digital ? (
          <DigitalItems items={items} onChange={changeItems} errors={fieldErrors.items} taxMode={taxMode} />
        ) : (
          <ProductItems items={items} onChange={changeItems} errors={fieldErrors.items} gst taxMode={taxMode} calculator />
        )}
      </Section>

      {/* v2.85 (Boss, 21 Dec 2026): Design section removed (design type stays "new design", or "repeat" for a repeat order) */}

      <Section title="Amount">
        <div className="grid gap-3 sm:grid-cols-2 sm:gap-4">
          {taxTotals ? (
            <Field label="Order amount incl. GST (₹)" name="amount_total" value={String(taxTotals.total)} readOnly voice={false}
              hint={`${rupees(taxTotals.taxable)} + GST ${rupees(taxTotals.gst)}. To change it, change the products' rates or amounts.`} />
          ) : plainSum !== null ? (
            <Field label="Order amount (₹)" name="amount_total" value={String(plainSum)} readOnly voice={false}
              hint={`Total of all ${items.length} product${items.length === 1 ? "" : "s"}. Choose inclusive or exclusive of tax in Products to add GST.`} />
          ) : (
            <Field label="Order amount (₹)" type="number" min={0} step="0.01" voice={false} {...text("amount_total")}
              hint="Enter every product's rate or amount and the total is added up for you." />
          )}
          {unpriced.length > 0 && (
            <p className="text-sm font-medium text-amber-700 sm:col-span-2">
              Not added up: {unpriced.map((n) => `product ${n}`).join(", ")} {unpriced.length === 1 ? "has" : "have"} no rate or amount.
              Enter {unpriced.length === 1 ? "it" : "them"} in Products so the order amount includes every product.
            </p>
          )}
          {!digital && <Field label="Advance received (₹)" type="number" min={0} step="0.01" voice={false} {...text("advance")} />}
        </div>
        {effectiveTotal !== "" && !digital && (
          <p className="mt-2 text-sm text-slate-600">
            Balance: <b>₹{(Number(effectiveTotal || 0) - Number(s.advance || 0)).toLocaleString("en-IN", { maximumFractionDigits: 2 })}</b>
          </p>
        )}
      </Section>

      {!digital && (
      <Section title="Delivery">
        {/* v2.85: priority, delivery instructions and special instructions removed; delivery charges added */}
        <div className="grid gap-3 sm:grid-cols-2 sm:gap-4">
          <Field label="Delivery mode" list="ct360-delivery" placeholder="Courier, transport, pickup…" {...text("delivery_mode")} maxLength={40} />
          <datalist id="ct360-delivery">
            {["Courier", "Transport", "Self pickup", "Own delivery"].map((p) => <option key={p} value={p} />)}
          </datalist>
          <SelectField
            label="Delivery charges"
            name="delivery_charges"
            value={String(s.delivery_charges ?? "")}
            onChange={set("delivery_charges")}
            options={[{ value: "", label: "Choose… (needed before the bill)" }, ...DELIVERY_CHARGES.map(([value, label]) => ({ value, label }))]}
          />
          {OLD_NOTE_FIELDS.filter(([k]) => String(s[k] ?? "").trim() !== "").map(([k, label]) => (
            <div key={k} className="flex items-end gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 sm:col-span-2">
              <div className="min-w-0 flex-1"><TextAreaField label={`${label} (old field — printed on the PDF)`} {...text(k)} maxLength={5000} /></div>
              <button type="button" onClick={() => set(k)("")}
                className="mb-0.5 inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-2 text-xs font-medium text-red-700 ring-1 ring-red-200 hover:bg-red-50"
                aria-label={`Remove ${label}`}>
                <X className="h-3.5 w-3.5" aria-hidden /> Remove
              </button>
            </div>
          ))}
        </div>
      </Section>
      )}
      {digital && (
        <Section title="Notes">
          <TextAreaField label="Notes (optional)" {...text("special_instructions")} maxLength={5000} />
        </Section>
      )}

      {mode === "create" && (
        <Section title={digital ? "Payment received (optional)" : "Advance payment"}>
          <p className="mb-3 text-sm text-slate-600">
            {digital
              ? "If the client has already paid, attach the proof here. Payments can also be added later on the order."
              : "The advance payment proof is needed to submit the order. The order goes to a designer straight away; the payment is checked by the Boss, Accounts, Satish Sir or Lalan Sir."}
          </p>
          {canCredit && !digital && !isOld && (
            <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
              <label className="flex items-start gap-2 text-sm font-medium text-amber-900">
                <input type="checkbox" className="mt-0.5" checked={credit} onChange={(e) => setCredit(e.target.checked)} />
                <span>Payment later (credit order) — regular / credit customer; the order goes through every step without payment</span>
              </label>
              {credit && (
                <div className="mt-2">
                  <Field label="Reason *" name="pay_later_reason" value={creditReason} maxLength={500}
                    placeholder="e.g. regular client, pays monthly" onChange={(e) => setCreditReason(e.target.value)} />
                </div>
              )}
            </div>
          )}
          {!credit && <MultiPaymentFields rows={advance} onChange={setAdvance} idPrefix="adv" />}
        </Section>
      )}

      {mode === "create" && !digital && (
        <Section title="Old order">
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input type="checkbox" className="mt-0.5" checked={isOld} onChange={(e) => setIsOld(e.target.checked)} />
            <span>
              <b>This is an older order being entered now.</b> No 30-minute call timer and no delay alerts; the phone and delivery
              date may be left empty and past dates are allowed.
            </span>
          </label>
          {isOld && (
            <div className="mt-3 grid gap-4 sm:grid-cols-2">
              <Field label="Old order no." name="old_order_no" voice={false} value={oldNo} onChange={(e) => setOldNo(e.target.value)} maxLength={30} />
              <Field label="Old order date" name="old_order_date" type="date" value={oldDate} onChange={(e) => setOldDate(e.target.value)} />
            </div>
          )}
        </Section>
      )}

      {canPickSalesperson && (
        <Section title="Salesperson">
          <SelectField
            label="Order belongs to"
            name="salesperson_id"
            value={salespersonId}
            onChange={setSalespersonId}
            options={[
              ...(isSalesperson ? [{ value: "", label: `Me (${user?.full_name ?? ""})` }] : []),
              ...meta.salespeople.filter((p) => p.id !== user?.id).map((p) => ({ value: String(p.id), label: p.full_name })),
            ]}
          />
        </Section>
      )}

      {mode === "modify" && (
        <Card className="p-5">
          <TextAreaField
            label={spApproved ? "Note (optional)" : "Reason for modification * (at least 10 characters)"}
            name="remarks"
            value={remarks}
            onChange={(e) => setRemarks(e.target.value)}
            maxLength={2000}
            placeholder="e.g. Customer confirmed 1200 pcs on call"
          />
        </Card>
      )}

      <div className="sticky bottom-0 -mx-4 flex flex-wrap justify-end gap-2 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur sm:mx-0 sm:rounded-xl sm:border">
        <Button type="button" variant="ghost" onClick={() => router.back()}>
          Cancel
        </Button>
        {mode === "modify" ? (
          <Button type="submit" loading={saving !== ""}>Save modification</Button>
        ) : (
          <>
            <Button type="button" variant="secondary" loading={saving === "draft"} disabled={saving !== ""} onClick={() => save(null, false)}>
              {mode === "create" ? "Save as draft" : "Save changes"}
            </Button>
            <Button type="submit" loading={saving === "submit"} disabled={saving !== ""}>
              {order?.stage_status === "returned" ? "Save & resubmit" : digital ? "Save & submit" : "Submit for approval"}
            </Button>
          </>
        )}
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
