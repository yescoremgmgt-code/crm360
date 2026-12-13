import { api } from "@/lib/api";

/** v2.46: Design Analytics — graphic + video jobs, counted live. */
export interface Tally {
  total: number; designs?: number; approved: number; pending: number; with_client: number; rejected: number;
  internal_rejections: number; client_rejections: number; posted: number; left_to_post: number;
  approval_pct: number | null; first_time_pct: number | null;
}
export interface DAFilters { start?: string; end?: string; kind?: string; client_id?: number | null; category?: string; status?: string; person_id?: number | null }
export interface DesignAnalyticsData {
  filters: DAFilters; cards: Tally;
  clients: (Tally & { client_id: number | null; client: string; categories: (Tally & { category: string; label: string })[] })[];
  categories: (Tally & { category: string; label: string })[];
  people: (Tally & { person_id: number; person: string; kinds: string[] })[];
  months: (Tally & { month: string; label: string })[];
  jobs: { id: number; code: string; kind: "graphic" | "video"; posts?: number; title: string; client: string; category: string; job_date: string;
    status: string; status_label: string; person: string; assignee: string; internal_rejections: number; client_rejections: number;
    posted_on: string | null; posted_platform: string | null }[];
  jobs_total: number;
  options: { clients: { id: number; name: string }[]; people: { id: number; name: string }[]; categories: Record<string, string>; statuses: Record<string, string> };
  is_boss: boolean;
}

export function daQuery(f: DAFilters): string {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  const t = s.toString();
  return t ? `?${t}` : "";
}

export const designAnalyticsService = {
  get: (f: DAFilters) => api<DesignAnalyticsData>(`/design-analytics${daQuery(f)}`),
  excelUrl: (f: DAFilters) => `/api/design-analytics/report.xlsx${daQuery(f)}`,
  pdfUrl: (f: DAFilters) => `/api/design-analytics/report.pdf${daQuery(f)}`,
};
