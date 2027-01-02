"use client";

/* v2.62: floating group-chat bubble on every page.
   - Drag it anywhere; the place is remembered on this device.
   - Red badge = unread group messages. Tap: list of your groups; tap a group to open its chat.
   - New message while the CRM is open: short sound + small pop-up (sound can be switched off). */

import { MessagesSquare, Volume2, VolumeX, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

import { useAuth } from "@/components/AuthProvider";
import { useRealtime } from "@/lib/realtime";
import { groupsService, type GroupSummary } from "@/services/groups";
import { useVisibleInterval } from "@/lib/visible";

const SIZE = 56;
const POS_KEY = "ct360-bubble-pos";
const SOUND_KEY = "ct360-chat-sound";

type Pos = { x: number; y: number };
type Toast = { id: number; groupId: number; title: string; text: string };

function load<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}
function save(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* private mode */
  }
}
function clamp(p: Pos): Pos {
  const w = window.innerWidth, h = window.innerHeight;
  return { x: Math.min(Math.max(8, p.x), w - SIZE - 8), y: Math.min(Math.max(8, p.y), h - SIZE - 8) };
}
function defaultPos(): Pos {
  return { x: window.innerWidth - SIZE - 20, y: window.innerHeight - SIZE - 24 };
}

let audioCtx: AudioContext | null = null;
/** A short two-note "ding" made in the browser - no sound file needed. */
function ding(urgent: boolean) {
  try {
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    audioCtx = audioCtx ?? new Ctx();
    const ctx = audioCtx;
    if (ctx.state === "suspended") void ctx.resume();
    const notes = urgent ? [880, 1175, 880, 1175] : [880, 1175];
    notes.forEach((freq, i) => {
      const t = ctx.currentTime + i * 0.16;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(0.25, t + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.15);
      osc.connect(gain).connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.16);
    });
  } catch {
    /* sound is a nice-to-have */
  }
}

