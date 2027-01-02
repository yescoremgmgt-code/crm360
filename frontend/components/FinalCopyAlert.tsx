"use client";

import { Check, Clock, Image as ImageIcon, RotateCcw, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { Lightbox } from "@/components/Lightbox";
import { api, errorMessage } from "@/lib/api";
import { ordersService } from "@/services/orders";
import { useVisibleInterval } from "@/lib/visible";

/**
 * v2.94 (Boss, 27 Dec 2026): a big pop-up for Lallan Sir (plate role) and the Boss whenever a final copy is waiting
 * for approval — on every CRM page, with a sound, until it is approved / sent back (or snoozed for 10 minutes).
 */
type Waiting = {
  order_id: number; order_code: string; customer: string; product: string; quantity: number; unit: string;
  designer: string; since: string; waiting_minutes: number; link: string;
  images: { id: number; name: string; type: string }[];
};

const SNOOZE_KEY = "ct360.fcalert.snooze";
const POLL_MS = 30_000;

function ago(min: number): string {
  if (min < 1) return "just now";
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60);
  return h < 24 ? `${h} h ${min % 60} min` : `${Math.floor(h / 24)} day(s)`;
}

function beep() {
  try {
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    [0, 0.25].forEach((t) => {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.frequency.value = 880;
      g.gain.setValueAtTime(0.18, ctx.currentTime + t);
      g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + t + 0.22);
      o.connect(g).connect(ctx.destination);
      o.start(ctx.currentTime + t);
      o.stop(ctx.currentTime + t + 0.24);
    });
  } catch { /* sound is optional */ }
}

