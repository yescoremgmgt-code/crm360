import { api, apiUpload } from "@/lib/api";

export type Num = number | string | null;
export interface Option { key: string; label: string }
export interface Totals { leads: number; spend: Num; cpl: Num }
export interface Group extends Totals { key: string; label: string }

export interface LeadConfig {
  can_view: boolean;
  is_boss: boolean;
  is_reporter: boolean;
  due_time: string;
  enabled: boolean;
  today: string;
  /** Daily reporting started on this day; earlier days are past records. */
  tracking_start: string;
  /** Each report window runs from this time to the same time next day (e.g. "10:00"). */
  cutoff_time: string;
  /** Start date of the newest window that has ended (the report to fill now). */
  latest_complete: string;
  businesses: Option[];
  platforms: Option[];
  reporters: string[];
}

export interface LeadRow {
  id?: number;
  business: string;
  business_label?: string;
  platform: string;
  platform_label?: string;
  leads: number;
  spend: Num;
  cpl?: Num;
  note: string | null;
}

export type LeadStatus = "submitted" | "late" | "missing" | "pending" | "past" | "none";

export interface LeadReport {
  report_date: string;
  period_label: string;
  period_start: string;
  period_end: string;
  status: LeadStatus;
  status_label: string;
  due_at: string;
  can_edit: boolean;
  /** Can the reporter still correct this day himself? (Boss: if not, "Unlock for correction".) */
  reporter_can_correct: boolean;
  exists: boolean;
  rows: LeadRow[];
  totals: Totals;
  by_platform: Group[];
  by_business: Group[];
  remarks: string | null;
  submitted_by: { id: number; full_name: string } | null;
  submitted_at: string | null;
  updated_by: { id: number; full_name: string } | null;
  updated_at: string | null;
  unlocked_until: string | null;
  screenshot: { name: string; size: number } | null;
  funds?: LeadFund[]; // v2.56
  fund_pairs?: FundPair[]; // v2.56: last funds of every Business + Platform before this day
}

/** v2.56: ad funds of one Business + Platform on a report. */
export interface LeadFund {
  business: string; platform: string; business_label: string; platform_label: string;
  opening: Num; previous: Num; previous_date: string | null; days: number;
  added: Num; available: Num; used: Num; leads: number; cpl: Num;
}
export interface FundPair {
  business: string; platform: string; business_label: string; platform_label: string;
  previous: Num; previous_date: string | null;
}
export interface FundIn { business: string; platform: string; available: number; added: number; opening?: number | null }
export const NO_LEADS_NOTE = "Funds used — no leads";

export interface LeadDay extends Totals {
  report_date: string;
  period_label: string;
  status: LeadStatus;
  status_label: string;
  platforms: Record<string, { leads: number; spend: Num; cpl: Num }>;
  submitted_by: string | null;
  submitted_at: string | null;
  zero_lead_spend: boolean;
}

export interface LeadHistory {
  start: string;
  end: string;
  days: LeadDay[];
  totals: Totals;
  by_platform: Group[];
  by_business: Group[];
  submitted_days: number;
  late_days: number;
  missing_days: number;
  past_days: number;
  tracking_start: string;
}

export interface ImportPreviewDay extends Totals {
  report_date: string;
  period_label: string;
  rows: number;
  exists: boolean;
  data: LeadRow[];
}
export interface ImportPreview {
  days: ImportPreviewDay[];
  errors: string[];
  error_count: number;
  new_days: number;
  skipped_days: number;
  totals: Totals;
}

export interface LeadOverview {
  report_date: string;
  period_label: string;
  status: LeadStatus;
  status_label: string;
  due_at: string;
  totals: Totals;
  by_platform: Group[];
  due_time: string;
  reporters: string[];
  can_edit: boolean;
}

export const leadReportsService = {
  config: () => api<LeadConfig>("/lead-reports/config"),
  overview: () => api<LeadOverview>("/lead-reports/overview"),
  history: (start: string, end: string) => api<LeadHistory>(`/lead-reports/history?start=${start}&end=${end}`),
  get: (day: string) => api<LeadReport>(`/lead-reports/${day}`),
  save: (day: string, rows: LeadRow[], remarks: string | null, funds: FundIn[] = []) =>
    api<LeadReport>(`/lead-reports/${day}`, { method: "PUT", body: { rows, remarks, funds } }),
  fundPairs: () => api<FundPair[]>("/lead-reports/funds/pairs"), // v2.56
  fundsExportUrl: (start: string, end: string) => `/api/lead-reports/funds/export?start=${start}&end=${end}`,
  unlock: (day: string) => api<LeadReport>(`/lead-reports/${day}/unlock`, { method: "POST" }),
  moveDate: (day: string, newDate: string, reason: string) =>
    api<LeadReport>(`/lead-reports/${day}/move`, { method: "POST", body: { new_date: newDate, reason } }),
  uploadScreenshot: (day: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<LeadReport>(`/lead-reports/${day}/screenshot`, form);
  },
  screenshotUrl: (day: string) => `/api/lead-reports/${day}/screenshot`,
  exportUrl: (start: string, end: string) => `/api/lead-reports/export?start=${start}&end=${end}`,
  settings: () => api<LeadSettings>("/settings/lead-reports"),
  saveSettings: (body: { due_time?: string; cutoff_time?: string; enabled?: boolean; tracking_start?: string }) =>
    api<LeadSettings>("/settings/lead-reports", { method: "PUT", body }),
  templateUrl: () => "/api/lead-reports/import/template",
  importPreview: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<ImportPreview>("/lead-reports/import/preview", form);
  },
  importCommit: (days: { report_date: string; rows: LeadRow[] }[]) =>
    api<{ saved_days: number; skipped_days: number; totals: Totals }>("/lead-reports/import", { method: "POST", body: { days } }),
};

const INR = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
export const n = (v: Num | undefined): number | null => (v === null || v === undefined || v === "" ? null : Number(v));
export function rupees(v: Num | undefined): string {
  const x = n(v);
  return x === null ? "—" : `₹${INR.format(x)}`;
}
/** Cost per lead for display: free leads (no spend) show "Free", spend without leads shows "No leads". */
export function cplText(spend: Num | undefined, leads: number | null | undefined, cpl?: Num): string {
  const s = n(spend) ?? 0;
  if (!leads) return s > 0 ? "No leads" : "—";
  if (s === 0) return "Free";
  const c = n(cpl ?? null);
  return rupees(c ?? s / leads);
}
export function isoDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
export function dayLabel(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
}
export interface LeadSettings { due_time: string; cutoff_time: string; enabled: boolean; tracking_start: string; reporters: string[] }

export const STATUS_TONE: Record<LeadStatus, "green" | "amber" | "red" | "slate" | "navy"> = {
  submitted: "green", late: "amber", missing: "red", pending: "slate", past: "navy", none: "slate",
};
