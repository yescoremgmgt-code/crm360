import { api, apiUpload } from "@/lib/api";
import type { AdEntry, AdStatement } from "@/services/adAccounts";

/** v2.39: digital marketing deliverables (YCE Network). */
type Money = string | number;
export type ItemKind = "post" | "reel" | "blog" | "shoot" | "seo";
interface Ref { id: number; name: string }

export interface MkClient {
  id: number; name: string; phone: string | null; business: string | null; city: string | null; note: string | null;
  is_active: boolean; handlers: MkHandler[];
}
export type Area = "social" | "ads" | "seo" | "blogs" | "shoots";
export interface MkHandler { area: Area; label: string; user: Ref | null }
export const KIND_AREA: Record<ItemKind, Area> = { post: "social", reel: "social", blog: "blogs", shoot: "shoots", seo: "seo" };
export interface MkProgress { kind: ItemKind; label: string; planned: number | null; done: number }
export interface MkFundsBrief { balance: Money; alert_below: Money; low: boolean; to_collect?: Money } // v2.102
export interface MkDashRow extends MkClient { has_plan: boolean; progress: MkProgress[]; behind: boolean; campaigns: number; ad_spent: Money; ad_budget: Money; funds: MkFundsBrief | null }
export interface MkDashboard { month: string; clients: MkDashRow[]; is_boss: boolean; me: number; team: Ref[]; low_funds: number }

export interface MkPlan {
  id: number; effective_from: string; posts: number; reels: number; blogs: number; shoots: number; platforms: string[];
  seo_scope: "none" | "gmb" | "website" | "both"; seo_label: string; keywords: string[]; ads_platforms: string[]; note: string | null;
}
export interface MkItem { id: number; kind: ItemKind; kind_label: string; done_on: string; platform: string | null; title: string | null; link: string | null; note: string | null; done_by: Ref | null }
export interface MkMetric { id?: number; metric: string; target: Money | null; achieved: Money; percent?: number | null; cost_per?: Money | null }
export interface MkCampaign {
  id: number; platform: "meta" | "google"; platform_label: string; name: string; objective: string | null; budget: Money; spent: Money; left?: Money; // v2.102: budget − spent
  start_date: string | null; end_date: string | null; note: string | null; month: string; metrics: MkMetric[];
}
export interface MkClientMonth {
  client: MkClient; month: string; plan: MkPlan | null; funds: MkFundsBrief | null; progress: MkProgress[]; items: MkItem[]; campaigns: MkCampaign[];
  plan_history: { effective_from: string; summary: string }[]; can_manage: boolean; can_edit_client: boolean; my_areas: Area[]; areas: Record<Area, string>;
  options: { platforms: string[]; seo_scopes: Record<string, string>; ad_platforms: Record<string, string>; metrics: string[]; kinds: Record<ItemKind, string> };
}

export interface ClientInput {
  name: string; phone: string | null; business: string | null; city: string | null; note: string | null; is_active: boolean;
  handlers: Partial<Record<Area, number | null>>;
}
export interface MkFunds extends AdStatement {
  entries: (AdEntry & { from_campaign: number | null; can_edit: boolean })[];
  settings: { opening_balance: string; alert_below: string; default_fee: string | null };
  low: boolean; is_boss: boolean; options: { modes: Record<string, string>; platforms: Record<string, string> };
}

export interface MkJob {
  id: number; code: string; kind: "graphic" | "video"; posts?: number; title: string; category: string | null; category_label: string;
  job_date: string; status: string; status_label: string; editor: string | null;
  internal_rejections: number; client_rejections: number;
  posted_on: string | null; posted_platform: string | null; posted_link: string | null;
  files: { id: number; name: string; content_type: string; inline: boolean; url: string }[];
}
export interface MkClientJobs {
  ready: MkJob[]; posted: MkJob[]; in_progress: MkJob[];
  counts: { approved: number; posted: number; left: number; in_progress: number };
  can_post: boolean; platforms: string[];
}

export interface PlanInput {
  effective_from: string; posts: number; reels: number; blogs: number; shoots: number; platforms: string[];
  seo_scope: string; keywords: string[]; ads_platforms: string[]; note?: string | null;
}
export interface ItemInput { kind: ItemKind; done_on: string; platform?: string | null; title?: string | null; link?: string | null; note?: string | null }
export interface CampaignInput {
  month: string; platform: "meta" | "google"; name: string; objective?: string | null; budget: string; spent: string;
  start_date?: string | null; end_date?: string | null; note?: string | null;
  metrics: { id?: number; metric: string; target: string | null; achieved: string }[];
}

const q = (p: object) => {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  const t = s.toString();
  return t ? `?${t}` : "";
};

