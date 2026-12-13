import { api } from "@/lib/api";

export type AssignScope = "none" | "selected" | "everyone";

export interface AssignPermission {
  user_id: number;
  full_name: string;
  scope: AssignScope;
  user_ids: number[];
  department_ids: number[];
  summary: string;
}

export interface AssignOverviewRow extends AssignPermission {
  username: string;
  is_active: boolean;
  department_id: number | null;
}

export const assignPermissionsService = {
  overview: () => api<AssignOverviewRow[]>("/users/assign-permissions/overview"),
  get: (userId: number) => api<AssignPermission>(`/users/${userId}/assign-permission`),
  save: (userId: number, body: { scope: AssignScope; user_ids: number[]; department_ids: number[] }) =>
    api<AssignPermission>(`/users/${userId}/assign-permission`, { method: "PUT", body }),
};
