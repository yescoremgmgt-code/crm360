import { api } from "@/lib/api";
import type { ActivityEntry, Department, EmployeeInput, User, UserWithTempPassword } from "@/types";

export const usersService = {
  list: (params: { role?: "admin" | "employee"; q?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.role) qs.set("role", params.role);
    if (params.q) qs.set("q", params.q);
    const s = qs.toString();
    return api<User[]>(`/users${s ? `?${s}` : ""}`);
  },
  bySlug: (slug: string) => api<User>(`/users/by-slug/${encodeURIComponent(slug)}`),
  create: (input: EmployeeInput) => api<UserWithTempPassword>("/users", { method: "POST", body: input }),
  update: (id: number, input: Partial<EmployeeInput>) =>
    api<User>(`/users/${id}`, { method: "PATCH", body: input }),
  resetPassword: (id: number) =>
    api<UserWithTempPassword>(`/users/${id}/reset-password`, { method: "POST" }),
  setActive: (id: number, isActive: boolean) =>
    api<User>(`/users/${id}/active`, { method: "POST", body: { is_active: isActive } }),
  activity: (id: number, limit = 50) => api<ActivityEntry[]>(`/users/${id}/activity?limit=${limit}`),
  departments: () => api<Department[]>("/departments"),
};