export function ChatBubble() {
  const { user } = useAuth();
  const router = useRouter();
  const pathname = usePathname() ?? "";
  const [groups, setGroups] = useState<GroupSummary[] | null>(null);
  const [pos, setPos] = useState<Pos | null>(null);
  const [open, setOpen] = useState(false);
  const [sound, setSound] = useState(true);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const drag = useRef<{ dx: number; dy: number; sx: number; sy: number; moved: boolean } | null>(null);
  const refetchTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const groupsRef = useRef<GroupSummary[] | null>(null);
  groupsRef.current = groups;

  const base = user?.role === "admin" ? "/admin/groups" : "/employee/groups";
  const onGroupPage = pathname.startsWith("/admin/groups") || pathname.startsWith("/employee/groups");
  const viewingId = (() => {
    const m = pathname.match(/\/groups\/(\d+)/);
    return m ? Number(m[1]) : null;
  })();

  const refresh = useCallback(() => {
    groupsService.list().then(setGroups).catch(() => undefined);
  }, []);
  const refreshSoon = useCallback(() => {
    if (refetchTimer.current) clearTimeout(refetchTimer.current);
    refetchTimer.current = setTimeout(refresh, 700);
  }, [refresh]);

  useEffect(() => {
    setPos(clamp(load<Pos | null>(POS_KEY, null) ?? defaultPos()));
    setSound(load<boolean>(SOUND_KEY, true));
    const onResize = () => setPos((p) => (p ? clamp(p) : p));
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  useEffect(() => {
    if (user) refresh();
  }, [user, refresh]);
  useVisibleInterval(() => { if (user) refresh(); }, 120_000); // safety net if the live connection drops (paused in background)

  useRealtime(
    (ev) => {
      if (ev.type === "group.read" || ev.type === "group.changed") {
        refreshSoon();
        return;
      }
      if (ev.type !== "group.message") return;
      refreshSoon();
      const msg = ev.message;
      if (!user || !msg || msg.system || msg.author?.id === user.id) return;
      if (ev.group_id === viewingId && document.visibilityState === "visible") return; // already reading it
      const g = groupsRef.current?.find((x) => x.id === ev.group_id);
      const first = (user.full_name || "").split(" ")[0].toLowerCase();
      const mentioned = !!first && msg.body.toLowerCase().includes(`@${first}`);
      const level = g?.priority ?? "normal";
      if ((level === "low" || level === "muted") && !mentioned) return; // these groups stay quiet
      if (load<boolean>(SOUND_KEY, true)) ding(level === "high" || mentioned);
      const text = g?.confidential ? "New message" : `${msg.author?.full_name.split(" ")[0] ?? ""}: ${msg.body || "📎 File"}`;
      const toast: Toast = { id: msg.id, groupId: ev.group_id, title: g?.name ?? "Group message", text: text.slice(0, 120) };
      setToasts((t) => [...t.filter((x) => x.groupId !== toast.groupId), toast].slice(-3));
      setTimeout(() => setToasts((t) => t.filter((x) => x.id !== toast.id)), 6000);
    },
    [user?.id, viewingId, refreshSoon],
  );

  if (!user || !pos || groups === null || groups.length === 0 || onGroupPage) return null;

  const unread = groups.filter((g) => g.member && !g.closed).reduce((n, g) => n + g.unread, 0);
  const urgentUnread = groups.some((g) => g.priority === "high" && g.unread > 0);
  const list = groups.filter((g) => !g.closed || g.unread > 0);

  const onPointerDown = (e: ReactPointerEvent) => {
    (e.target as Element).setPointerCapture?.(e.pointerId);
    drag.current = { dx: e.clientX - pos.x, dy: e.clientY - pos.y, sx: e.clientX, sy: e.clientY, moved: false };
  };
  const onPointerMove = (e: ReactPointerEvent) => {
    const d = drag.current;
    if (!d) return;
    if (!d.moved && Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < 6) return;
    d.moved = true;
    setPos(clamp({ x: e.clientX - d.dx, y: e.clientY - d.dy }));
  };
  const onPointerUp = () => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (d.moved) save(POS_KEY, pos);
    else setOpen((o) => !o);
  };
  const go = (id: number) => {
    setOpen(false);
    setToasts([]);
    router.push(`${base}/${id}`);
  };
  const toggleSound = () => {
    const next = !sound;
    setSound(next);
    save(SOUND_KEY, next);
    if (next) ding(false);
  };

  // place the panel and pop-ups next to the bubble, on the side with more room
  const vw = typeof window !== "undefined" ? window.innerWidth : 1200;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const panelW = Math.min(340, vw - 16);
  const left = Math.min(Math.max(8, pos.x + SIZE - panelW), vw - panelW - 8);
  const below = pos.y < vh / 2;
  const vertical = below ? { top: pos.y + SIZE + 8 } : { bottom: vh - pos.y + 8 };

  return (
    <div className="print:hidden">
      {!open && toasts.length > 0 && (
        <div className="fixed z-[35] flex flex-col gap-2" style={{ left, width: panelW, ...vertical }}>
          {toasts.map((t) => (
            <button
              key={t.id}
              onClick={() => go(t.groupId)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-left shadow-lg dark:border-slate-700 dark:bg-slate-800"
            >
              <div className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100">{t.title}</div>
              <div className="truncate text-xs text-slate-600 dark:text-slate-300">{t.text}</div>
            </button>
          ))}
        </div>
      )}

      {open && (
        <div
          className="fixed z-[35] flex max-h-[60vh] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl dark:border-slate-700 dark:bg-slate-900"
          style={{ left, width: panelW, ...vertical }}
        >
          <div className="flex items-center gap-2 border-b border-slate-200 px-3 py-2 dark:border-slate-700">
            <MessagesSquare className="h-4 w-4 text-navy-700 dark:text-navy-200" aria-hidden />
            <span className="flex-1 text-sm font-semibold text-slate-900 dark:text-slate-100">Groups</span>
            <button
              onClick={toggleSound}
              title={sound ? "Sound on - tap to turn off" : "Sound off - tap to turn on"}
              className="rounded p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              {sound ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
            </button>
            <button onClick={() => setOpen(false)} className="rounded p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800" title="Close">
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="overflow-y-auto">
            {list.map((g) => (
              <button
                key={g.id}
                onClick={() => go(g.id)}
                className="flex w-full items-center gap-3 border-b border-slate-100 px-3 py-2.5 text-left last:border-0 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800"
              >
                <span className="h-8 w-8 shrink-0 rounded-full" style={{ background: g.color || "#334155" }} aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5">
                    <span className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">{g.name}</span>
                    {g.priority === "high" && <span className="rounded bg-red-100 px-1 text-[10px] font-semibold text-red-700">HIGH</span>}
                    {g.closed && <span className="rounded bg-slate-100 px-1 text-[10px] text-slate-600">Closed</span>}
                  </span>
                  <span className="block truncate text-xs text-slate-500 dark:text-slate-400">
                    {g.confidential ? "Confidential group" : g.last_message ?? "No messages yet"}
                  </span>
                </span>
                {g.unread > 0 && (
                  <span className={`rounded-full px-2 py-0.5 text-xs font-semibold text-white ${g.priority === "high" ? "bg-red-600" : "bg-navy-700"}`}>
                    {g.unread > 99 ? "99+" : g.unread}
                  </span>
                )}
              </button>
            ))}
          </div>
        </div>
      )}

      <button
        type="button"
        aria-label={`Group chats${unread ? `, ${unread} unread` : ""}`}
        title="Group chats - drag to move"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        className="fixed z-[35] flex touch-none select-none items-center justify-center rounded-full bg-navy-800 text-white shadow-xl ring-4 ring-white/70 hover:bg-navy-700 dark:ring-slate-900/70"
        style={{ left: pos.x, top: pos.y, width: SIZE, height: SIZE }}
      >
        <MessagesSquare className="h-6 w-6" aria-hidden />
        {unread > 0 && (
          <span
            className={`absolute -right-1 -top-1 min-w-[22px] rounded-full px-1.5 py-0.5 text-center text-xs font-bold text-white ${
              urgentUnread ? "animate-pulse bg-red-600" : "bg-red-500"
            }`}
          >
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
    </div>
  );
}