export const marketingService = {
  dashboard: (p: { month?: string; person?: number | null; q?: string; low_funds?: boolean }) => api<MkDashboard>(`/marketing${q(p)}`),
  team: () => api<Ref[]>("/marketing/team"),
  adClients: () => api<{ id: number; name: string; business: string | null; phone: string | null; city: string | null; handled_by_id: number | null }[]>("/marketing/ad-clients"),
  addClient: (body: ClientInput) => api<MkClient>("/marketing/clients", { method: "POST", body }),
  editClient: (id: number, body: ClientInput) =>
    api<MkClient>(`/marketing/clients/${id}`, { method: "PATCH", body }),
  client: (id: number, month?: string) => api<MkClientMonth>(`/marketing/clients/${id}${q({ month })}`),
  savePlan: (id: number, body: PlanInput) => api(`/marketing/clients/${id}/plan`, { method: "PUT", body }),
  addItem: (id: number, body: ItemInput) => api<MkItem>(`/marketing/clients/${id}/items`, { method: "POST", body }),
  editItem: (id: number, itemId: number, body: ItemInput) => api<MkItem>(`/marketing/clients/${id}/items/${itemId}`, { method: "PATCH", body }),
  deleteItem: (id: number, itemId: number) => api(`/marketing/clients/${id}/items/${itemId}`, { method: "DELETE" }),
  saveCampaign: (id: number, campaignId: number | null, body: CampaignInput) =>
    campaignId ? api<MkCampaign>(`/marketing/clients/${id}/campaigns/${campaignId}`, { method: "PUT", body })
      : api<MkCampaign>(`/marketing/clients/${id}/campaigns`, { method: "POST", body }),
  deleteCampaign: (id: number, campaignId: number) => api(`/marketing/clients/${id}/campaigns/${campaignId}`, { method: "DELETE" }),
  // v2.44: funds (merged Ad Accounts)
  funds: (id: number) => api<MkFunds>(`/marketing/clients/${id}/funds`),
  fundsSettings: (id: number, body: { opening_balance?: string; alert_below?: string; default_fee?: string | null }) =>
    api(`/marketing/clients/${id}/funds/settings`, { method: "PUT", body }),
  fundsAdd: (id: number, form: FormData) => apiUpload<{ id: number }>(`/marketing/clients/${id}/funds/entries`, form),
  fundsEdit: (id: number, entryId: number, form: FormData) => apiUpload<{ id: number }>(`/marketing/clients/${id}/funds/entries/${entryId}/edit`, form),
  fundsDelete: (id: number, entryId: number, reason: string) =>
    api(`/marketing/clients/${id}/funds/entries/${entryId}/delete`, { method: "POST", body: { reason } }),
  fundsPdfUrl: (id: number, download = false) => `/api/marketing/clients/${id}/funds/statement.pdf${download ? "?download=true" : ""}`,
  byAdClient: (adClientId: number) => api<{ client_id: number | null }>(`/marketing/by-ad-client/${adClientId}`),
  // v2.46: designs and videos from Graphic / Video Jobs
  clientJobs: (id: number) => api<MkClientJobs>(`/marketing/clients/${id}/jobs`),
  markPosted: (id: number, jobId: number, body: { posted_on: string; platform?: string | null; link?: string | null }) =>
    api<MkClientJobs>(`/marketing/clients/${id}/jobs/${jobId}/posted`, { method: "POST", body }),
  unpost: (id: number, jobId: number) => api<MkClientJobs>(`/marketing/clients/${id}/jobs/${jobId}/unpost`, { method: "POST" }),
  reportUrl: (id: number, month: string, download = false) => `/api/marketing/clients/${id}/report.pdf${q({ month, download: download || undefined })}`,
  // v2.101: any dates
  reportRangeUrl: (id: number, start: string, end: string, download = false) =>
    `/api/marketing/clients/${id}/report.pdf${q({ start, end, download: download || undefined })}`,
};

export function thisMonth(): string {
  return new Date().toLocaleDateString("en-CA").slice(0, 7);
}

export function monthLabel(m: string): string {
  const [y, mo] = m.slice(0, 7).split("-").map(Number);
  return new Date(y, mo - 1, 1).toLocaleDateString("en-IN", { month: "long", year: "numeric" });
}

export function shiftMonth(m: string, by: number): string {
  const [y, mo] = m.slice(0, 7).split("-").map(Number);
  const d = new Date(y, mo - 1 + by, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

/** "Ads: Hitesh · Posts & Reels: Aditi 1" — one person over every area reads simply "Aditi 1". */
export function handlersText(h: MkHandler[]): string {
  const set = h.filter((x) => x.user);
  if (set.length === 0) return "not assigned";
  const ids = new Set(set.map((x) => x.user!.id));
  if (ids.size === 1 && set.length === h.length) return set[0].user!.name;
  return set.map((x) => `${x.label}: ${x.user!.name}`).join(" · ");
}

export const inr = (v: Money | null | undefined) => `₹${Number(v ?? 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
export const num = (v: Money | null | undefined) => Number(v ?? 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });
