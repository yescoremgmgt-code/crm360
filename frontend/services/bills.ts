import { api, apiUpload } from "@/lib/api";

export type Num = number | string;
export interface StateOpt { code: string; name: string }

export interface BillingProfile {
  business: string;
  business_label: string;
  legal_name: string;
  trade_name: string | null;
  address: string;
  state: string;
  state_code: string;
  gstin: string | null;
  pan: string | null;
  phone: string | null;
  email: string | null;
  bank_name: string | null;
  account_name: string | null;
  account_no: string | null;
  ifsc: string | null;
  branch: string | null;
  upi_id: string | null;
  invoice_prefix: string;
  default_hsn: string | null;
  default_gst: Num;
  terms: string | null;
  estimate_terms?: string | null;
  is_active: boolean;
  // v2.71: the bill's look (copied onto each bill when it is made; missing on older bills = classic)
  theme_design?: "classic" | "modern" | "bold";
  theme_color?: string | null;
  show_bank?: boolean;
  logo_file?: string | null;
  discount_on_total?: boolean; // v2.74: set on the seller copy of bills made from v2.74
}

export interface BusinessRow { key: string; label: string; profile: Partial<BillingProfile> | null }

export interface BillMeta {
  businesses: BusinessRow[];
  states: StateOpt[];
  gst_rates: number[];
  can_make: boolean;
  can_cancel: boolean;
  is_manager: boolean;
  today: string;
}

export interface BillItemIn {
  description: string;
  hsn: string | null;
  quantity: Num;
  unit: string;
  rate: Num | null;
  discount: Num;
  gst_rate: number;
}

export interface BillDraft {
  order_id: number;
  order_code: string;
  existing: { id: number; invoice_no: string } | null;
  business: string;
  customer_name: string;
  customer_company: string | null;
  customer_address: string | null;
  ship_to: string | null;
  customer_gstin: string | null;
  customer_phone: string | null;
  customer_state: string | null;
  items: BillItemIn[];
  /** v2.14: why the bill can't be made yet (order not fully paid), or null */
  blocked?: string | null;
  delivery_charges?: string | null; // v2.85
  needs_delivery_charges?: boolean;
  // v2.54: shown on the bill page only (never printed on the bill)
  order_amount?: string | null;
  received?: string | null;
  verified?: string | null;
  balance?: string | null;
  order_type?: "printing" | "digital";
}

export interface BillIn {
  business: string;
  order_id?: number | null;
  delivery_charges?: string | null; // v2.85: sets the order's delivery charges if it has none
  bill_type?: "printing" | "digital" | null; // v2.88: direct bills
  invoice_date?: string | null;
  customer_name: string;
  customer_company?: string | null;
  customer_address?: string | null;
  customer_gstin?: string | null;
  customer_phone?: string | null;
  customer_state?: string | null;
  ship_to?: string | null;
  notes?: string | null;
  items: (Omit<BillItemIn, "rate"> & { rate: Num })[];
  total_discount?: TotalDiscount | null; // v2.72
}

/** v2.72: discount on the whole bill — ₹ off, % off, or the exact final amount (incl. GST). */
export type TotalDiscount = { mode: "amount" | "percent" | "final"; value: Num };

export interface BillPreview {
  supply_type: "intra" | "inter";
  state_known: boolean;
  lines: { taxable: Num; total: Num; discount?: Num }[];
  discount_total?: Num;
  taxable_total: Num;
  cgst_total: Num;
  sgst_total: Num;
  igst_total: Num;
  round_off: Num;
  grand_total: Num;
  amount_in_words: string;
}

export interface BillItem {
  description: string;
  hsn: string | null;
  quantity: Num;
  unit: string;
  rate: Num;
  discount: Num;
  taxable: Num;
  gst_rate: Num;
  cgst: Num;
  sgst: Num;
  igst: Num;
  total: Num;
}

