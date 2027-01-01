import { api, ApiError, CSRF_COOKIE, readCookie } from "@/lib/api";

/** v2.31: Video Jobs for the Video Editor work role. */
export type VideoStatus = "assigned" | "in_progress" | "submitted" | "returned" | "client_review" | "verified" | "cancelled";
/** v2.46: graphic jobs share this system */
export type JobKind = "video" | "graphic";
export type VideoTab = "active" | "to_check" | "completed" | "cancelled";

export interface VideoClient { id: number; name: string; phone: string | null; note: string | null; hidden: boolean }
interface Ref { id: number; name: string }

export interface VideoJob {
  id: number; code: string; title: string; status: VideoStatus; status_label: string;
  client: Ref | null; editor: Ref | null; giver: Ref | null; self_created: boolean;
  due_date: string | null; overdue: boolean; created_at: string; submitted_at: string | null; verified_at: string | null;
  return_note: string | null; output_count?: number; graphics?: number;
  kind: JobKind; category: string | null; category_label: string; job_date: string | null;
  internal_rejections: number; client_rejections: number; client_feedback: string | null;
  posted_on: string | null; posted_platform: string | null; posted_link: string | null;
}

export interface VideoFile {
  id: number; kind: "reference" | "output"; name: string; content_type: string; size_bytes: number; inline: boolean;
  uploaded_by: string | null; uploaded_by_id: number | null; created_at: string; url: string;
  page_count?: number | null; graphics?: number;
}

export interface VideoJobDetail extends VideoJob {
  instructions: string | null; files: VideoFile[];
  events: { id: number; action: string; label: string; note: string | null; actor: string; created_at: string }[];
  pending_uploads: { upload_id: string; name: string; kind: string; size_bytes: number; received_bytes: number }[];
  can: { start: boolean; upload_output: boolean; upload_reference: boolean; submit: boolean; check: boolean;
    client_decide?: boolean; manage: boolean; reopen: boolean; comment: boolean; correct_graphics?: boolean };
  /** v2.114: graphic jobs — images = 1 each, PDFs = their pages; the Boss can correct it */
  graphics_info?: { count: number; from_files: number; corrected: boolean; by: string | null; at: string | null };
  chunk_size: number; max_file_bytes: number; categories?: Record<string, string>;
}

export interface VideoPeople {
  editors: Ref[]; checkers: Ref[]; default_checker_id: number | null;
  me: { id: number; is_boss: boolean; is_editor: boolean; is_giver: boolean };
  categories: Record<string, string>; default_category: string;
}

export interface VideoList {
  jobs: VideoJob[]; counts: { active: number; to_check: number };
  storage: { used_bytes: number; used: string; free: string | null; warning: string | null } | null;
}

function qs(p: Record<string, string | number | boolean | null | undefined>) {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  const t = s.toString();
  return t ? `?${t}` : "";
}

