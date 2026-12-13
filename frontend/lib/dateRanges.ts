/** v2.12.1: date presets (India time), shared by the Sales Orders date filter. */
export type DatePreset = "all" | "today" | "yesterday" | "7d" | "30d" | "month" | "last_month" | "custom";

export const DATE_PRESETS: [DatePreset, string][] = [
  ["all", "All time"], ["today", "Today"], ["yesterday", "Yesterday"], ["7d", "Last 7 days"], ["30d", "Last 30 days"],
  ["month", "This month"], ["last_month", "Last month"], ["custom", "Custom dates"],
];

const iso = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

/** The from/to dates (YYYY-MM-DD) of a preset; empty strings for "all time". */
export function presetRange(p: DatePreset): { start: string; end: string } {
  const now = new Date();
  const day = (offset: number) => { const d = new Date(now); d.setDate(d.getDate() + offset); return iso(d); };
  const today = iso(now);
  const [y, m] = today.split("-").map(Number);
  switch (p) {
    case "today": return { start: today, end: today };
    case "yesterday": return { start: day(-1), end: day(-1) };
    case "7d": return { start: day(-6), end: today };
    case "30d": return { start: day(-29), end: today };
    case "month": return { start: `${today.slice(0, 7)}-01`, end: today };
    case "last_month": {
      const first = new Date(Date.UTC(m === 1 ? y - 1 : y, m === 1 ? 11 : m - 2, 1));
      const last = new Date(Date.UTC(y, m - 1, 0));
      return { start: first.toISOString().slice(0, 10), end: last.toISOString().slice(0, 10) };
    }
    default: return { start: "", end: "" };
  }
}