export interface Bill {
  id: number;
  invoice_no: string;
  source?: string; // v2.98: "crm" | "other" (made in other software)
  original_file_id?: number | null;
  business: string;
  business_label: string;
  invoice_date: string;
  order_id: number | null;
  order_code: string | null;
  seller: BillingProfile;
  customer_name: string;
  customer_company: string | null;
  customer_address: string | null;
  customer_gstin: string | null;
  customer_phone: string | null;
  customer_state: string;
  customer_state_code: string;
  ship_to: string | null;
  supply_type: "intra" | "inter";
  taxable_total: Num;
  cgst_total: Num;
  sgst_total: Num;
  igst_total: Num;
  round_off: Num;
  grand_total: Num;
  amount_in_words: string;
  notes: string | null;
  status: "issued" | "cancelled";
  cancelled_at: string | null;
  cancel_reason: string | null;
  old_invoice_no?: string | null; // v2.87: number before the renumbering
  bill_type?: string; // v2.88
  bill_type_label?: string;
  delivery_charges?: string | null; // v2.91: printed on the bill
  delivery_charges_label?: string | null;
  replaces?: { id: number; invoice_no: string } | null; // v2.86: moved from another business
  replaced_by?: { id: number; invoice_no: string } | null;
  cancelled_by: string | null;
  created_by: string | null;
  created_at: string;
  items: BillItem[];
  can_cancel: boolean;
  edit_info?: BillEditInfo;
  signature?: number | null; // v2.23
}

/** v2.16: editing a bill — who may, the version history and permission requests (after dispatch). */
export interface BillEditInfo {
  edit: { can_edit: boolean; needs_permission: boolean; pending_request: boolean; why: string | null };
  dispatched: boolean;
  version: number;
  edited_at: string | null;
  edited_by: string | null;
  history: { version: number; replaced_at: string; reason: string; by: string | null; grand_total: string | null;
    invoice_date: string | null; customer_name: string | null; items: BillItem[] }[];
  requests: { id: number; by: string | null; reason: string; status: "pending" | "approved" | "refused" | "used";
    created_at: string; decided_at: string | null; decision_note: string | null; can_decide: boolean }[];
  order_amount: string | null;
  order_advance?: string | null; // v2.22
}

export interface BillRow {
  id: number;
  invoice_no: string;
  old_invoice_no?: string | null; // v2.87
  bill_type?: string; // v2.88
  source?: string; // v2.98
  business_label: string;
  invoice_date: string;
  customer_name: string;
  customer_company: string | null;
  order_id: number | null;
  order_code: string | null;
  grand_total: Num;
  status: "issued" | "cancelled";
  created_by: string | null;
}

export interface UnbilledOrder {
  id: number;
  order_code: string;
  customer_name: string;
  product: string;
  quantity: number;
  unit: string;
  stage: string;
  created_at: string;
}

export interface BillQuery { q?: string; business?: string; start?: string; end?: string; status?: string; page?: number; bill_type?: string }

