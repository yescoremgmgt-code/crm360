import { api, ApiError, CSRF_COOKIE, readCookie } from "@/lib/api";

/** v2.17: My Drive and Password Vault. */
export interface DriveFolder { id: number; name: string; parent_id: number | null; created_at: string; deleted_at: string | null }
export interface DriveFile {
  id: number; name: string; folder_id: number | null; size_bytes: number; content_type: string; preview: boolean;
  created_at: string; updated_at: string; deleted_at: string | null;
}
export interface DriveListing {
  owner: { id: number; full_name: string };
  own: boolean;
  folder_id: number | null;
  breadcrumb: { id: number; name: string }[];
  trash: boolean;
  folders: DriveFolder[];
  files: DriveFile[];
  usage: { used_bytes: number; trash_bytes: number; quota_bytes: number };
  chunk_size: number;
  trash_days: number;
}
export interface DriveMe { drive: boolean; vault: boolean; is_boss: boolean; disk_free_bytes: number | null }
export interface AccessRow {
  id: number; full_name: string; designation: string | null; is_boss: boolean; drive_enabled: boolean; vault_enabled: boolean; ads_enabled: boolean; marketing_enabled?: boolean;
  drive_quota_mb: number; used_bytes: number; files: number; vault_logins: number;
}

export interface VaultEntry {
  id: number; title: string; website: string | null; username: string | null; has_password: boolean; has_notes: boolean;
  owner: { id: number; full_name: string | null }; mine: boolean; shared_with_me: boolean; can_edit: boolean; can_delete: boolean;
  shares: { user_id: number; full_name: string | null; can_edit: boolean }[] | null;
  updated_at: string;
}
export interface VaultLogRow { id: number; entry_id: number | null; entry_title: string; user_name: string | null; action: string; detail: string | null; created_at: string }

const qs = (p: Record<string, string | number | boolean | null | undefined>) =>
  new URLSearchParams(Object.entries(p).filter(([, v]) => v !== undefined && v !== null && v !== "" && v !== false)
    .map(([k, v]) => [k, String(v)])).toString();

