import { api } from "@/lib/api";

export interface PipelineCard {
  id: number;
  order_code: string;
  stage: string;
  stage_status: string;
  status_label: string;
  priority: string;
  customer_name: string;
  customer_company: string | null;
  city: string | null;
  product: string;
  quantity: number;
  unit: string;
  delivery_date: string | null;
  salesperson: string | null;
  designer: string | null;
  stage_entered_at: string | null;
  hours_in_stage: number;
  target_hours: number | null;
  delayed: boolean;
  delivery_overdue: boolean;
}

export interface Pipeline {
  columns: { stage: string; label: string; target_hours: number | null; orders: PipelineCard[] }[];
  open: number;
  delayed: number;
  delivery_overdue: number;
  completed_last_7_days: number;
  targets: Record<string, number>;
  generated_at: string;
  warnings_paused?: boolean; // v2.32
}

export interface OrderReport {
  start: string;
  end: string;
  generated_at: string;
  targets: Record<string, number>;
  summary: {
    submitted: number;
    completed: number;
    cancelled: number;
    open_now: number;
    delayed_now: number;
    avg_lead_days: number | null;
    on_time_delivery_percent: number | null;
    delivered_late: number;
  };
  stage_times: {
    stage: string;
    label: string;
    passed: number;
    avg_hours: number | null;
    max_hours: number | null;
    target_hours: number | null;
    within_target_percent: number | null;
    in_stage_now: number;
    delayed_now: number;
  }[];
  calls: {
    designer: string;
    assigned: number;
    on_time: number;
    late: number;
    missed: number;
    waiting: number;
    on_time_percent: number | null;
    avg_minutes_to_call: number | null;
  }[];
  design: {
    designer: string;
    orders: number;
    versions_sent: number;
    approved: number;
    rejected: number;
    pending: number;
    versions_per_order: number | null;
    first_time_approval_percent: number | null;
    extra_permissions_used: number;
  }[];
  vendors: {
    vendor: string;
    process: string;
    jobs: number;
    finished: number;
    open: number;
    avg_days: number | null;
    oldest_open_days: number | null;
    qty_sent: number;
    qty_rejected: number;
  }[];
  salespeople: {
    salesperson: string;
    submitted: number;
    returned_by_management: number;
    completed: number;
    open: number;
    cancelled: number;
  }[];
  delayed: PipelineCard[];
}

export interface OrderWarnings {
  paused: boolean;
  paused_at: string | null;
  paused_by: string | null;
  resumed_at: string | null;
}

export interface StageTargets {
  hours: Record<string, number>;
  defaults: Record<string, number>;
  labels: Record<string, string>;
}

const q = (p: Record<string, string>) => new URLSearchParams(p).toString();

export const orderReportsService = {
  pipeline: () => api<Pipeline>("/orders/pipeline"),
  report: (start: string, end: string) => api<OrderReport>(`/orders/reports?${q({ start, end })}`),
  /** Download link (the session cookie is sent; access is checked on the server). */
  exportUrl: (start: string, end: string, format: "xlsx" | "csv", section?: string) =>
    `/api/orders/reports/export?${q({ start, end, format, ...(section ? { section } : {}) })}`,
  targets: () => api<StageTargets>("/settings/order-targets"),
  /** v2.32: the Boss's "pause order warnings" switch. */
  warnings: () => api<OrderWarnings>("/settings/order-warnings"),
  setWarnings: (paused: boolean) => api<OrderWarnings>("/settings/order-warnings", { method: "PUT", body: { paused } }),
  saveTargets: (hours: Record<string, number>) =>
    api<{ hours: Record<string, number> }>("/settings/order-targets", { method: "PUT", body: { hours } }),
};

/** "3 h", "2 d 4 h" */
export function formatHours(h: number | null | undefined): string {
  if (h === null || h === undefined) return "—";
  if (h < 1) return `${Math.round(h * 60)} min`;
  if (h < 24) return `${Math.round(h)} h`;
  const d = Math.floor(h / 24);
  const r = Math.round(h - d * 24);
  return r ? `${d} d ${r} h` : `${d} d`;
}