export const videoJobsService = {
  people: (kind: JobKind = "video") => api<VideoPeople>(`/video-jobs/people${qs({ kind })}`),
  clients: (q?: string, kind: JobKind = "video") => api<VideoClient[]>(`/video-clients${qs({ q, kind })}`),
  createClient: (body: { name: string; phone?: string | null; note?: string | null }, kind: JobKind = "video") =>
    api<VideoClient>(`/video-clients${qs({ kind })}`, { method: "POST", body }),
  updateClient: (id: number, body: Partial<{ name: string; phone: string | null; note: string | null; hidden: boolean }>) =>
    api<VideoClient>(`/video-clients/${id}`, { method: "PATCH", body }),
  list: (p: { tab: VideoTab; client_id?: number | null; editor_id?: number | null; q?: string; kind?: JobKind }) =>
    api<VideoList>(`/video-jobs${qs(p)}`),
  create: (body: { client_id: number; title: string; instructions?: string | null; due_date?: string | null;
    editor_id?: number | null; giver_id?: number | null; kind: JobKind; category?: string; job_date?: string | null }) =>
    api<{ id: number }>("/video-jobs", { method: "POST", body }),
  get: (id: number) => api<VideoJobDetail>(`/video-jobs/${id}`),
  update: (id: number, body: Partial<{ client_id: number; title: string; instructions: string | null; due_date: string | null; category: string; job_date: string }>) =>
    api<VideoJobDetail>(`/video-jobs/${id}`, { method: "PATCH", body }),
  act: (id: number, action: "start" | "submit" | "verify" | "send-back" | "cancel" | "reopen" | "comments", note?: string) =>
    api<VideoJobDetail>(`/video-jobs/${id}/${action}`, { method: "POST", body: { note: note ?? null } }),
  /** v2.46 level 2: the assignee records the client's answer */
  clientDecision: (id: number, approved: boolean, feedback?: string) =>
    api<VideoJobDetail>(`/video-jobs/${id}/client-decision`, { method: "POST", body: { approved, feedback: feedback || null } }),
  reassign: (id: number, editorId: number, note?: string) =>
    api<VideoJobDetail>(`/video-jobs/${id}/reassign`, { method: "POST", body: { editor_id: editorId, note: note ?? null } }),
  /** v2.114: Boss — set how many graphics a job counts as (null = count from the files) */
  setGraphicsCount: (id: number, count: number | null) =>
    api<VideoJobDetail>(`/video-jobs/${id}/graphics-count`, { method: "PUT", body: { count } }),
  removeFile: (id: number, fileId: number) => api<VideoJobDetail>(`/video-jobs/${id}/files/${fileId}`, { method: "DELETE" }),
  cancelUpload: (id: number, uploadId: string) => api(`/video-jobs/${id}/uploads/${uploadId}`, { method: "DELETE" }),

  /**
   * Upload one file in 16 MB pieces (Cloudflare refuses single requests over 100 MB). If the connection drops it
   * waits, asks the server how much arrived, and carries on. Pass `resumeId` to continue an earlier upload of the
   * same file after a page reload.
   */
  async upload(jobId: number, file: File, kind: "reference" | "output", onProgress: (sent: number) => void,
    signal?: AbortSignal, resumeId?: string): Promise<void> {
    let id = resumeId;
    let chunk = 16 * 1024 * 1024;
    let offset = 0;
    if (id) {
      const st = await api<{ received_bytes: number; size_bytes: number }>(`/video-jobs/${jobId}/uploads/${id}`);
      if (st.size_bytes !== file.size) throw new Error("That isn't the same file (the size is different). Choose the original file.");
      offset = st.received_bytes;
    } else {
      const start = await api<{ upload_id: string; chunk_size: number }>(`/video-jobs/${jobId}/uploads`, {
        method: "POST", body: { name: file.name, size: file.size, kind },
      });
      id = start.upload_id;
      chunk = start.chunk_size;
    }
    onProgress(offset);
    let failures = 0;
    while (offset < file.size) {
      if (signal?.aborted) throw new Error("Upload paused.");
      try {
        const r = await putChunk(jobId, id, offset, file.slice(offset, offset + chunk), signal);
        offset = r.received_bytes;
        failures = 0;
        onProgress(offset);
        if (r.done) return;
      } catch (e) {
        if (e instanceof ApiError || signal?.aborted || ++failures > 12) throw e;
        await new Promise((res) => setTimeout(res, Math.min(30000, 1500 * failures)));
        const st = await api<{ received_bytes: number }>(`/video-jobs/${jobId}/uploads/${id}`).catch(() => null);
        if (st) offset = st.received_bytes;
      }
    }
  },
};

async function putChunk(jobId: number, id: string, offset: number, blob: Blob, signal?: AbortSignal) {
  const res = await fetch(`/api/video-jobs/${jobId}/uploads/${id}?offset=${offset}`, {
    method: "PUT", body: blob, credentials: "same-origin", signal,
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": readCookie(CSRF_COOKIE) ?? "" },
  });
  if (!res.ok) {
    let msg = "Upload failed.";
    try {
      const j = await res.json();
      msg = j?.error?.message ?? j?.detail ?? msg;
    } catch { /* not JSON: a network / proxy problem */ }
    if (res.status >= 500 || res.status === 0) throw new Error(msg);
    throw new ApiError(res.status, "upload_error", msg);
  }
  return (await res.json()) as { received_bytes: number; done: boolean };
}

export const VIDEO_STATUS_TONE: Record<VideoStatus, string> = {
  assigned: "bg-slate-100 text-slate-700", in_progress: "bg-sky-100 text-sky-700", submitted: "bg-amber-100 text-amber-800",
  returned: "bg-red-100 text-red-700", client_review: "bg-violet-100 text-violet-700",
  verified: "bg-emerald-100 text-emerald-700", cancelled: "bg-slate-100 text-slate-500",
};
