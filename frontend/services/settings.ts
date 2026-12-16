import { api } from "@/lib/api";

export interface SessionInfo {
  id: number;
  device: string;
  ip_address: string | null;
  created_at: string;
  last_seen_at: string | null;
  current: boolean;
}

export interface DepartmentRow {
  id: number;
  name: string;
  code: string;
  description: string | null;
  people: number;
}

export interface BackupInfo {
  name: string;
  created_at: string;
  database_bytes: number;
  files_bytes: number;
  files_total_bytes?: number;
  files_count?: number;
  kind?: "daily" | "update";
}

export interface SystemStatus {
  version: string;
  server?: { host: string };
  environment: string;
  secure_cookies: boolean;
  timezone: string;
  server_time: string;
  postgres_version: string | null;
  database_bytes: number | null;
  storage_bytes: number;
  storage_files: number;
  counts: { users: number; tasks: number; messages: number; files: number };
  live_connections: number;
  online_users: number;
  pg_dump_found: boolean;
  backups: BackupInfo[];
  last_backup_at: string | null;
  disk?: { disk_total: number; disk_used: number; disk_free: number; backups_bytes: number };
}

export interface DepartmentInput {
  name: string;
  code?: string | null;
  description?: string | null;
}

export const settingsService = {
  sessions: () => api<SessionInfo[]>("/auth/sessions"),
  revokeSession: (id: number) => api<void>(`/auth/sessions/${id}/revoke`, { method: "POST" }),
  revokeOthers: () => api<void>("/auth/sessions/revoke-others", { method: "POST" }),
  departments: () => api<DepartmentRow[]>("/settings/departments"),
  createDepartment: (input: DepartmentInput) =>
    api<DepartmentRow>("/settings/departments", { method: "POST", body: input }),
  updateDepartment: (id: number, input: DepartmentInput) =>
    api<DepartmentRow>(`/settings/departments/${id}`, { method: "PATCH", body: input }),
  status: () => api<SystemStatus>("/system/status"),
  backup: () => api<BackupInfo>("/system/backup", { method: "POST" }),
};

export interface ClaudeStatus {
  enabled: boolean;
  connector_url: string;
  public_base_url_set: boolean;
  connections: { id: number; app: string; user: string; connected_at: string; last_used_at: string | null }[];
}

export const claudeService = {
  status: () => api<ClaudeStatus>("/settings/claude"),
  setEnabled: (enabled: boolean) => api<ClaudeStatus>("/settings/claude", { method: "PUT", body: { enabled } }),
  disconnect: () => api<ClaudeStatus>("/settings/claude/disconnect", { method: "POST" }),
};
