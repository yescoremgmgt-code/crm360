import { api } from "@/lib/api";

/** v2.90: the Plates board (plate-stage orders after sales review). */
export interface PlateCard {
  order_id: number; order_code: string; customer_name: string; product: string; quantity: number; unit: string;
  delivery_date: string | null; designer_id: number | null; designer: string | null;
  step: string; step_label: string; with_whom: string; sent_back_reason: string | null;
  plate_vendor: string | null; printer: string | null; plate_sent_on: string | null; in_plate_since: string | null;
  final_file_id: number | null; final_file_name: string | null; final_file_type: string | null;
  can_upload: boolean; can_approve: boolean; can_email: boolean;
  // v2.97
  pair: { id: number; order_code: string; customer_name: string } | null;
  products: number; proofs: number; left_to_pair: number;
  edited: boolean; edit_changes: { label: string | null; old: string | null; new: string | null; by: string; at: string }[];
  can_manage: boolean;
  // v2.109: no plate (direct print) and print groups
  no_plate?: boolean;
  can_mark?: boolean;
  product_type?: string; // v2.110: product column
  group?: { lead_id: number; members: { id: number; order_code: string; customer_name: string; product: string; quantity: number; unit: string }[] } | null;
}
export interface PlatesBoard {
  today: string; mine: boolean; total: number;
  steps: { key: string; label: string; count: number }[];
  designers: { id: number; name: string; cards: PlateCard[] }[];
  plate_designers?: { id: number; name: string }[]; // v2.97
  product_types?: string[]; // v2.110: column order (the Products list, then "Other")
}

export interface DesignReviewCard {
  order_id: number;
  order_code: string;
  customer_name: string;
  customer_company: string | null;
  product: string;
  quantity: number;
  unit: string;
  delivery_date: string | null;
  stage: string;
  stage_label: string;
  why: string;
  designer: string | null;
  version_id: number | null;
  version_no: number | null;
  content_type: string | null;
  previewable: boolean;
  is_pdf: boolean;
  approved_by_customer: boolean;
  sent_at: string | null;
}

export interface VendorJob {
  part_of?: string | null; // v2.111: "Part of SO-0341"
  order_id: number;
  order_code: string;
  customer_name: string;
  product: string;
  quantity: number;
  unit: string;
  step: string;
  status: string;
  sent_on: string | null;
  due: string | null;
  due_source: "expected" | "delivery" | null;
  overdue: boolean;
  due_today: boolean;
  version_id: number | null;
  days_at_vendor?: number | null; // v2.32
  old_job?: boolean; // v2.32: old order, or sent date entered more than 3 days late — never warns
}

export interface VendorsBoard {
  today: string;
  warnings_paused?: boolean; // v2.32
  vendors: { id: number; name: string; contact: string | null; services: string[]; jobs: VendorJob[]; open: number; overdue: number }[];
  totals: { vendors: number; busy: number; jobs: number; overdue: number };
}

export interface DesignJob {
  order_id: number;
  order_code: string;
  customer_name: string;
  product: string;
  quantity: number;
  unit: string;
  stage: string;
  stage_label: string;
  status_label: string;
  assigned_at: string | null;
  call_due_at: string | null;
  first_call_at: string | null;
  delivery_date: string | null;
  versions_sent: number;
  rejections: number;
  amount: string | null; // v2.19
  design_for?: string | null; // v2.28
  products_approved?: number;
  products?: number;
  advance: string | null;
  version_id: number | null;
  overdue: boolean;
  waiting_on: string;
  // v2.51: inactive (client not responding)
  inactive?: boolean;
  inactive_at?: string | null;
  inactive_reason?: string | null;
  inactive_auto?: boolean;
  inactive_by?: string | null;
  inactive_days?: number | null;
  approved?: boolean; // v2.59: client approved — in sales review or at plate
  plate_label?: string | null;
  approved_at?: string | null;
}

export interface DesignersBoard {
  today: string;
  designers: { id: number; name: string; jobs: DesignJob[]; active: number; inactive?: number; overdue: number; is_designer: boolean }[];
  can_manage?: boolean; // v2.51
  mine?: boolean; // v2.55: a designer's own board
  can_mark_own?: boolean; // v2.55
  totals: { designers: number; jobs: number; inactive?: number; overdue: number };
}

export interface PlateRow {
  order_id: number;
  order_code: string;
  customer_name: string;
  product: string;
  quantity: number;
  unit: string;
  stage: string;
  stage_label: string;
  plate_status: string;
  plate_label: string;
  plate_vendor: string | null;
  plate_started_at: string | null;
  plate_sent_at: string | null;
  plate_remarks: string | null;
  approved_at: string | null;
  delivery_date: string | null;
}

export interface SalespersonStats {
  total: number;
  draft: number;
  returned: number;
  review: number;
  design: number;
  production: number;
  dispatch: number;
  completed: number;
  cancelled: number;
  old: number;
  open: number;
  value: string | number;
  advance: string | number;
  balance: string | number;
  // v2.12: estimates
  estimates?: number;
  estimates_open?: number;
  estimates_accepted?: number;
  estimates_rejected?: number;
  estimates_expired?: number;
  estimates_converted?: number;
  estimates_value?: string | number;
}

export const boardsService = {
  salespersonStats: () => api<Record<string, SalespersonStats>>("/orders/salesperson-stats"),
  designReviews: () => api<DesignReviewCard[]>("/orders/design-reviews"),
  myPlate: () => api<PlateRow[]>("/orders/my-plate"),
  vendors: () => api<VendorsBoard>("/boards/vendors"),
  designers: () => api<DesignersBoard>("/boards/designers"),
  myDesign: () => api<DesignersBoard>("/boards/my-design"), // v2.55: "My Board" for designers
  plates: () => api<PlatesBoard>("/boards/plates"), // v2.90
  myPlates: () => api<PlatesBoard>("/boards/my-plates"),
};

export const previewUrl = (orderId: number, versionId?: number | null, fileId?: number | null, w?: number) => {
  const q = new URLSearchParams();
  if (versionId) q.set("version", String(versionId));
  if (fileId) q.set("file", String(fileId)); // v2.36: one file of a multi-file proof
  if (w) q.set("w", String(w)); // v2.119: a smaller copy for the on-page view
  const s = q.toString();
  return `/api/orders/${orderId}/design/preview${s ? `?${s}` : ""}`;
};
