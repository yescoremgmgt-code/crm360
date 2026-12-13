import { api } from "@/lib/api";
import type { ConversationSummary, Message, Revision, SearchHit, Thread } from "@/types";

export const conversationsService = {
  thread: (taskId: number, opts: { before_id?: number; after_id?: number; limit?: number } = {}) => {
    const qs = new URLSearchParams();
    Object.entries(opts).forEach(([k, v]) => v !== undefined && qs.set(k, String(v)));
    const s = qs.toString();
    return api<Thread>(`/tasks/${taskId}/comments${s ? `?${s}` : ""}`);
  },
  send: (taskId: number, body: string, parentId?: number | null, attachmentIds: number[] = [], driveFileIds: number[] = []) =>
    api<Message>(`/tasks/${taskId}/comments`, {
      method: "POST",
      body: { body, parent_id: parentId ?? null, attachment_ids: attachmentIds, drive_file_ids: driveFileIds },
    }),
  edit: (id: number, body: string) => api<Message>(`/comments/${id}`, { method: "PATCH", body: { body } }),
  remove: (id: number) => api<Message>(`/comments/${id}`, { method: "DELETE" }),
  revisions: (id: number) => api<Revision[]>(`/comments/${id}/revisions`),
  markRead: (taskId: number, lastId: number) =>
    api<void>(`/tasks/${taskId}/comments/read`, { method: "POST", body: { last_read_comment_id: lastId } }),
  search: (taskId: number, q: string) =>
    api<SearchHit[]>(`/tasks/${taskId}/comments/search?q=${encodeURIComponent(q)}`),
  list: (opts: { assignee_id?: number; awaiting?: boolean } = {}) => {
    const qs = new URLSearchParams();
    if (opts.assignee_id) qs.set("assignee_id", String(opts.assignee_id));
    if (opts.awaiting) qs.set("awaiting", "true");
    const s = qs.toString();
    return api<ConversationSummary[]>(`/conversations${s ? `?${s}` : ""}`);
  },
  unreadCount: () => api<{ unread: number }>("/conversations/unread-count"),
};
