import { api } from "@/lib/api";

/** v2.15: Yes Print rate calculator (file covers). Rates are before GST. */
export type Sides = "single" | "both";
export type Lamination = "gloss" | "matt";
export type Fitting = "plain" | "pocket" | "clip" | "pocket_clip";

export interface RateMeta {
  can_use: boolean;
  sees_costs: boolean;
  can_edit: boolean;
  sides: Record<Sides, string>;
  laminations: Record<Lamination, string>;
  fittings: Record<Fitting, string>;
}

export interface RateLine { key: string; label: string; how: string; amount: string }

export interface FileCoverRate {
  product: string;
  quantity: number;
  sides: Sides;
  lamination: Lamination;
  fitting: Fitting;
  summary: string;
  rate: string;
  total: string;
  before_gst: boolean;
  // Boss / management only
  lines?: RateLine[];
  cost?: string;
  margin_percent?: string;
  selling?: string;
  sheets_18x25?: number;
  full_sheets?: string;
}

export interface RateCard {
  fields: { key: string; label: string; value: string | null }[];
  updated_at: string | null;
}

export const ratesService = {
  meta: () => api<RateMeta>("/rates/meta"),
  fileCover: (body: { quantity: number | null; sides: Sides | null; lamination: Lamination | null; fitting: Fitting | null }) =>
    api<FileCoverRate>("/rates/file-cover", { method: "POST", body }),
  card: () => api<RateCard>("/rates/card"),
  saveCard: (values: Record<string, string | null>) => api<RateCard>("/rates/card", { method: "PUT", body: values }),
};
