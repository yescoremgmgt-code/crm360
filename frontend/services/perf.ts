import { api } from "@/lib/api";

/** v2.119: Speed report (Boss). Times are in seconds. */
export interface PerfDevice {
  device: string | null; os: string | null; browser: string | null; installed: boolean | null; memory_gb: number | null;
  cpus: number | null; net: string | null; screen_w: number | null; app_version: string | null;
}
export interface PerfReport {
  days: number;
  overall: { kind: string; samples: number; median_s: number | null; p90_s: number | null }[];
  pages: { path: string; kind: string; samples: number; median_s: number | null; p90_s: number | null; max_s: number | null }[];
  people: { user_id: number | null; name: string; samples: number; median_s: number | null; p90_s: number | null; timeouts: number; device: PerfDevice | null }[];
  by_memory: { memory_gb: number | null; samples: number; median_s: number | null; p90_s: number | null }[];
  slowest: { at: string; name: string; kind: string; path: string; seconds: number | null; timed_out: boolean; requests: number | null; device: PerfDevice | null }[];
  users: { id: number; name: string }[];
}

export const perfService = {
  report: (days: number, userId: string, kind: string) => {
    const q = new URLSearchParams({ days: String(days) });
    if (userId) q.set("user_id", userId);
    if (kind) q.set("kind", kind);
    return api<PerfReport>(`/perf/report?${q}`);
  },
};
