import { api } from "@/lib/api";

/** v2.42: the product dropdown list (sales orders and estimates). The Boss manages it on the Products page. */
export interface ProductOption { id: number; name: string; position: number; is_active: boolean }

export const productListService = {
  list: (all = false) => api<ProductOption[]>(`/product-list${all ? "?all=true" : ""}`),
  add: (name: string) => api<ProductOption>("/product-list", { method: "POST", body: { name } }),
  edit: (id: number, body: { name?: string; is_active?: boolean }) => api<ProductOption>(`/product-list/${id}`, { method: "PATCH", body }),
  reorder: (ids: number[]) => api("/product-list/order", { method: "PUT", body: { ids } }),
};

/** v2.54: Digital Marketing services (the Boss, Satish and Lalan) and the packages the Boss keeps on the Products page. */
export interface DmPackage { id: number; name: string; default_price: string | null; position: number; is_active: boolean }
export interface DmServices { fixed: string[]; packages: DmPackage[] }

export const dmService = {
  services: () => api<DmServices>("/dm-services"),
  packages: () => api<DmPackage[]>("/dm-packages"),
  add: (body: { name: string; default_price?: number | null }) => api<DmPackage>("/dm-packages", { method: "POST", body }),
  edit: (id: number, body: { name?: string; default_price?: number | null; is_active?: boolean }) =>
    api<DmPackage>(`/dm-packages/${id}`, { method: "PATCH", body }),
  reorder: (ids: number[]) => api("/dm-packages/order", { method: "PUT", body: { ids } }),
};
