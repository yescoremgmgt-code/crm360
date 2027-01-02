"use client";

import { CheckCircle2, Hand, Users } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useVisibleInterval } from "@/lib/visible";

/** v2.29: designers mark themselves present; orders go automatically and fairly to present designers. */
const hm = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

interface Board {
  day: string; me_designer: boolean; me_present: boolean; can_manage: boolean; waiting_for_designer: number;
  assigned_now?: number;
  designers: { id: number; name: string; present: boolean; jobs_today: number; marked_at: string | null; first_marked_at?: string | null;
    app_on?: boolean; app_seen_at?: string | null; // v2.103: the CRM 360 Windows app
    open_orders?: number; free_at?: string | null }[];
  // v2.72: the Order Pool
  pool?: { id: number; order_code: string; customer_name: string; submitted_at: string | null }[];
  next_assignment_at?: string | null;
  gap_minutes?: number;
}

export function DesignerAttendance({ mode, onChange }: { mode: "self" | "board"; onChange?: () => void }) {
  const [data, setData] = useState<Board | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | "me" | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Board>("/designers/attendance").then(setData).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(() => {
    load();
  }, [load]);
  useVisibleInterval(load, 60_000); // v2.119: paused while the app is in the background

  async function mark(present: boolean, userId?: number) {
    setBusy(userId ?? "me");
    setError(null);
    try {
      const r = await api<Board>("/designers/attendance", { method: "POST", body: { present, user_id: userId ?? null } });
      setData(r);
      setNote(r.assigned_now ? `${r.assigned_now} waiting order${r.assigned_now === 1 ? "" : "s"} handed out just now.` : null);
      onChange?.();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  if (!data) return error ? <Alert>{error}</Alert> : null;

  if (mode === "self") {
    if (!data.me_designer) return null;
    return (
      <Card className={cx("mb-4 flex flex-wrap items-center gap-3 p-4", data.me_present ? "ring-2 ring-emerald-200" : "ring-2 ring-amber-300")}>
        {data.me_present ? <CheckCircle2 className="h-6 w-6 text-emerald-600" aria-hidden /> : <Hand className="h-6 w-6 text-amber-600" aria-hidden />}
        <div className="min-w-0 flex-1">
          <p className="font-semibold text-slate-900">{data.me_present ? "You're marked present today" : "Mark yourself present to get today's design jobs"}</p>
          <p className="text-sm text-slate-600">
            {data.me_present ? "New orders are shared equally among the designers present today." : "Only designers who are present today get new orders."}
          </p>
          {note && <p className="mt-1 text-sm font-medium text-emerald-700">{note}</p>}
          {error && <p className="mt-1 text-sm text-red-700">{error}</p>}
        </div>
        {!data.me_present && <Button loading={busy === "me"} onClick={() => void mark(true)}>I&apos;m present today</Button>}
      </Card>
    );
  }

  const present = data.designers.filter((d) => d.present);
  return (
    <Card className="mb-5 p-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Users className="h-5 w-5 text-navy-700" aria-hidden />
        <h2 className="font-semibold text-slate-900">Designers present today</h2>
        <Badge tone={present.length ? "green" : "red"}>{present.length} of {data.designers.length}</Badge>
        {data.waiting_for_designer > 0 && <Badge tone="amber">Order Pool: {data.waiting_for_designer} order{data.waiting_for_designer === 1 ? "" : "s"} waiting</Badge>}
        {data.next_assignment_at && (
          <span className="text-xs text-slate-500">next one goes out at {hm(data.next_assignment_at)}</span>
        )}
        {data.me_designer && !data.me_present && (
          <Button className="ml-auto" loading={busy === "me"} onClick={() => void mark(true)}>I&apos;m present today</Button>
        )}
      </div>
      {error && <div className="mb-2"><Alert>{error}</Alert></div>}
      {note && <div className="mb-2"><Alert tone="green">{note}</Alert></div>}
      <ul className="flex flex-wrap gap-2">
        {data.designers.map((d) => (
          <li key={d.id} className={cx("flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm",
            d.present ? "border-emerald-300 bg-emerald-50 text-emerald-900" : "border-slate-200 bg-slate-50 text-slate-500")}>
            <span className={cx("h-2 w-2 rounded-full", d.present ? "bg-emerald-500" : "bg-slate-300")} />
            <span className="font-medium capitalize">{d.name}</span>
            {/* v2.50: when they marked present */}
            {d.present && (d.first_marked_at || d.marked_at) && (
              <span className="text-xs">· {new Date((d.first_marked_at || d.marked_at) as string).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}</span>
            )}
            <span className="text-xs">{d.open_orders ?? 0} open · {d.jobs_today} today</span>
            {data.can_manage && (d.app_on ? (
              <span className="rounded-full bg-emerald-100 px-1.5 text-[11px] font-medium text-emerald-800" title="CRM 360 Windows app is running">● app on</span>
            ) : d.app_seen_at ? (
              <span className="rounded-full bg-red-100 px-1.5 text-[11px] font-medium text-red-700" title="New-order pop-ups won't reach them">● app off since {hm(d.app_seen_at)}</span>
            ) : (
              <span className="rounded-full bg-slate-100 px-1.5 text-[11px] text-slate-500" title="Install it from My Profile">no app</span>
            ))}
            {d.present && d.free_at && <span className="text-xs text-amber-700">· next order after {hm(d.free_at)}</span>}
            {data.can_manage && (
              <button type="button" disabled={busy === d.id} onClick={() => void mark(!d.present, d.id)}
                className="ml-1 rounded-full bg-white/70 px-2 text-[11px] font-medium text-slate-700 ring-1 ring-slate-300 hover:bg-white disabled:opacity-50">
                {d.present ? "Mark absent" : "Mark present"}
              </button>
            )}
          </li>
        ))}
      </ul>
      {!!data.pool?.length && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50/60 p-2.5">
          <div className="mb-1 text-xs font-semibold text-amber-900">Order Pool (given out oldest first)</div>
          <ol className="flex flex-wrap gap-1.5 text-xs">
            {data.pool.map((o, i) => (
              <li key={o.id} className="rounded-md bg-white px-2 py-0.5 ring-1 ring-amber-200">
                {i + 1}. <b>{o.order_code}</b> · {o.customer_name}
              </li>
            ))}
          </ol>
        </div>
      )}
      <p className="mt-3 text-xs text-slate-500">
        Orders wait in the Order Pool and go out one at a time: each goes to the present designer with the fewest open orders,
        and a designer gets at most one new order every {data.gap_minutes ?? 15} minutes. Attendance starts fresh every morning.
      </p>
    </Card>
  );
}
