"use client";

/** The office-hours date + time picker (moved out of DesignPanel in v2.119 so the order page can load DesignPanel
 * only when needed). */
export const OFFICE_TIMES: { value: string; label: string }[] = (() => {
  const out: { value: string; label: string }[] = [];
  for (let m = 10 * 60; m <= 19 * 60; m += 15) {
    const h = Math.floor(m / 60);
    const mm = String(m % 60).padStart(2, "0");
    const h12 = h % 12 === 0 ? 12 : h % 12;
    out.push({ value: `${String(h).padStart(2, "0")}:${mm}`, label: `${h12}:${mm} ${h < 12 ? "AM" : "PM"}` });
  }
  return out;
})();

export function DateTimeInput({ label, value, onChange, past }: { label: string; value: string; onChange: (v: string) => void; past?: boolean }) {
  const [day, time] = value ? value.split("T") : ["", ""];
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const set = (d: string, t: string) => onChange(d || t ? `${d || today}T${t || "10:00"}` : "");
  return (
    <div className="block text-sm">
      <span className="mb-1.5 block font-medium text-slate-700">{label}</span>
      <div className="flex gap-2">
        <input
          type="date"
          value={day}
          aria-label={`${label} — date`}
          max={past ? today : undefined}
          min={past ? undefined : today}
          onChange={(e) => set(e.target.value, time)}
          className="block w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
        />
        <select
          value={time ?? ""}
          aria-label={`${label} — time`}
          onChange={(e) => set(day, e.target.value)}
          className="block w-32 shrink-0 rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm"
        >
          <option value="">Time…</option>
          {OFFICE_TIMES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
        </select>
      </div>
      {value && (
        <button type="button" onClick={() => onChange("")} className="mt-1 text-xs text-slate-500 underline">Clear</button>
      )}
    </div>
  );
}
