import { api } from "@/lib/api";
import type { CommandCenter, Report } from "@/types";

export interface ReportParams {
  start: string;
  end: string;
  employee_id?: number;
  department_id?: number;
}

function qs(p: Record<string, string | number | undefined>): string {
  const s = new URLSearchParams();
  Object.entries(p).forEach(([k, v]) => v !== undefined && v !== "" && s.set(k, String(v)));
  return s.toString();
}

export const reportsService = {
  commandCenter: () => api<CommandCenter>("/dashboard/command-center"),
  report: (p: ReportParams) => api<Report>(`/reports?${qs({ ...p })}`),
  /** Download link (the browser sends the session cookie; access is checked on the server). */
  exportUrl: (p: ReportParams, format: "xlsx" | "csv", section?: string) =>
    `/api/reports/export?${qs({ ...p, format, section })}`,
};
