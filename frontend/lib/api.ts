// Small fetch wrapper for the Yes Print CRM 360 API.
// Requests go to /api/* on the same origin (proxied to FastAPI by next.config.ts).

export const SESSION_COOKIE = "ct360_session";
export const CSRF_COOKIE = "ct360_csrf";

export interface FieldError {
  field: string;
  message: string;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public field?: string | null,
    public fields?: FieldError[],
  ) {
    super(message);
  }
}

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

/** v2.119: how many page requests are running — the Speed report uses it to see when a page has finished loading.
 * Background checks (pulse, speed samples) don't count. */
const QUIET_PATHS = ["/me/pulse", "/perf", "/health"];
export const apiActivity = { inflight: 0, lastEnd: 0, started: 0 };
function track(path: string, start: boolean) {
  if (QUIET_PATHS.some((p) => path.startsWith(p))) return;
  if (start) { apiActivity.inflight += 1; apiActivity.started += 1; }
  else { apiActivity.inflight = Math.max(0, apiActivity.inflight - 1); apiActivity.lastEnd = typeof performance !== "undefined" ? performance.now() : 0; }
}

interface Options {
  method?: Method;
  body?: unknown;
  signal?: AbortSignal;
}

export async function api<T>(path: string, { method = "GET", body, signal }: Options = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }

  track(path, true);
  let res: Response;
  let data: any = null; // eslint-disable-line @typescript-eslint/no-explicit-any
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials: "same-origin",
      cache: "no-store",
      signal,
    });
    if (res.status === 204) return undefined as T;
    data = await res.json().catch(() => null);
  } finally {
    track(path, false);
  }

  if (!res.ok) {
    const err = data?.error ?? {};
    const apiErr = new ApiError(
      res.status,
      err.code ?? "error",
      err.message ?? "Request failed. Please try again.",
      err.field,
      err.fields,
    );
    // Session expired or revoked: send the user back to the login page.
    if (res.status === 401 && !path.startsWith("/auth/") && typeof window !== "undefined") {
      window.location.href = "/login?expired=1";
    }
    if (apiErr.code === "password_change_required" && typeof window !== "undefined") {
      window.location.href = "/change-password";
    }
    throw apiErr;
  }
  return data as T;
}

/** Upload a file (multipart/form-data) with the CSRF header. */
export async function apiUpload<T>(path: string, form: FormData): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const csrf = readCookie(CSRF_COOKIE);
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const res = await fetch(`/api${path}`, { method: "POST", headers, body: form, credentials: "same-origin" });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error ?? {};
    throw new ApiError(res.status, err.code ?? "error", err.message ?? "Upload failed.", err.field, err.fields);
  }
  return data as T;
}

/** v2.105: send raw bytes (one piece of a big file) with the CSRF header. */
export async function apiPutBytes<T>(path: string, body: Blob): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", "Content-Type": "application/octet-stream" };
  const csrf = readCookie(CSRF_COOKIE);
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const res = await fetch(`/api${path}`, { method: "PUT", headers, body, credentials: "same-origin" });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error ?? {};
    throw new ApiError(res.status, err.code ?? "error", err.message ?? `Upload failed (${res.status}).`, err.field, err.fields);
  }
  return data as T;
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.fields?.length) {
      return err.fields.map((f) => (f.field ? `${f.field}: ${f.message}` : f.message)).join(" · ");
    }
    return err.message;
  }
  return "Could not reach the server. Check that the backend is running.";
}