export function FinalCopyAlert() {
  const { user } = useAuth();
  const eligible = !!user && (user.role === "admin" || (user.work_roles ?? []).includes("plate"));
  const [list, setList] = useState<Waiting[]>([]);
  // v2.100.1: the item is chosen by its order id (not by position), and the one being reviewed is frozen —
  // the list refreshes every 30 s in any order, which could swap the picture and the Approve button to another order
  const [curId, setCurId] = useState<number | null>(null);
  const [reviewing, setReviewing] = useState<Waiting | null>(null);
  const [snoozedUntil, setSnoozedUntil] = useState(0);
  const [view, setView] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<"" | "ok" | "back">("");
  const [err, setErr] = useState<string | null>(null);
  const known = useRef<Set<number>>(new Set());
  const first = useRef(true);

  useEffect(() => {
    try { setSnoozedUntil(Number(localStorage.getItem(SNOOZE_KEY) || 0)); } catch { /* no storage */ }
  }, []);

  const load = useCallback(async () => {
    if (!eligible) return;
    try {
      const l = await api<Waiting[]>("/plate/awaiting-approval");
      const fresh = l.some((w) => !known.current.has(w.order_id));
      l.forEach((w) => known.current.add(w.order_id));
      setList(l);
      if (fresh && !first.current) {
        beep();
        setSnoozedUntil(0); // a new final copy always shows, even when snoozed
        try { localStorage.removeItem(SNOOZE_KEY); } catch { /* no storage */ }
      }
      first.current = false;
    } catch { /* offline: try again later */ }
  }, [eligible]);

  useEffect(() => {
    if (!eligible) return;
    void load();
    const onFocus = () => void load();
    window.addEventListener("focus", onFocus);
    return () => { window.removeEventListener("focus", onFocus); };
  }, [eligible, load]);
  useVisibleInterval(() => void load(), POLL_MS, eligible); // v2.119: paused while the app is in the background

  if (!eligible || list.length === 0) return null;
  const idx = Math.max(0, list.findIndex((x) => x.order_id === curId));
  const shown = list[idx];
  const w = reviewing ?? shown;
  const openReview = () => { setReviewing(shown); setView(true); setErr(null); };
  const closeReview = () => { setView(false); setReviewing(null); };
  const hidden = snoozedUntil > Date.now();
  const snooze = () => {
    const until = Date.now() + 10 * 60_000;
    setSnoozedUntil(until);
    try { localStorage.setItem(SNOOZE_KEY, String(until)); } catch { /* no storage */ }
  };

  async function decide(kind: "ok" | "back") {
    if (kind === "back" && reason.trim().length < 5) { setErr("Write what the designer must correct (at least 5 letters)."); return; }
    setBusy(kind);
    setErr(null);
    try {
      if (kind === "ok") await ordersService.plateApprove(w.order_id, reason.trim());
      else await ordersService.plateSendBack(w.order_id, reason.trim());
      setReason("");
      const done = w.order_id;
      closeReview();
      setList((l) => l.filter((x) => x.order_id !== done));
      setCurId(null);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  const imgs = w.images.filter((f) => (f.type || "").startsWith("image/"));
  const bar = (
    <div className="mx-auto flex max-w-4xl flex-wrap items-center gap-2 text-white">
      <div className="w-full text-sm text-white/90"><b>{w.order_code}</b> · {w.customer} · designer {w.designer}</div>
      <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000}
        placeholder="Remarks — needed only to send back (what to correct)"
        className="min-w-[220px] flex-1 rounded-lg border border-white/20 bg-white/10 px-3 py-2 text-sm text-white placeholder:text-white/50 focus:border-white/50 focus:outline-none" />
      <button type="button" disabled={!!busy} onClick={() => void decide("back")}
        className="rounded-lg bg-white/15 px-4 py-2 text-sm font-medium hover:bg-white/25 disabled:opacity-50">
        {busy === "back" ? "Sending back…" : "Send back to designer"}
      </button>
      <button type="button" disabled={!!busy} onClick={() => void decide("ok")}
        className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold hover:bg-emerald-500 disabled:opacity-50">
        {busy === "ok" ? "Approving…" : "Approve final copy"}
      </button>
      {err && <p className="w-full text-sm text-red-300">{err}</p>}
    </div>
  );

  return (
    <>
      {hidden ? (
        <button type="button" onClick={() => { setSnoozedUntil(0); try { localStorage.removeItem(SNOOZE_KEY); } catch { /* */ } }}
          className="fixed bottom-24 right-5 z-[60] inline-flex items-center gap-2 rounded-full bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xl ring-4 ring-indigo-200 hover:bg-indigo-700 print:hidden">
          <ImageIcon className="h-4 w-4" aria-hidden /> {list.length} final cop{list.length === 1 ? "y" : "ies"} to approve
        </button>
      ) : (
        <div role="alertdialog" aria-label="Final copy waiting for approval"
          className="fixed bottom-24 right-5 z-[60] w-[380px] max-w-[calc(100vw-2.5rem)] overflow-hidden rounded-2xl bg-white shadow-2xl ring-4 ring-indigo-400/60 print:hidden">
          <div className="flex items-center gap-2 bg-indigo-600 px-4 py-2.5 text-white">
            <span className="relative flex h-2.5 w-2.5"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-white opacity-75" /><span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-white" /></span>
            <span className="text-sm font-bold uppercase tracking-wide">Final copy to approve</span>
            {list.length > 1 && <span className="ml-auto rounded-full bg-white/20 px-2 py-0.5 text-xs font-semibold">{idx + 1} of {list.length}</span>}
          </div>
          <div className="flex gap-3 p-4">
            {imgs[0] ? (
              <button type="button" onClick={openReview} className="shrink-0 overflow-hidden rounded-lg ring-1 ring-slate-200 hover:ring-2 hover:ring-indigo-400" title="Open and zoom">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={ordersService.fileThumbUrl(imgs[0].id, 240)} alt="" className="h-24 w-24 object-cover" />
              </button>
            ) : <div className="flex h-24 w-24 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-400"><ImageIcon className="h-6 w-6" aria-hidden /></div>}
            <div className="min-w-0 flex-1">
              <Link href={w.link} className="font-mono text-sm font-semibold text-indigo-700 hover:underline">{w.order_code}</Link>
              <div className="truncate text-base font-semibold text-slate-900">{w.customer}</div>
              <div className="truncate text-xs text-slate-500">{w.product} × {w.quantity.toLocaleString("en-IN")} {w.unit}</div>
              <div className="mt-1 text-xs text-slate-600">Designer: <b>{w.designer}</b> · {imgs.length} image{imgs.length === 1 ? "" : "s"}</div>
              <div className="mt-0.5 inline-flex items-center gap-1 text-xs font-medium text-amber-700"><Clock className="h-3 w-3" aria-hidden /> waiting {ago(w.waiting_minutes)}</div>
            </div>
          </div>
          <div className="flex items-center gap-2 border-t border-slate-100 px-4 py-3">
            <button type="button" onClick={snooze} className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs text-slate-500 hover:bg-slate-100">
              <X className="h-3.5 w-3.5" aria-hidden /> Remind me in 10 min
            </button>
            {list.length > 1 && (
              <button type="button" onClick={() => setCurId(list[(idx + 1) % list.length].order_id)} className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs text-slate-600 hover:bg-slate-100">
                <RotateCcw className="h-3.5 w-3.5" aria-hidden /> Next
              </button>
            )}
            <button type="button" onClick={openReview} disabled={imgs.length === 0 && !w.images.length}
              className="ml-auto inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700">
              <Check className="h-4 w-4" aria-hidden /> Review now
            </button>
          </div>
        </div>
      )}
      {view && (imgs.length > 0 ? (
        <Lightbox
          items={imgs.map((f) => ({ url: ordersService.fileViewUrl(f.id), name: f.name, content_type: f.type }))}
          title={`Final copy — ${w.order_code} · ${w.customer}`}
          onClose={closeReview}
          footer={bar}
        />
      ) : (
        <div className="fixed inset-0 z-[100] flex flex-col justify-end bg-black/80" onClick={closeReview}>
          <div className="p-4" onClick={(e) => e.stopPropagation()}>
            <p className="mb-3 text-center text-sm text-white/80">This final copy has no picture (PDF/CDR) — <Link href={w.link} className="underline">open the order</Link> to see it.</p>
            {bar}
          </div>
        </div>
      ))}
    </>
  );
}
