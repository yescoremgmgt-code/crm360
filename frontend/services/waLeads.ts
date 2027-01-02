import { api } from "@/lib/api";

/** v2.117: WhatsApp Leads (phase 1) — enquiries received from MSG91. */
export interface WaLead {
  id: number; phone: string; name: string | null; status: string; status_label: string;
  first_message_at: string; last_message_at: string; message_count: number;
  first_number: string | null; first_number_label: string | null; last_number: string | null; first_text: string | null;
  ad_id: string | null; ad_headline: string | null; ad_source_url: string | null; has_click_id: boolean;
  // v2.118
  marked_by?: string | null; marked_at?: string | null; meta?: { action: string; status: string; status_label: string } | null;
}
export interface MetaJob {
  id: number; lead_id: number; action: string; action_label: string; status: string; status_label: string; attempts: number;
  last_error: string | null; response: unknown; fbtrace_id: string | null; event_id: string | null;
  created_at: string; sent_at: string | null; next_try_at: string | null; requested_by: string | null;
  lead_name: string | null; lead_phone: string | null;
}
export interface MetaReady { doctor: boolean; printer: boolean; missing: string[] }
export interface MetaJobList {
  items: MetaJob[]; total: number; page: number; page_size: number; counts: Record<string, number>;
  statuses: Record<string, string>; ready: MetaReady; can_retry: boolean; pending: number;
}
export interface MetaSendResult { tried: number; sent: number; failed: number; not_reportable: number; left: number; waiting_keys: number }
export interface WaMessage {
  id: number; uuid: string | null; number: string | null; number_label: string | null; customer_name: string | null;
  content_type: string | null; text: string | null; caption: string | null; button: unknown; interactive: unknown;
  location: { latitude?: unknown; longitude?: unknown } | null; media_filename: string | null; media_status: string;
  media_type: string | null; media_size: number | null; media_error: string | null; media_link: string | null;
  referral: Record<string, unknown> | null; sent_at: string | null; received_at: string; event_id: number | null;
}
export interface WaLeadDetail extends WaLead {
  referral: Record<string, unknown> | null; ctwa_clid: string | null; messages: WaMessage[];
  history: { at: string; by: string | null; old: string | null; new: string | null; old_label: string | null; new_label: string | null; note: string | null }[];
  meta_calls: MetaJob[]; can_mark: boolean; can_retry: boolean;
}
export interface WaLeadList {
  items: WaLead[]; total: number; page: number; page_size: number;
  counts: Record<string, number>; statuses: Record<string, string>;
  numbers: { number: string; label: string | null }[]; ads: { ad_id: string; headline: string | null; leads: number }[];
  errors: number; can_manage: boolean; webhook_ready: boolean; can_mark: boolean; meta_ready: MetaReady; meta_pending: number;
}
export interface WaEvent {
  id: number; received_at: string; uuid: string | null; status: string; error: string | null; attempts: number;
  lead_id: number | null; content_type: string | null; customer: string | null; has_referral: boolean;
  payload: unknown; raw_text: string | null;
}
export interface WaEventList {
  items: WaEvent[]; total: number; page: number; page_size: number; counts: Record<string, number>; can_manage: boolean;
}
export interface WaFilters {
  search?: string; status?: string; number?: string; ad?: string; date_from?: string; date_to?: string; page?: number;
}

export function waQuery(f: WaFilters): string {
  const p = new URLSearchParams();
  Object.entries(f).forEach(([k, v]) => { if (v !== undefined && v !== null && String(v) !== "") p.set(k, String(v)); });
  return p.toString();
}

export const waLeadsService = {
  list: (f: WaFilters) => api<WaLeadList>(`/wa-leads?${waQuery(f)}`),
  get: (id: number) => api<WaLeadDetail>(`/wa-leads/${id}`),
  events: (status: string, page: number) => api<WaEventList>(`/wa-leads/events?${waQuery({ status, page })}`),
  mark: (leadIds: number[], status: "doctor" | "printer" | "other", note?: string) =>
    api<{ ok: boolean; queued: number }>("/wa-leads/mark", { method: "POST", body: { lead_ids: leadIds, status, note: note || null } }),
  metaLog: (status: string, page: number) => api<MetaJobList>(`/wa-leads/meta-log?${waQuery({ status, page })}`),
  metaRetry: (id: number) => api<MetaSendResult>(`/wa-leads/meta-log/${id}/retry`, { method: "POST", body: {} }),
  /** v2.120: nothing goes to Meta by itself — this sends the marked leads' calls not sent yet (all, or these leads) */
  metaSend: (leadIds?: number[]) => api<MetaSendResult>("/wa-leads/meta-send", { method: "POST", body: { lead_ids: leadIds ?? null } }),
  reprocess: (id: number) => api<{ status: string; error?: string | null; lead_id?: number | null }>(`/wa-leads/events/${id}/reprocess`, { method: "POST", body: {} }),
};
