import { api } from "@/lib/api";

/** v2.33: our paper held at vendors. No unit for now — quantities are plain numbers. */
export interface PaperType { id: number; name: string; is_active: boolean }

export interface PaperMove {
  id: number; kind: "in" | "return" | "adjust" | "used"; kind_label: string; qty: number; change: number; change_text: string;
  paper_type_id: number; paper_type: string; vendor_id: number; vendor_name: string;
  order: { id: number; code: string; customer_name: string } | null;
  moved_on: string; note: string | null; by: string | null; editable: boolean;
  balance_after?: number; balance_after_text?: string;
}

export interface PaperOverview {
  vendors: { vendor_id: number; vendor_name: string; negative: boolean;
    items: { paper_type_id: number; paper_type: string; balance: number; balance_text: string; last_move: string | null }[] }[];
  types: PaperType[];
}

export interface PaperLedger {
  vendor: { id: number; name: string; phone: string | null };
  balances: { paper_type_id: number; balance: number; balance_text: string }[];
  moves: PaperMove[];
}

export interface PaperUsage {
  start: string; end: string; moves: PaperMove[];
  totals: { vendor_name: string; paper_type: string; qty: number; qty_text: string }[];
}

function qs(p: Record<string, string | number | boolean | null | undefined>) {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  const t = s.toString();
  return t ? `?${t}` : "";
}

export const paperStockService = {
  types: (includeInactive = false) => api<PaperType[]>(`/paper-types${qs({ include_inactive: includeInactive || undefined })}`),
  addType: (name: string) => api<PaperType>("/paper-types", { method: "POST", body: { name } }),
  editType: (id: number, body: { name?: string; is_active?: boolean }) => api<PaperType>(`/paper-types/${id}`, { method: "PATCH", body }),
  overview: () => api<PaperOverview>("/paper-stock"),
  ledger: (vendorId: number, paperTypeId?: number | null) =>
    api<PaperLedger>(`/paper-stock/vendors/${vendorId}${qs({ paper_type_id: paperTypeId })}`),
  usage: (p: { start?: string; end?: string; vendor_id?: number | null; paper_type_id?: number | null }) =>
    api<PaperUsage>(`/paper-stock/usage${qs(p)}`),
  available: (vendorId: number, paperTypeId: number, orderId?: number) =>
    api<{ available: number; available_text: string }>(`/paper-stock/available${qs({ vendor_id: vendorId, paper_type_id: paperTypeId, order_id: orderId })}`),
  addMove: (body: { kind: "in" | "return" | "adjust"; vendor_id: number; paper_type_id: number; qty: string; moved_on?: string | null; note?: string | null }) =>
    api<PaperMove>("/paper-stock/moves", { method: "POST", body }),
  editMove: (id: number, body: { qty?: string; moved_on?: string | null; note?: string | null }) =>
    api<PaperMove>(`/paper-stock/moves/${id}`, { method: "PATCH", body }),
  deleteMove: (id: number) => api(`/paper-stock/moves/${id}`, { method: "DELETE" }),
};

export function fmtQty(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return n.toLocaleString("en-IN", { maximumFractionDigits: 2 });
}