export const driveService = {
  me: () => api<DriveMe>("/drive/me"),
  list: (p: { folder_id?: number | null; owner_id?: number | null; q?: string; trash?: boolean }) => api<DriveListing>(`/drive?${qs(p)}`),
  allFolders: () => api<{ id: number; path: string }[]>("/drive/folders/all"),
  newFolder: (name: string, parent_id: number | null) => api<DriveFolder>("/drive/folders", { method: "POST", body: { name, parent_id } }),
  renameFolder: (id: number, name: string) => api<DriveFolder>(`/drive/folders/${id}`, { method: "PATCH", body: { name } }),
  moveFolder: (id: number, target: number | null) => api<DriveFolder>(`/drive/folders/${id}`, { method: "PATCH", body: { move: true, target_folder_id: target } }),
  renameFile: (id: number, name: string) => api<DriveFile>(`/drive/files/${id}`, { method: "PATCH", body: { name } }),
  moveFile: (id: number, target: number | null) => api<DriveFile>(`/drive/files/${id}`, { method: "PATCH", body: { move: true, target_folder_id: target } }),
  trash: (ref: { file_id?: number; folder_id?: number }) => api<{ ok: boolean }>("/drive/trash", { method: "POST", body: ref }),
  restore: (ref: { file_id?: number; folder_id?: number }) => api<{ ok: boolean }>("/drive/restore", { method: "POST", body: ref }),
  deleteForever: (ref: { file_id?: number; folder_id?: number }) => api<{ ok: boolean }>("/drive/delete-forever", { method: "POST", body: ref }),
  emptyTrash: () => api<{ removed: number }>("/drive/empty-trash", { method: "POST" }),
  fileUrl: (id: number, inline = false) => `/api/drive/files/${id}/content${inline ? "?inline=true" : ""}`,
  people: () => api<AccessRow[]>("/drive-vault/people"),
  setAccess: (id: number, body: { drive_enabled?: boolean; vault_enabled?: boolean; ads_enabled?: boolean; marketing_enabled?: boolean; drive_quota_mb?: number }) =>
    api<{ drive_enabled: boolean; vault_enabled: boolean; ads_enabled: boolean; marketing_enabled?: boolean; drive_quota_mb: number }>(`/drive-vault/people/${id}`, { method: "PATCH", body }),

  /**
   * Upload one file in pieces (any size; Cloudflare refuses single requests over 100 MB). Continues after a dropped
   * connection: on a network error it waits, asks the server how much it has, and goes on from there.
   */
  async upload(file: File, folderId: number | null, onProgress: (sent: number) => void, signal?: AbortSignal): Promise<void> {
    const start = await api<{ upload_id: string; received_bytes: number; chunk_size: number }>("/drive/uploads", {
      method: "POST", body: { name: file.name, size: file.size, folder_id: folderId },
    });
    const id = start.upload_id;
    const chunk = start.chunk_size;
    let offset = 0;
    let failures = 0;
    if (file.size === 0) {
      await putChunk(id, 0, new Blob([]), signal);
      onProgress(0);
      return;
    }
    while (offset < file.size) {
      if (signal?.aborted) {
        await api(`/drive/uploads/${id}`, { method: "DELETE" }).catch(() => undefined);
        throw new Error("Upload cancelled.");
      }
      try {
        const r = await putChunk(id, offset, file.slice(offset, offset + chunk), signal);
        offset = r.received_bytes;
        failures = 0;
        onProgress(offset);
        if (r.done) return;
      } catch (e) {
        if (e instanceof ApiError || signal?.aborted || ++failures > 8) throw e;
        await new Promise((res) => setTimeout(res, Math.min(30000, 1500 * failures)));
        const st = await api<{ received_bytes: number }>(`/drive/uploads/${id}`).catch(() => null);
        if (st) offset = st.received_bytes;
      }
    }
  },
};

async function putChunk(id: string, offset: number, blob: Blob, signal?: AbortSignal) {
  const res = await fetch(`/api/drive/uploads/${id}?offset=${offset}`, {
    method: "PUT", body: blob, credentials: "same-origin", signal,
    // the server refuses any change without the security token the rest of the app sends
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

export const vaultService = {
  list: (p: { q?: string; scope?: "mine" | "all"; owner_id?: number | null }) =>
    api<{ items: VaultEntry[]; is_boss: boolean }>(`/vault?${qs(p)}`),
  generate: (length = 16) => api<{ password: string }>(`/vault/generate?length=${length}`),
  create: (body: { title: string; website?: string | null; username?: string | null; password?: string | null; notes?: string | null; owner_id?: number | null }) =>
    api<VaultEntry>("/vault", { method: "POST", body }),
  update: (id: number, body: { title: string; website?: string | null; username?: string | null; password?: string | null; notes?: string | null }) =>
    api<VaultEntry>(`/vault/${id}`, { method: "PUT", body }),
  remove: (id: number) => api<{ deleted: boolean }>(`/vault/${id}`, { method: "DELETE" }),
  reveal: (id: number, action: "view" | "copy") =>
    api<{ id: number; username: string | null; password: string | null; notes: string | null }>(`/vault/${id}/reveal?action=${action}`, { method: "POST" }),
  share: (id: number, user_id: number, can_edit: boolean) => api<VaultEntry>(`/vault/${id}/share`, { method: "POST", body: { user_id, can_edit } }),
  unshare: (id: number, user_id: number) => api<VaultEntry>(`/vault/${id}/share/${user_id}`, { method: "DELETE" }),
  log: (entryId?: number) => api<VaultLogRow[]>(`/vault-log${entryId ? `?entry_id=${entryId}` : ""}`),
};

export function bytes(n: number): string {
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(2)} GB`;
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  if (n >= 1024) return `${Math.round(n / 1024)} KB`;
  return `${n} B`;
}
