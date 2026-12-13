import { api, apiUpload } from "@/lib/api";

/** v2.30: group chats made by the Boss. */
export type GroupPriority = "high" | "normal" | "low" | "muted";

export interface GroupSummary {
  id: number; name: string; description: string | null; color: string; priority: GroupPriority; priority_label: string;
  confidential: boolean; closed: boolean; member: boolean; unread: number;
  members: { id: number; name: string }[]; last_message: string | null; last_at: string; can_manage: boolean;
}

export interface GroupFile {
  id: number; name: string; content_type: string; size_bytes: number; inline: boolean; from_drive: boolean; url: string;
}

export interface GroupMessage {
  id: number; group_id: number; parent_id: number | null; author: { id: number; full_name: string } | null;
  system: boolean; body: string; created_at: string; edited_at: string | null; deleted: boolean; files: GroupFile[];
}

export interface GroupThread {
  group: GroupSummary; messages: GroupMessage[];
  reads: { user_id: number; name: string; last_read_id: number }[]; has_more: boolean;
}

export interface GroupInput {
  name: string; description?: string | null; color?: string; priority: GroupPriority; confidential: boolean;
  member_ids?: number[];
}

export const groupsService = {
  list: () => api<GroupSummary[]>("/groups"),
  unread: () => api<{ unread: number }>("/groups/unread"),
  create: (input: GroupInput) => api<{ id: number }>("/groups", { method: "POST", body: input }),
  update: (id: number, input: GroupInput) => api<{ id: number }>(`/groups/${id}`, { method: "PUT", body: input }),
  close: (id: number) => api<{ id: number }>(`/groups/${id}/close`, { method: "POST" }),
  thread: (id: number, p: { before_id?: number; after_id?: number; q?: string } = {}) => {
    const qs = new URLSearchParams();
    if (p.before_id) qs.set("before_id", String(p.before_id));
    if (p.after_id) qs.set("after_id", String(p.after_id));
    if (p.q) qs.set("q", p.q);
    const s = qs.toString();
    return api<GroupThread>(`/groups/${id}/messages${s ? `?${s}` : ""}`);
  },
  post: (id: number, body: string, opts: { parentId?: number | null; files?: File[]; driveIds?: number[] } = {}) => {
    const f = new FormData();
    f.append("body", body);
    if (opts.parentId) f.append("parent_id", String(opts.parentId));
    if (opts.driveIds?.length) f.append("drive_file_ids", opts.driveIds.join(","));
    for (const file of opts.files ?? []) f.append("files", file);
    return apiUpload<GroupMessage>(`/groups/${id}/messages`, f);
  },
  edit: (id: number, messageId: number, body: string) =>
    api<GroupMessage>(`/groups/${id}/messages/${messageId}`, { method: "PUT", body: { body } }),
  remove: (id: number, messageId: number) => api<GroupMessage>(`/groups/${id}/messages/${messageId}`, { method: "DELETE" }),
  read: (id: number, lastId: number) => api<{ last_read_id: number | null }>(`/groups/${id}/read`, { method: "POST", body: { last_id: lastId } }),
};

export const PRIORITY_INFO: Record<GroupPriority, { label: string; help: string; tone: string }> = {
  high: { label: "High", help: "Phone alert for every message, stays on screen until opened, strong vibration. Pinned on top.", tone: "bg-red-100 text-red-700" },
  normal: { label: "Normal", help: "Normal phone notification for every message.", tone: "bg-sky-100 text-sky-700" },
  low: { label: "Low", help: "No phone notification. Only the unread count in Groups.", tone: "bg-slate-100 text-slate-600" },
  muted: { label: "Muted", help: "Nothing at all, except when someone @mentions you.", tone: "bg-slate-100 text-slate-500" },
};

export const GROUP_COLORS: Record<string, string> = {
  navy: "#243d6c", red: "#dc2626", amber: "#d97706", green: "#16a34a", teal: "#0d9488", purple: "#7c3aed", pink: "#db2777", slate: "#475569",
};
