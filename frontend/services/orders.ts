import { api, apiPutBytes, apiUpload } from "@/lib/api";
import type { UserBrief } from "@/types";

export type OrderPriority = "normal" | "high" | "urgent";
export type DesignType = "new_design" | "customer_artwork" | "repeat_order";

/** The editable fields of a sales order (all optional on the wire). */
/** v2.12: one product of a sales order or an estimate. */
export interface OrderItem {
  position?: number;
  product: string;
  product_details: string | null;
  finished_size: string | null;
  quantity: number;
  unit: string;
  paper_type: string | null;
  gsm: string | null;
  paper_size: string | null;
  printing_colours: string | null;
  printing_sides: string | null;
  lamination: string | null;
  lamination_sides?: string | null; // v2.65: "Single side" / "Double side"
  finishing: string | null;
  file_options: string[];
  rate: string | number | null;
  amount: string | number | null;
  /** v2.14: sales orders only */
  gst_rate?: string | number | null;
  taxable?: string | number | null;
  gst?: string | number | null;
  line_total?: string | number | null;
}

export type TaxMode = "inclusive" | "exclusive";

export interface OrderFields {
  tax_mode?: TaxMode | null;
  items?: OrderItem[] | null;
  rate?: string | number | null;
  amount_total?: string | number | null;
  advance?: string | number | null;
  priority?: OrderPriority | null;
  customer_name?: string | null;
  customer_company?: string | null;
  customer_phone?: string | null;
  customer_alt_phone?: string | null;
  customer_email?: string | null;
  billing_address?: string | null;
  shipping_address?: string | null;
  city?: string | null;
  state?: string | null;
  pincode?: string | null;
  gstin?: string | null;
  product?: string | null;
  product_details?: string | null;
  finished_size?: string | null;
  quantity?: number | null;
  unit?: string | null;
  paper_type?: string | null;
  gsm?: string | null;
  paper_size?: string | null;
  printing_colours?: string | null;
  printing_sides?: string | null;
  lamination?: string | null;
  lamination_sides?: string | null;
  finishing?: string | null;
  file_options?: string[] | null;
  design_type?: DesignType | null;
  design_requirements?: string | null;
  reference_order_code?: string | null;
  delivery_date?: string | null;
  delivery_mode?: string | null;
  delivery_charges?: string | null; // v2.85
  delivery_instructions?: string | null;
  special_instructions?: string | null;
}

export interface OrderListItem {
  id: number;
  order_code: string;
  is_old?: boolean;
  stage: string;
  stage_status: string;
  stage_label: string;
  status_label: string;
  priority: OrderPriority;
  customer_name: string;
  customer_company: string | null;
  customer_phone: string;
  city: string | null;
  product: string;
  quantity: number;
  unit: string;
  delivery_date: string | null;
  salesperson: UserBrief;
  designer: UserBrief | null;
  submitted_at: string | null;
  order_date?: string | null; // v2.33.1: bill / sales order date for old orders, else the day it was made
  pay_later?: boolean; // v2.37: credit order
  pay_due?: Money | null;
  pay_later_reason?: string | null;
  inactive_at?: string | null; // v2.51
  order_type?: "printing" | "digital"; // v2.54
  updated_at: string;
  created_at: string;
  call_due_at: string | null;
  call_status: string | null;
  first_call_at: string | null;
  call_missed_at: string | null;
  design_rejections: number;
  items_count?: number;
}

/** v2.112: plates made, per plate vendor. */
export interface PlateReport {
  start: string; end: string; total_plates: number; total_sends: number;
  vendors: { vendor: string; plates: number; sends: number; jobs: number }[];
  sends: { id: number; sent_at: string; vendor: string; plates: number; orders: string; order_ids: number[]; customers: string;
    by: string | null; manual: boolean; failed: boolean; note: string | null }[];
}

/** v2.108: product-wise work — the main order and its parts (SO-0341-1, -2 …). */
export interface PartsInfo {
  main_id: number;
  main_code: string;
  is_part: boolean;
  part_no: number | null;
  count: number;
  jobs: { id: number; order_code: string; is_main: boolean; products: string; stage: string; stage_label: string; status_label: string }[];
  main_items: { label: string; part_code: string | null }[];
}

export interface OrderPermissions {
  send_to_review?: boolean; // v2.108
  client_change?: boolean; // v2.113
  log_call: boolean;
  design_update: boolean;
  send_version: boolean;
  record_response: boolean;
  request_permission: boolean;
  decide_permission: boolean;
  sales_review: boolean;
  change_designer: boolean;
  set_assign_date?: boolean; // v2.34.4
  set_stage?: boolean; // v2.43: the Boss puts the order straight onto its current stage
  bill_any_time?: boolean; // v2.54: the Boss, Satish, Lalan bill before full payment
  repeat?: boolean; // v2.54: Repeat Order
  ledger?: boolean; // v2.54: client ledger
  request_modify?: boolean; // v2.45: the salesperson asks to modify
  decide_modify?: boolean; // v2.45: the Boss / Satish / Lalan approve or reject it
  modify_by_request?: boolean; // v2.45: this salesperson may modify now (approved, one save today)
  modify_free?: boolean; // v2.73: the salesperson's first change — no approval needed
  modify_review?: boolean; // v2.97: free edits during Sales review
  set_pay_later?: boolean; // v2.37
  change_salesperson?: boolean; // v2.22
  plate: boolean;
  plate_approve?: boolean; // v2.66: Lallan Sir / Boss
  final_copy_upload?: boolean; // v2.76: the designer uploads the final copy
  plate_email?: boolean; // v2.78: send the plate by e-mail (Designer In-charge)
  download_design?: boolean;
  pdf?: boolean;
  make_bill?: boolean;
  production_any: boolean;
  packaging: boolean;
  approve_dispatch: boolean;
  dispatch: boolean;
  edit: boolean;
  submit: boolean;
  modify: boolean;
  reject: boolean;
  approve: boolean;
  cancel: boolean;
  upload: boolean;
}

type DetailFields = Required<
  Omit<
    OrderFields,
    "priority" | "items" | "tax_mode" | "customer_name" | "customer_phone" | "product" | "quantity" | "unit" | "city" | "customer_company" | "delivery_date"
  >
>;

/** v2.97: plate designer, linked order (one plate proof), changes made after design approval. */
export interface PlateEdit { label: string | null; old: string | null; new: string | null; by: string; at: string }
export interface PlateInfo {
  plate_designer_id: number | null; plate_designer: string | null;
  pair: { id: number; order_code: string; customer_name: string } | null;
  edited: boolean; edit_changes: PlateEdit[]; edit_at: string | null;
  products: number; proofs: number; left_to_pair: number; can_manage: boolean; can_ack: boolean;
}

export interface Order extends OrderListItem, DetailFields {
  items: OrderItem[];
  tax_mode: TaxMode | null;
  taxable_total: string | null;
  gst_total: string | null;
  paid_verified: string | null;
  paid_received?: string | null; // v2.73: all payments entered (not rejected)
  paid_excess?: string | null;
  /** v2.16: the order's bill, for reference only */
  bill?: { id: number; invoice_no: string; invoice_date: string; grand_total: string } | null;
  approved_designs?: { item_id: number | null; label: string; version_id: number;
    files?: { id: number; name: string; content_type: string }[] }[]; // v2.28 (files: v2.36)
  priority: OrderPriority;
  file_options: string[];
  design_type: DesignType;
  submit_count: number;
  management_rejections: number;
  was_modified: boolean;
  sp_modify_state?: "pending" | "approved" | null; // v2.45
  sp_modify_reason?: string | null;
  sp_modify_at?: string | null;
  sp_modify_until?: string | null;
  inactive_info?: InactiveInfo | null; // v2.51
  plate_info?: PlateInfo | null; // v2.97
  parts_info?: PartsInfo | null; // v2.108
  no_plate?: boolean; // v2.109: direct print
  order_type?: "printing" | "digital"; // v2.54
  repeat_of?: { id: number; order_code: string } | null; // v2.54
  reviewed_by: UserBrief | null;
  reviewed_at: string | null;
  review_remarks: string | null;
  designer_assigned_at: string | null;
  created_by: UserBrief;
  cancelled_at: string | null;
  cancel_reason: string | null;
  last_call_at: string | null;
  next_callback_at: string | null;
  extra_attempts_granted: number;
  extra_attempts_used: number;
  approved_version_id: number | null;
  design_approved_at: string | null;
  sales_reviewed_by: UserBrief | null;
  sales_reviewed_at: string | null;
  sales_review_remarks: string | null;
  rate: string | number | null;
  amount_total: string | number | null;
  advance: string | number | null;
  balance?: string | number | null;
  old_order_no?: string | null;
  old_order_date?: string | null;
  can: OrderPermissions;
}

export interface FileRef {
  id: number;
  original_filename: string;
  content_type: string;
  size_bytes: number;
}

export interface CallLog {
  id: number;
  outcome: string;
  outcome_label: string;
  called_at: string;
  remarks: string | null;
  callback_at: string | null;
  designer: UserBrief;
}

export interface DesignVersion {
  id: number;
  version_no: number;
  file: FileRef;
  files?: FileRef[]; // v2.36: every file of the proof
  note: string | null;
  channel: string;
  channel_label: string;
  sent_by: UserBrief;
  sent_at: string;
  used_permission: boolean;
  result: "pending" | "approved" | "rejected";
  feedback: string | null;
  result_at: string | null;
  result_by: UserBrief | null;
  proof_file: FileRef | null;
  item_ids?: number[]; // v2.28: products this proof is for (empty = whole order)
}

/** v2.28: one product's design state */
export interface DesignItem {
  id: number; position: number; label: string; status: "not_started" | "pending" | "changes" | "approved";
  rejections: number; extra_granted: number; extra_used: number; sendable: boolean; blocked: boolean;
  pending_version_id: number | null; approved_version_id: number | null; approved_at: string | null;
  permission_request_id: number | null;
}

export interface PermissionRequest {
  id: number;
  requested_by: UserBrief;
  reason: string;
  requested_at: string;
  rejections_at_request: number;
  status: "pending" | "granted" | "denied";
  decided_by: UserBrief | null;
  decided_at: string | null;
  decision_remarks: string | null;
  item_id?: number | null; // v2.28
}

export interface DesignOverview {
  calls: CallLog[];
  versions: DesignVersion[];
  permissions: PermissionRequest[];
  rejections: number;
  free_rejections: number;
  extra_granted: number;
  extra_used: number;
  sends_allowed: boolean;
  call_outcomes: Record<string, string>;
  channels: Record<string, string>;
  items?: DesignItem[]; // v2.28
}

export interface OrderChange {
  field: string;
  label: string;
  old: string | null;
  new: string | null;
}

export interface StatusOption {
  key: string;
  label: string;
}

export interface ProcessRow {
  process: string;
  label: string;
  role: string;
  service: string | null;
  status: string;
  status_label: string;
  statuses: StatusOption[];
  finished: boolean;
  blocked_by: string | null;
  skippable: boolean;
  can_update: boolean;
  can_skip: boolean;
  vendor_id: number | null;
  vendor_name: string | null;
  vendor_contact: string | null;
  assigned_to: string | null;
  quantity_sent: number | null;
  quantity_received: number | null;
  quantity_done: number | null;
  quantity_rejected: number | null;
  started_on: string | null;
  sent_on: string | null;
  completed_on: string | null;
  received_on: string | null;
  expected_on?: string | null;
  details: Record<string, string>;
  remarks: string | null;
  updated_by: UserBrief | null;
  updated_at: string;
}

export interface ProductionOverview {
  plate: {
    status: string | null;
    status_label: string;
    vendor_id: number | null;
    vendor_name: string | null;
    started_at: string | null;
    sent_at: string | null;
    remarks: string | null;
    by: UserBrief | null;
    vendor_sent_on?: string | null; // v2.32
    plates?: number | null; // v2.112
  };
  plate_statuses: StatusOption[];
  processes: ProcessRow[];
  can_resend_plate?: boolean; // v2.107
  started_at: string | null;
  completed_at: string | null;
}

export type ProcessUpdate = Partial<{
  status: string;
  vendor_id: number | null;
  vendor_contact: string | null;
  assigned_to: string | null;
  quantity_sent: number | null;
  quantity_received: number | null;
  quantity_done: number | null;
  quantity_rejected: number | null;
  started_on: string | null;
  sent_on: string | null;
  completed_on: string | null;
  received_on: string | null;
  expected_on: string | null;
  details: Record<string, string | null>;
  remarks: string | null;
}>;

export interface OrderEvent {
  id: number;
  action: string;
  label: string;
  actor: UserBrief | null;
  from_stage: string | null;
  from_status: string | null;
  to_stage: string | null;
  to_status: string | null;
  remarks: string | null;
  changes: OrderChange[];
  details: Record<string, unknown>;
  created_at: string;
}

/** v2.76: a job in "Ready to send plate". */
export type PlateReadyJob = { id: number; order_code: string; customer_name: string; customer_company: string | null;
  products: string[]; approved_at: string | null; pair_id?: number | null; plate_designer_id?: number | null;
  group_id?: number | null; no_plate?: boolean; // v2.109
  second_ok?: boolean; can_waive_second?: boolean }; // v2.113

export interface OrderFile {
  id: number;
  order_id?: number; // v2.97: a linked order's shared final copy
  category: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  uploaded_by: UserBrief;
  created_at: string;
  can_delete: boolean;
  view_only?: boolean;
}

export interface OrderMeta {
  stages: Record<string, string>;
  statuses: Record<string, string>;
  work_roles: Record<string, string>;
  vendor_services: Record<string, string>;
  file_categories: string[];
  file_options: Record<string, string>;
  my_roles: string[];
  can_create: boolean;
  is_management: boolean;
  is_escalation: boolean;
  is_production: boolean;
  is_packaging: boolean;
  is_dispatch: boolean;
  can_manage_vendors: boolean;
  designers: UserBrief[];
  salespeople: UserBrief[];
}

export interface OrderPage {
  items: OrderListItem[];
  total: number;
  page: number;
  page_size: number;
  /** Boss / management only: total order amount of the filtered orders (cancelled not counted). */
  amount_total?: string | number | null;
  without_amount?: number | null;
}

export interface OrderCounts {
  all: number;
  review: number;
  modify_requests?: number; // v2.48.2
  returned: number;
  drafts: number;
  open: number;
  permission: number;
  sales_review: number;
  assigned: number;
  inactive?: number; // v2.53
  queue: number;
  design_done: number; // v2.23
  payment_due?: number; // v2.37
}

export interface CustomerHit {
  id: number;
  order_code: string;
  customer_name: string;
  customer_company: string | null;
  product: string;
  quantity: number;
  created_at: string;
  billing_address: string | null;
  shipping_address: string | null;
  city: string | null;
  state: string | null;
  pincode: string | null;
  gstin: string | null;
  customer_email: string | null;
}

export interface Vendor {
  id: number;
  name: string;
  services: string[];
  contact_person: string | null;
  phone: string | null;
  alt_phone: string | null;
  email: string | null;
  address: string | null;
  gstin: string | null;
  notes: string | null;
  is_active: boolean;
  created_at: string;
}

export type VendorInput = Omit<Vendor, "id" | "created_at">;

export interface OrderQuery {
  q?: string;
  stage?: string;
  status?: string;
  scope?: "mine" | "review" | "assigned" | "permission" | "queue" | "design_done" | "modify_requests" | "inactive";
  include_closed?: boolean;
  hide_inactive?: boolean; // v2.53: leave out orders inactive in design
  old?: "only" | "exclude";
  salesperson_id?: number;
  date_field?: "order" | "delivery";
  start?: string;
  end?: string;
  payment_due?: boolean; // v2.37: credit orders not fully paid
  order_type?: "printing" | "digital"; // v2.81
  page?: number;
  page_size?: number;
}

function qs(params: Record<string, unknown>): string {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : "";
}

export const ordersService = {
  meta: () => api<OrderMeta>("/orders/meta"),
  list: (q: OrderQuery = {}) => api<OrderPage>(`/orders${qs({ ...q })}`),
  counts: () => api<OrderCounts>("/orders/counts"),
  get: (id: number) => api<Order>(`/orders/${id}`),
  create: (fields: OrderFields & { submit?: boolean; salesperson_id?: number | null; is_old?: boolean; old_order_no?: string | null; old_order_date?: string | null;
    pay_later?: boolean; pay_later_reason?: string | null; // v2.68
    order_type?: "printing" | "digital"; repeat_of_id?: number | null }) =>
    api<Order>("/orders", { method: "POST", body: fields }),
  update: (id: number, fields: OrderFields & { remarks?: string | null }) =>
    api<Order>(`/orders/${id}`, { method: "PATCH", body: fields }),
  submit: (id: number) => api<Order>(`/orders/${id}/submit`, { method: "POST" }),
  reject: (id: number, reason: string) => api<Order>(`/orders/${id}/reject`, { method: "POST", body: { reason } }),
  approve: (id: number, designer_id: number, remarks?: string, assigned_at?: string | null) =>
    api<Order>(`/orders/${id}/approve`, { method: "POST", body: { designer_id, remarks: remarks || null, assigned_at: assigned_at || null } }),
  /** v2.37: credit order — payment later (Boss, Satish Sir, Lallan Sir). */
  setPayLater: (id: number, on: boolean, reason?: string) =>
    api<Order>(`/orders/${id}/pay-later`, { method: "POST", body: { on, reason: reason || null } }),
  /** v2.34.4: back-date when the designer was assigned (not before the order date). */
  setDesignerDate: (id: number, assigned_at: string, reason?: string) =>
    api<Order>(`/orders/${id}/designer-date`, { method: "POST", body: { assigned_at, reason: reason || null } }),
  cancel: (id: number, reason: string) => api<Order>(`/orders/${id}/cancel`, { method: "POST", body: { reason } }),
  events: (id: number) => api<OrderEvent[]>(`/orders/${id}/events`),
  files: (id: number) => api<OrderFile[]>(`/orders/${id}/files`),
  // v2.76: final copy + "Ready to send plate"
  // v2.97: plate designers
  plateMove: (id: number, toId: number, reason: string) =>
    api<Order>(`/orders/${id}/plate/move`, { method: "POST", body: { to_id: toId, reason } }),
  plateLink: (id: number, otherId: number) =>
    api<Order>(`/orders/${id}/plate/link`, { method: "POST", body: { other_order_id: otherId } }),
  plateUnlink: (id: number) => api<Order>(`/orders/${id}/plate/unlink`, { method: "POST" }),
  plateEditChecked: (id: number) => api<Order>(`/orders/${id}/plate/edit-checked`, { method: "POST" }),
  removeFinalCopy: (id: number, fileId: number, reason: string) => // v2.92
    api<Order>(`/orders/${id}/final-copy/${fileId}/remove`, { method: "POST", body: { reason } }),
  uploadFinalCopy: (id: number, files: File[], remarks: string) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    if (remarks) form.append("remarks", remarks);
    return apiUpload<Order>(`/orders/${id}/final-copy`, form);
  },
  plateReady: (direct = false) => api<PlateReadyJob[]>(`/plate/ready${direct ? "?direct=1" : ""}`),
  plateNoPlate: (id: number, on: boolean) => api<Order>(`/orders/${id}/plate/no-plate`, { method: "POST", body: { on } }), // v2.109
  plateGroup: (orderIds: number[]) => api<{ grouped: string[] }>("/plate/group", { method: "POST", body: { order_ids: orderIds } }),
  plateUngroup: (id: number) => api<Order>(`/orders/${id}/plate/ungroup`, { method: "POST" }),
  // v2.105: big CDR files — pieces, then a background send
  plateUploadStart: (name: string, size: number) => api<{ id: string; chunk: number }>("/plate/uploads", { method: "POST", body: { name, size } }),
  plateUploadChunk: (id: string, offset: number, piece: Blob) => apiPutBytes<{ received: number }>(`/plate/uploads/${id}?offset=${offset}`, piece),
  plateSendUploaded: (body: { order_ids: number[]; vendor_id: number; printer_id: number; note?: string | null; files: Record<number, string[]>; direct?: boolean; plates?: number | null }) =>
    api<{ job_id: string }>("/plate/send-uploaded", { method: "POST", body }),
  plateSendJob: (id: string) => api<{ status: "running" | "done" | "error"; message?: string; result?: { sent: number; to: string; printer: string; attached: number; drive_links: number } }>(`/plate/send-jobs/${id}`),
  plateSend: (form: FormData) => apiUpload<{ sent: number; to: string; printer: string; attached: number; drive_links: number }>("/plate/send", form),
  upload: (id: number, file: File, category: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("category", category);
    return apiUpload<OrderFile>(`/orders/${id}/files`, form);
  },
  deleteFile: (fileId: number) => api<void>(`/order-files/${fileId}`, { method: "DELETE" }),
  fileUrl: (fileId: number) => `/api/order-files/${fileId}/download`,
  /** v2.34.1: shown in the page (photos and PDFs), for the proof lightbox. */
  fileViewUrl: (fileId: number) => `/api/order-files/${fileId}/download?inline=1`,
  /** v2.119: a small copy of a picture for previews (the full one opens on tap). Non-pictures come back as they are. */
  fileThumbUrl: (fileId: number, w = 480) => `/api/order-files/${fileId}/download?inline=1&w=${w}`,
  design: (id: number) => api<DesignOverview>(`/orders/${id}/design`),
  logCall: (id: number, body: { outcome: string; remarks: string; called_at?: string | null; callback_at?: string | null }) =>
    api<Order>(`/orders/${id}/calls`, { method: "POST", body }),
  designStatus: (id: number, status: "matter_received" | "template_selected", remarks?: string) =>
    api<Order>(`/orders/${id}/design/status`, { method: "POST", body: { status, remarks: remarks || null } }),
  sendVersion: (id: number, files: File[], note: string, channel: string, itemIds: number[] = []) => {
    const form = new FormData();
    for (const f of files) form.append("files", f); // v2.36: several files in one proof
    form.append("note", note);
    form.append("channel", channel);
    if (itemIds.length) form.append("item_ids", itemIds.join(","));
    return apiUpload<Order>(`/orders/${id}/design/versions`, form);
  },
  /** v2.36: add forgotten file(s) to a proof that is still with the customer. */
  addVersionFiles: (id: number, versionId: number, files: File[]) => {
    const form = new FormData();
    for (const f of files) form.append("files", f);
    return apiUpload<Order>(`/orders/${id}/design/versions/${versionId}/files`, form);
  },
  customerResponse: (id: number, versionId: number, approved: boolean, feedback: string, proof: File | null) => {
    const form = new FormData();
    form.append("result", approved ? "approved" : "rejected");
    form.append("feedback", feedback);
    if (proof) form.append("proof", proof);
    return apiUpload<Order>(`/orders/${id}/design/versions/${versionId}/response`, form);
  },
  requestPermission: (id: number, reason: string, itemId?: number | null) =>
    api<Order>(`/orders/${id}/design/permission`, { method: "POST", body: { reason, item_ids: itemId ? [itemId] : [] } }),
  decidePermission: (id: number, requestId: number, grant: boolean, remarks: string) =>
    api<Order>(`/orders/${id}/design/permission/${requestId}`, { method: "POST", body: { grant, remarks: remarks || null } }),
  salesApprove: (id: number, remarks: string) =>
    api<Order>(`/orders/${id}/sales-review/approve`, { method: "POST", body: { remarks: remarks || null } }),
  sendToReview: (id: number, itemIds: number[]) => // v2.108
    api<Order>(`/orders/${id}/design/send-to-review`, { method: "POST", body: { item_ids: itemIds } }),
  salesReturn: (id: number, reason: string, itemIds: number[] = []) =>
    api<Order>(`/orders/${id}/sales-review/return`, { method: "POST", body: { reason, item_ids: itemIds } }),
  changeDesigner: (id: number, designer_id: number, reason: string, assigned_at?: string | null) =>
    api<Order>(`/orders/${id}/designer`, { method: "POST", body: { designer_id, reason, assigned_at: assigned_at || null } }),
  changeSalesperson: (id: number, salesperson_id: number, reason?: string) =>
    api<Order>(`/orders/${id}/salesperson`, { method: "POST", body: { salesperson_id, reason: reason || null } }),
  production: (id: number) => api<ProductionOverview>(`/orders/${id}/production`),
  setPlate: (id: number, status: string, vendor_id: number | null, remarks: string, vendor_sent_on?: string | null, plates?: number | null) =>
    api<Order>(`/orders/${id}/plate`, { method: "POST", body: { status, vendor_id, remarks: remarks || null, vendor_sent_on: vendor_sent_on || null, plates: plates || null } }),
  plateReport: (start: string, end: string) => api<PlateReport>(`/plate/report?start=${start}&end=${end}`), // v2.112
  fixPlates: (sendId: number, plates: number) => api<{ ok: boolean }>(`/plate/sends/${sendId}`, { method: "PUT", body: { plates } }),
  plateResend: (id: number, reason: string) => // v2.107
    api<Order>(`/orders/${id}/plate-resend`, { method: "POST", body: { reason } }),
  plateApprove: (id: number, remarks?: string) =>
    api<Order>(`/orders/${id}/plate-approve`, { method: "POST", body: { remarks: remarks || null } }),
  plateSendBack: (id: number, reason: string) =>
    api<Order>(`/orders/${id}/plate-send-back`, { method: "POST", body: { reason } }),
  updateProcess: (id: number, process: string, body: ProcessUpdate) =>
    api<ProductionOverview>(`/orders/${id}/processes/${process}`, { method: "POST", body }),
  skipProcess: (id: number, process: string, reason: string) =>
    api<ProductionOverview>(`/orders/${id}/processes/${process}/skip`, { method: "POST", body: { reason } }),
  // v2.80: pocket & clipping work list
  pocketWorkers: (id: number, workers: unknown[]) =>
    api<ProductionOverview>(`/orders/${id}/pocket-workers`, { method: "POST", body: { workers } }),
  reopenProcess: (id: number, process: string) =>
    api<ProductionOverview>(`/orders/${id}/processes/${process}/reopen`, { method: "POST" }),
  fulfilment: (id: number) => api<FulfilmentOverview>(`/orders/${id}/fulfilment`),
  updatePackaging: (id: number, body: PackagingUpdate) =>
    api<FulfilmentOverview>(`/orders/${id}/packaging`, { method: "POST", body }),
  decideDispatch: (id: number, approve: boolean, reason: string) =>
    api<FulfilmentOverview>(`/orders/${id}/dispatch-approval`, { method: "POST", body: { approve, reason: reason || null } }),
  // v2.96: transport / courier charges
  setFreight: (id: number, body: { freight_amount: number; freight_paid_by?: string | null; delivery_charges?: string | null }) =>
    api<FulfilmentOverview>(`/orders/${id}/freight`, { method: "POST", body }),
  settleFreight: (id: number, body: { settled_on?: string | null; mode: string; reference?: string | null; note?: string | null }) =>
    api<FulfilmentOverview>(`/orders/${id}/freight/settle`, { method: "POST", body }),
  undoFreight: (id: number, reason: string) =>
    api<FulfilmentOverview>(`/orders/${id}/freight/undo`, { method: "POST", body: { reason } }),
  updateDispatch: (id: number, body: DispatchUpdate) =>
    api<FulfilmentOverview>(`/orders/${id}/dispatch`, { method: "POST", body }),
  payments: (id: number) => api<PaymentSummary>(`/orders/${id}/payments`),
  /** v2.45: the salesperson asks to modify; the Boss / Satish / Lalan decide. */
  modifyRequest: (id: number, reason: string) => api<Order>(`/orders/${id}/modify-request`, { method: "POST", body: { reason } }),
  modifyDecision: (id: number, approve: boolean, reply?: string) =>
    api<Order>(`/orders/${id}/modify-decision`, { method: "POST", body: { approve, reply: reply || null } }),
  /** v2.43: the Boss sets the stage directly (forward only, silent). */
  stageOptions: (id: number) => api<StageOptions>(`/orders/${id}/stage-options`),
  setStage: (id: number, body: { stage: string; designer_id?: number | null; dispatch_date?: string | null; remarks?: string | null }) =>
    api<Order>(`/orders/${id}/set-stage`, { method: "POST", body }),
  // v2.51: inactive orders in design
  markInactive: (id: number, reason: string) => api<Order>(`/orders/${id}/inactive`, { method: "POST", body: { reason } }),
  markActive: (id: number, reason?: string) => api<Order>(`/orders/${id}/active`, { method: "POST", body: { reason: reason || null } }),
  clientResponded: (id: number, reason?: string) =>
    api<Order>(`/orders/${id}/client-responded`, { method: "POST", body: { reason: reason || null } }),
  // v2.27 (temporary): record a payment with no proof — the Boss, Satish and Lallan
  addPaymentNoProof: (id: number, p: { amount: string; mode: string; paid_on: string; reference?: string; reason: string; checkpoint?: string }) =>
    api<PaymentSummary>(`/orders/${id}/payments/no-proof`, { method: "POST", body: { ...p, reference: p.reference || null } }),
  noProofSetting: () => api<{ enabled: boolean }>("/payments/no-proof-setting"),
  setNoProofSetting: (enabled: boolean) => api<{ enabled: boolean }>("/payments/no-proof-setting", { method: "PUT", body: { enabled } }),
  /** v2.35: read the UTR / reference / cheque number from a payment screenshot (Groq vision AI). */
  readProof: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<ProofRead>("/payments/read-proof", form);
  },
  addPayment: (id: number, p: { file: File; amount: string; mode: string; paid_on: string; reference?: string; note?: string; checkpoint?: string; approved_by?: string }) => {
    const form = new FormData();
    form.append("file", p.file);
    form.append("amount", p.amount);
    form.append("mode", p.mode);
    form.append("paid_on", p.paid_on);
    if (p.reference) form.append("reference", p.reference);
    if (p.note) form.append("note", p.note);
    if (p.checkpoint) form.append("checkpoint", p.checkpoint); // v2.43: the Boss chooses advance / 2nd / final
    if (p.approved_by) form.append("approved_by", p.approved_by); // v2.113
    return apiUpload<PaymentSummary>(`/orders/${id}/payments`, form);
  },
  /** v2.115: cash / manual payment without a screenshot (receipt photo optional); counts once verified */
  addManualPayment: (id: number, p: { file?: File | null; amount: string; mode: string; paid_on: string; reference?: string; note?: string; checkpoint?: string; approved_by?: string }) => {
    const form = new FormData();
    if (p.file) form.append("file", p.file);
    form.append("amount", p.amount);
    form.append("mode", p.mode);
    form.append("paid_on", p.paid_on);
    if (p.reference) form.append("reference", p.reference);
    if (p.note) form.append("note", p.note);
    if (p.checkpoint) form.append("checkpoint", p.checkpoint);
    if (p.approved_by) form.append("approved_by", p.approved_by);
    return apiUpload<PaymentSummary>(`/orders/${id}/payments/manual`, form);
  },
  /** v2.115: link the client's orders — payments checked together */
  paymentLinkCandidates: (id: number) => api<{ orders: LinkCandidate[] }>(`/orders/${id}/payments/link-candidates`),
  linkPayments: (id: number, orderIds: number[]) =>
    api<PaymentSummary>(`/orders/${id}/payments/link`, { method: "POST", body: { order_ids: orderIds } }),
  unlinkPayments: (id: number) => api<PaymentSummary>(`/orders/${id}/payments/unlink`, { method: "POST", body: {} }),
  waiveSecond: (id: number, reason: string) => // v2.113: Boss / Lallan Sir — go ahead without a 2nd payment proof
    api<PaymentSummary>(`/orders/${id}/payments/waive-second`, { method: "POST", body: { reason } }),
  clientChange: (id: number, itemId: number, reason: string) => // v2.113: client wants a change after approving
    api<Order>(`/orders/${id}/design/client-change`, { method: "POST", body: { item_id: itemId, reason } }),

  /** v2.14: fix an unchecked payment, or (Boss / Accounts) correct a checked one with a reason. */
  editPayment: (paymentId: number, p: { file?: File | null; amount: string; mode: string; paid_on: string; reference?: string; note?: string; reason?: string }) => {
    const form = new FormData();
    if (p.file) form.append("file", p.file);
    form.append("amount", p.amount);
    form.append("mode", p.mode);
    form.append("paid_on", p.paid_on);
    if (p.reference) form.append("reference", p.reference);
    if (p.note) form.append("note", p.note);
    if (p.reason) form.append("reason", p.reason);
    return apiUpload<PaymentSummary>(`/payments/${paymentId}/edit`, form);
  },
  /** v2.34.2: delete a wrong payment entry (reason recorded on the order timeline). */
  deletePayment: (paymentId: number, reason: string) =>
    api<PaymentSummary>(`/payments/${paymentId}/delete`, { method: "POST", body: { reason } }),
  checkPayment: (paymentId: number, verify: boolean, reason?: string) =>
    api<PaymentSummary>(`/payments/${paymentId}/check`, { method: "POST", body: { verify, reason: reason || null } }),
  paymentsToCheck: () => api<PaymentToCheck[]>("/payments/to-check"),
  paymentsNeeded: () => api<PaymentNeeded[]>("/payments/needed"),
  customerHistory: (phone: string) => api<CustomerHit[]>(`/orders/customer-history${qs({ phone })}`),
};

export const vendorsService = {
  list: (opts: { service?: string; include_inactive?: boolean } = {}) => api<Vendor[]>(`/vendors${qs(opts)}`),
  create: (v: VendorInput) => api<Vendor>("/vendors", { method: "POST", body: v }),
  update: (id: number, v: VendorInput) => api<Vendor>(`/vendors/${id}`, { method: "PUT", body: v }),
};

/** The 12 blueprint steps, in order, for the progress tracker. */
export const ORDER_STEPS: { key: string; label: string }[] = [
  { key: "sales", label: "Sales order" },
  { key: "management", label: "Management review" },
  { key: "design", label: "Customer call" },
  { key: "designing", label: "Designing" },
  { key: "sales_review", label: "Sales review" },
  { key: "plate", label: "Plate" },
  { key: "printing", label: "Printing & paper" },
  { key: "lamination", label: "Lamination" },
  { key: "creasing", label: "Creasing & die cutting" },
  { key: "pocklet", label: "Pocklet & clipping" },
  { key: "packaging", label: "Packaging" },
  { key: "dispatch", label: "Dispatch & delivery" },
];

export function stepIndex(stage: string): number {
  if (stage === "production") return 6;
  if (stage === "completed") return ORDER_STEPS.length;
  const i = ORDER_STEPS.findIndex((s) => s.key === stage);
  return i < 0 ? 0 : i;
}

export function statusTone(o: Pick<OrderListItem, "stage" | "stage_status">): "green" | "slate" | "amber" | "red" | "navy" | "blue" {
  if (o.stage === "cancelled") return "red";
  if (o.stage_status === "correction_required") return "red";
  if (o.stage_status === "awaiting_dispatch_approval") return "amber";
  if (o.stage === "completed") return "green";
  if (o.stage_status === "returned") return "red";
  if (o.stage_status === "draft") return "slate";
  if (o.stage === "management") return "amber";
  return "blue";
}

/** File cover options, in display order (same keys as the server). */
export const FILE_OPTIONS: [string, string][] = [
  ["left_pocket", "Left pocket"],
  ["right_pocket", "Right pocket"],
  ["clip", "Clip"],
  ["spine", "Spine"],
  ["left_attach_pocket", "Left attach pocket"],
  ["right_attach_pocket", "Right attach pocket"],
];

/** v2.85 (Boss, 21 Dec 2026): left + right shows as "Both pocket" / "Both attach pocket". */
export const BOTH_POCKETS: [string, string, string][] = [
  ["left_pocket", "right_pocket", "Both pocket"],
  ["left_attach_pocket", "right_attach_pocket", "Both attach pocket"],
];
export function fileOptionLabels(keys: string[] | null | undefined): string[] {
  const ks = keys ?? [];
  const both = BOTH_POCKETS.filter(([l, r]) => ks.includes(l) && ks.includes(r));
  const skip = new Set(both.flatMap(([l, r]) => [l, r]));
  const out: string[] = [];
  for (const [k, label] of FILE_OPTIONS) {
    if (!ks.includes(k)) continue;
    const b = both.find(([l]) => l === k);
    if (b) out.push(b[2]);
    else if (!skip.has(k)) out.push(label);
  }
  return out;
}

// v2.85: delivery charges on a printing order (needed before billing)
export const DELIVERY_CHARGES: [string, string][] = [["50_off", "50% OFF"], ["100_off", "100% OFF"], ["client_side", "Client side"]];

// ----------------------------------------------------------------------------- Phase O4: packaging & dispatch

export interface PackagingUpdate {
  status?: string;
  packed_quantity?: number | null;
  shortage_quantity?: number | null;
  excess_quantity?: number | null;
  damaged_quantity?: number | null;
  packages_count?: number | null;
  spec_check_ok?: boolean | null;
  condition_ok?: boolean | null;
  bill_number?: string | null;
  bill_date?: string | null;
  billed_quantity?: number | null;
  packaging_remarks?: string | null;
}

export interface DispatchUpdate {
  status?: string;
  dispatch_date?: string | null;
  transporter?: string | null;
  transporter_vendor_id?: number | null;
  vehicle_number?: string | null;
  lr_number?: string | null;
  dispatch_packages?: number | null;
  dispatch_quantity?: number | null;
  delivery_address?: string | null;
  dispatch_remarks?: string | null;
  delivered_on?: string | null;
  received_by?: string | null;
  freight_amount?: number | null; // v2.96
  freight_paid_by?: "client" | "us" | null;
  delivery_charges?: string | null;
}

/** v2.96: transport / courier charges split by the order's delivery charges. */
export interface Freight {
  amount: Money; delivery_charges: string | null; delivery_charges_label: string | null;
  paid_by: "client" | "us" | null; paid_by_label: string | null; our_share: Money; client_share: Money;
  direction: "we_pay_client" | "client_pays_us" | "none" | null; balance: Money; balance_label: string | null;
  settled: boolean; settled_on: string | null; settle_mode: string | null; settle_ref: string | null;
  settle_note: string | null; entered_at: string | null;
}

export interface FulfilmentOverview {
  order_quantity: number;
  unit: string;
  expected_quantity: number | null;
  default_address: string | null;
  packaging: {
    status: string;
    status_label: string;
    started_at: string | null;
    packed_quantity: number | null;
    shortage_quantity: number | null;
    excess_quantity: number | null;
    damaged_quantity: number | null;
    packages_count: number | null;
    spec_check_ok: boolean | null;
    condition_ok: boolean | null;
    quantity_verified_at: string | null;
    quantity_verified_by: UserBrief | null;
    bill_number: string | null;
    bill_date: string | null;
    billed_quantity: number | null;
    bill_matched: boolean;
    bill_matched_at: string | null;
    remarks: string | null;
    completed_at: string | null;
    by: UserBrief | null;
  };
  packaging_statuses: { key: string; label: string }[];
  approval: {
    status: string | null;
    status_label: string | null;
    approved_by: UserBrief | null;
    approved_at: string | null;
    rejections: number;
    rejection_reason: string | null;
    missing: string[];
  };
  dispatch: {
    status: string | null;
    status_label: string | null;
    dispatch_date: string | null;
    transporter: string | null;
    transporter_vendor_id: number | null;
    vehicle_number: string | null;
    lr_number: string | null;
    dispatch_packages: number | null;
    dispatch_quantity: number | null;
    delivery_address: string | null;
    remarks: string | null;
    dispatched_at: string | null;
    delivered_on: string | null;
    received_by: string | null;
    delivered_at: string | null;
    completed_at: string | null;
    by: UserBrief | null;
    freight?: Freight | null; // v2.96
    can_freight?: boolean;
    can_settle?: boolean;
  };
  dispatch_statuses: { key: string; label: string }[];
}


// ----------------------------------------------------------------------------- v2.9 payments

export type Money = string | number | null;

export interface Payment {
  id: number;
  checkpoint: "advance" | "second" | "final" | "extra";
  checkpoint_label: string;
  amount: Money;
  mode: string;
  mode_label: string;
  paid_on: string;
  reference: string | null;
  note: string | null;
  status: "pending" | "verified" | "rejected";
  file_id: number | null;
  file_name: string | null;
  file_type: string | null;
  approved_by?: string | null; // v2.113
  manual?: boolean; // v2.115: entered by hand, no screenshot
  added_by: string;
  added_at: string;
  verified_by: string | null;
  verified_at: string | null;
  reject_reason: string | null;
  bank_status?: "matched" | "not_found" | "no_reference" | null;
  bank_checked_at?: string | null;
  can_edit?: boolean;
  checked?: boolean;
  no_proof?: boolean; // v2.27
  no_proof_reason?: string | null;
  part_label?: string; // v2.34: "Advance payment · part 2"
  can_delete?: boolean; // v2.34.2
  proof_read_status?: string | null; // v2.35
  proof_read_ref?: string | null;
  ref_changed?: boolean;
  needs_check_to_count?: boolean;
}

export interface ProofRead {
  status: "found" | "none" | "failed"; reference: string | null; amount?: number | null; date?: string | null;
  kind?: string; payee?: string | null; message?: string;
}

export interface PaymentStageGroup {
  checkpoint: string; label: string; count: number; amount: Money;
  verified_count: number; pending_count: number; rejected_count: number;
}

export interface InactiveInfo {
  inactive: boolean;
  inactive_at: string | null;
  reason: string | null;
  by: string | null;
  auto: boolean;
  quiet_days: number | null;
  can_mark: boolean;
  can_activate: boolean;
  can_respond: boolean;
}

export interface StageOptions {
  options: { stage: string; label: string; needs_designer: boolean; direction?: "forward" | "back" }[];
  designers: { id: number; name: string }[];
  designer_id: number | null;
}

export interface PaymentSummary {
  amount_total: Money;
  received: Money;
  verified: Money;
  pending: Money;
  balance: Money;
  checkpoints: Record<"advance" | "second" | "final", { attached: boolean; verified: boolean }>;
  needed: "advance" | "second" | "final" | null;
  next_checkpoint: string;
  can_add: boolean;
  can_verify: boolean;
  can_add_no_proof?: boolean; // v2.27
  can_choose_checkpoint?: boolean; // v2.43: the Boss
  stages?: PaymentStageGroup[]; // v2.34
  missing?: string[]; // v2.34.2: e.g. ["advance"] — deleted after the order moved on
  // v2.113: go ahead without a 2nd payment proof (Boss / Lallan Sir)
  second_waived?: { at: string; reason: string | null; by: string | null } | null;
  second_ok?: boolean;
  can_waive_second?: boolean;
  // v2.115: the client's orders linked in the ledger (payments checked together)
  link?: { orders: { id: number; order_code: string; amount_total: Money; received: Money; balance: Money; this: boolean }[];
    amount_total: Money; received: Money; balance: Money } | null;
  can_link?: boolean;
  items: Payment[];
}

export interface LinkCandidate {
  id: number; order_code: string; customer_name: string; stage: string; stage_label: string;
  amount_total: Money; received: Money; linked: boolean; other_group: boolean;
}

export interface PaymentToCheck extends Payment {
  order_id: number;
  order_code: string;
  customer_name: string;
  order_amount: Money;
}

export interface PaymentNeeded {
  order_id: number;
  order_code: string;
  customer_name: string;
  needed: string;
  label: string;
  balance: Money;
  rejected: boolean;
}

export const PAYMENT_MODES: [string, string][] = [
  ["upi", "UPI"], ["bank", "Bank transfer"], ["cash", "Cash"], ["cheque", "Cheque"], ["card", "Card"], ["other", "Other"],
];

export const rupee = (v: Money | undefined) =>
  v === null || v === undefined || v === "" ? "—" : "₹" + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 });
