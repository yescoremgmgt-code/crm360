import { api } from "@/lib/api";
import type { Announcement, NotificationPage } from "@/types";

export const notificationsService = {
  list: (opts: { unread_only?: boolean; page?: number; page_size?: number } = {}) => {
    const qs = new URLSearchParams();
    if (opts.unread_only) qs.set("unread_only", "true");
    if (opts.page) qs.set("page", String(opts.page));
    if (opts.page_size) qs.set("page_size", String(opts.page_size));
    return api<NotificationPage>(`/notifications?${qs.toString()}`);
  },
  unreadCount: () => api<{ unread: number }>("/notifications/unread-count"),
  markRead: (id: number) => api<void>(`/notifications/${id}/read`, { method: "POST" }),
  markAllRead: () => api<void>("/notifications/read-all", { method: "POST" }),

  announcements: (includeExpired = false) =>
    api<Announcement[]>(`/announcements${includeExpired ? "?include_expired=true" : ""}`),
  createAnnouncement: (a: { title: string; body: string; is_pinned: boolean; expires_at: string | null; notify_team: boolean }) =>
    api<Announcement>("/announcements", { method: "POST", body: a }),
  updateAnnouncement: (id: number, a: Partial<{ title: string; body: string; is_pinned: boolean; expires_at: string | null }>) =>
    api<Announcement>(`/announcements/${id}`, { method: "PATCH", body: a }),
  deleteAnnouncement: (id: number) => api<void>(`/announcements/${id}`, { method: "DELETE" }),
};