function qs(q: Record<string, unknown>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** v2.98: a bill made in other software, as read from its PDF. */
export interface OtherLine { service?: string | null; description: string; hsn: string | null; quantity: Num | null; unit: string; rate: Num | null; gst_rate: number | null; line_total?: Num | null }
export interface OtherParty { phone: string; name: string; gstin: string | null; address: string | null; city: string | null; orders: number; same_gstin: boolean; last_order: string | null }
export interface OtherRead {
  seller?: string; invoice_no?: string | null; invoice_date?: string | null; customer_name?: string; customer_gstin?: string;
  customer_state?: string; customer_address?: string; customer_phone?: string; items: OtherLine[];
  grand_total?: Num | null; received?: Num | null; balance?: Num | null; errors: string[]; warnings: string[];
  parties: OtherParty[]; salespeople: { id: number; name: string }[];
}
export interface OtherBillIn {
  business: string; invoice_no: string; invoice_date: string; seller?: string | null; salesperson_id?: number | null;
  customer_name: string; customer_phone: string; customer_address?: string | null; customer_gstin?: string | null;
  customer_state?: string | null; notes?: string | null; expected_total?: Num | null;
  items: { service?: string | null; description: string; hsn?: string | null; quantity: Num; unit?: string | null; rate: Num; gst_rate: number }[];
}

export const billsService = {
  // v2.98: bills made in other software
  readOther: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<OtherRead>("/bills/other/read", form);
  },
  recordOther: (file: File, body: OtherBillIn) => {
    const form = new FormData();
    form.append("file", file);
    form.append("payload", JSON.stringify(body));
    return apiUpload<{ bill_id: number; invoice_no: string; order_id: number; order_code: string; grand_total: Num }>("/bills/other", form);
  },
  meta: () => api<BillMeta>("/bills/meta"),
  settings: () => api<{ businesses: BusinessRow[]; states: StateOpt[]; gst_rates: number[]; signature?: number | null; theme_presets?: Record<string, string> }>("/bills/settings"),
  // v2.71: each business's logo
  uploadLogo: (business: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<{ logo_file: string }>(`/bills/logo/${business}`, form);
  },
  removeLogo: (business: string) => api<{ logo_file: null }>(`/bills/logo/${business}`, { method: "DELETE" }),
  uploadSignature: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<{ signature: number | null }>("/bills/signature", form);
  },
  removeSignature: () => api<{ signature: null }>("/bills/signature", { method: "DELETE" }),
  saveSettings: (business: string, body: Partial<BillingProfile>) =>
    api<{ businesses: BusinessRow[]; states: StateOpt[]; gst_rates: number[] }>(`/bills/settings/${business}`, { method: "PUT", body }),
  unbilled: () => api<UnbilledOrder[]>("/bills/unbilled"),
  draft: (orderId: number) => api<BillDraft>(`/bills/draft/${orderId}`),
  // v2.74: "Set bill total" — rates (rounded up) + the discount on the total that make the bill exact
  fitTotal: (body: { business: string; customer_gstin?: string | null; customer_state?: string | null; items: BillIn["items"]; target: Num }) =>
    api<{ rates: string[]; discount: Num; grand_total: Num }>("/bills/fit-total", { method: "POST", body }),
  preview: (body: { business: string; customer_gstin?: string | null; customer_state?: string | null; items: BillIn["items"]; total_discount?: TotalDiscount | null }) =>
    api<BillPreview>("/bills/preview", { method: "POST", body }),
  list: (q: BillQuery = {}) => api<{ items: BillRow[]; total: number; page: number; page_size: number }>(`/bills${qs({ ...q })}`),
  create: (body: BillIn) => api<{ id: number; invoice_no: string }>("/bills", { method: "POST", body }),
  get: (id: number) => api<Bill>(`/bills/${id}`),
  cancel: (id: number, reason: string) => api<Bill>(`/bills/${id}/cancel`, { method: "POST", body: { reason } }),
  edit: (id: number, body: Omit<BillIn, "business" | "order_id"> & { reason: string; business?: string | null; bill_type?: string | null; delivery_charges?: string | null }) =>
    api<{ id: number; invoice_no: string; version: number; moved_from?: number | null }>(`/bills/${id}`, { method: "PUT", body }),
  requestEdit: (id: number, reason: string) =>
    api<{ id: number; status: string }>(`/bills/${id}/edit-request`, { method: "POST", body: { reason } }),
  decideRequest: (requestId: number, approve: boolean, note?: string) =>
    api<{ id: number; status: string }>(`/bill-edit-requests/${requestId}/decide`, { method: "POST", body: { approve, note: note || null } }),
};

/** ₹ with Indian grouping, always two decimals. */
export function rupees(v: Num | null | undefined): string {
  const n = Number(v ?? 0);
  return "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
