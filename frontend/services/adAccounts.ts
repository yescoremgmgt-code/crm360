import { api, apiUpload } from "@/lib/api";

/** v2.18: Ad Accounts — YCE Network clients whose ads we run. */
export type BalanceStatus = "advance" | "owes" | "settled";
export type EntryKind = "spend" | "payment" | "fee";

export interface AdClient {
  id: number; name: string; business_name: string | null; phone: string | null; city: string | null;
  business_type: string | null; handled_by_id: number | null; handled_by: string | null;
  opening_balance: string; default_fee: string | null; notes: string | null; is_active: boolean;
  total_spend: string; total_paid: string; total_fee: string; balance: string; balance_status: BalanceStatus; to_collect?: string; // v2.102
}
export interface AdEntry {
  id: number; client_id: number; kind: EntryKind; kind_label: string; entry_date: string; period_to: string | null;
  platform: string | null; platform_label: string | null; campaign: string | null; amount: string;
  mode: string | null; mode_label: string | null; reference: string | null; description: string | null; note: string | null;
  file_name: string | null; file_url: string | null; added_by: string | null; created_at: string | null; edited: boolean;
  running_balance: string | null;
}
export interface PlatformTotal { platform: string; label: string; amount: string }
export interface AdHistory {
  id: number; entry_id: number | null; action: string; before: Record<string, unknown> | null;
  after: Record<string, unknown> | null; reason: string | null; user_name: string | null; created_at: string;
}
export interface AdStatement {
  client: AdClient;
  entries: AdEntry[];
  period: { start: string | null; end: string | null; opening: string; closing: string; spend: string; paid: string; fee: string;
    by_platform: PlatformTotal[] };
  history: AdHistory[];
}
export interface AdSummary {
  spend: string; paid: string; fee: string; by_platform: PlatformTotal[];
  clients_owe_total: string; clients_owe_count: number; advance_total: string; advance_count: number; clients: number;
}
export interface AdOptions {
  kinds: Record<EntryKind, string>; platforms: Record<string, string>; modes: Record<string, string>;
  people: { id: number; full_name: string }[];
}
export interface ClientForm {
  name: string; business_name?: string | null; phone?: string | null; city?: string | null; business_type?: string | null;
  handled_by_id?: number | null; opening_balance?: string | null; default_fee?: string | null; notes?: string | null;
  is_active?: boolean;
}

const qs = (p: Record<string, string | number | boolean | null | undefined>) => {
  const s = new URLSearchParams(Object.entries(p).filter(([, v]) => v !== undefined && v !== null && v !== "" && v !== false)
    .map(([k, v]) => [k, String(v)])).toString();
  return s ? `?${s}` : "";
};

export const adsService = {
  me: () => api<{ allowed: boolean; is_boss: boolean }>("/ads/me"),
  options: () => api<AdOptions>("/ads/options"),
  summary: (start?: string, end?: string) => api<AdSummary>(`/ads/summary${qs({ start, end })}`),
  clients: (q?: string, includeInactive = false) => api<AdClient[]>(`/ads/clients${qs({ q, include_inactive: includeInactive })}`),
  createClient: (body: ClientForm) => api<{ id: number }>("/ads/clients", { method: "POST", body }),
  updateClient: (id: number, body: Partial<ClientForm>) => api<{ id: number }>(`/ads/clients/${id}`, { method: "PUT", body }),
  statement: (id: number, f: { start?: string; end?: string; platform?: string; kind?: string } = {}) =>
    api<AdStatement>(`/ads/clients/${id}${qs(f)}`),
  pdfUrl: (id: number, start?: string, end?: string, download = true) =>
    `/api/ads/clients/${id}/statement.pdf${qs({ start, end, download: download ? undefined : "false" })}`,
  addEntry: (clientId: number, form: FormData) => apiUpload<{ id: number }>(`/ads/clients/${clientId}/entries`, form),
  editEntry: (entryId: number, form: FormData) => apiUpload<{ id: number }>(`/ads/entries/${entryId}/edit`, form),
  deleteEntry: (entryId: number, reason: string) =>
    api<{ deleted: boolean }>(`/ads/entries/${entryId}/delete`, { method: "POST", body: { reason } }),
};

/** ₹12,34,567.50 (Indian grouping); whole rupees shown without .00 */
export function inr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  return "₹" + Math.abs(n).toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 });
}

/** "₹1,700 due" / "₹2,500 advance" / "Settled" */
export function balanceText(v: string | number): string {
  const n = Number(v);
  if (n < 0) return `${inr(n)} due`;
  if (n > 0) return `${inr(n)} advance`;
  return "Settled";
}

export function balanceTone(v: string | number): "red" | "green" | "slate" {
  const n = Number(v);
  return n < 0 ? "red" : n > 0 ? "green" : "slate";
}
