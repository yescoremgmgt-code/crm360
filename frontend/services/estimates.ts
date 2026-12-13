import { api } from "@/lib/api";
import type { OrderItem } from "@/services/orders";

/** v2.12: estimates (quotations) for customers. No GST. */
export type EstimateStatus = "draft" | "sent" | "accepted" | "rejected" | "expired";

export interface PersonBrief {
  id: number;
  full_name: string;
  username: string;
}

export interface EstimateRow {
  id: number;
  estimate_code: string;
  status: EstimateStatus;
  status_label: string;
  customer_name: string;
  customer_company: string | null;
  customer_phone: string;
  estimate_date: string;
  valid_until: string;
  total: string;
  products: string;
  items_count: number;
  salesperson: PersonBrief | null;
  order_id: number | null;
  order_code: string | null;
  created_at: string;
}

export interface Estimate extends EstimateRow {
  customer_email: string | null;
  address: string | null;
  city: string | null;
  state: string | null;
  subtotal: string;
  discount: string;
  // v2.55: GST (tax_mode null = an older estimate without GST)
  tax_mode?: "inclusive" | "exclusive" | null;
  gstin?: string | null;
  taxable_total?: string | null;
  gst_total?: string | null;
  gst_split?: { intra: boolean; rates: { rate: string; taxable: string; gst: string; cgst: string; sgst: string; igst: string }[] } | null;
  terms: string | null;
  notes: string | null;
  sent_at: string | null;
  decided_at: string | null;
  reject_reason: string | null;
  converted_at: string | null;
  created_by: PersonBrief | null;
  updated_at: string;
  items: OrderItem[];
  can: { edit: boolean; delete: boolean; convert: boolean };
}

export interface EstimateMeta {
  estimate_date: string;
  valid_until: string;
  valid_days: number;
  terms: string | null;
  can_create: boolean;
  sees_all: boolean;
  salespeople: PersonBrief[];
}

export interface EstimateIn {
  salesperson_id?: number | null;
  customer_name?: string | null;
  customer_company?: string | null;
  customer_phone?: string | null;
  customer_email?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  estimate_date?: string | null;
  valid_until?: string | null;
  discount?: string | null;
  tax_mode?: "inclusive" | "exclusive" | null; // v2.55
  gstin?: string | null; // v2.55
  terms?: string | null;
  notes?: string | null;
  items?: OrderItem[];
}

const qs = (p: Record<string, string | number | undefined>) =>
  new URLSearchParams(Object.entries(p).filter(([, v]) => v !== undefined && v !== "").map(([k, v]) => [k, String(v)])).toString();

export const ESTIMATE_TONES: Record<EstimateStatus, "slate" | "blue" | "green" | "red" | "amber"> = {
  draft: "slate",
  sent: "blue",
  accepted: "green",
  rejected: "red",
  expired: "amber",
};

export const estimatesService = {
  meta: () => api<EstimateMeta>("/estimates/meta"),
  list: (p: { q?: string; status?: string; salesperson_id?: number | string; page?: number }) =>
    api<{ items: EstimateRow[]; total: number; page: number; page_size: number }>(`/estimates?${qs(p)}`),
  get: (id: number) => api<Estimate>(`/estimates/${id}`),
  create: (body: EstimateIn) => api<Estimate>("/estimates", { method: "POST", body }),
  update: (id: number, body: EstimateIn) => api<Estimate>(`/estimates/${id}`, { method: "PATCH", body }),
  setStatus: (id: number, status: "draft" | "sent" | "accepted" | "rejected", reason?: string) =>
    api<Estimate>(`/estimates/${id}/status`, { method: "POST", body: { status, reason: reason || null } }),
  convert: (id: number) => api<{ order_id: number; order_code: string }>(`/estimates/${id}/convert`, { method: "POST" }),
  remove: (id: number) => api<{ deleted: boolean }>(`/estimates/${id}`, { method: "DELETE" }),
  pdfUrl: (id: number, download = true) => `/api/estimates/${id}/pdf${download ? "" : "?download=false"}`,
};
