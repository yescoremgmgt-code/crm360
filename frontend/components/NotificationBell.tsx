"use client";

import { Bell, CheckCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { cx } from "@/components/ui";
import { timeAgo } from "@/lib/format";
import { notificationIcon } from "@/lib/notificationMeta";
import { useRealtime } from "@/lib/realtime";
import { notificationsService } from "@/services/notifications";
import type { AppNotification } from "@/types";
import { refreshPulse, usePulse } from "@/lib/pulse";

export function NotificationItem({ n, onOpen }: { n: AppNotification; onOpen: (n: AppNotification) => void }) {
  const { icon: Icon, cls } = notificationIcon(n.type);
  return (
    <button
      onClick={() => onOpen(n)}
      className={cx("flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-slate-50", !n.is_read && "bg-navy-50/40")}
    >
      <span className={cx("mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full", cls)}>
        <Icon className="h-4 w-4" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className={cx("block text-sm", n.is_read ? "text-slate-700" : "font-medium text-slate-900")}>{n.title}</span>
        {n.body && <span className="mt-0.5 block truncate text-xs text-slate-500">{n.body}</span>}
        <span className="mt-0.5 block text-[11px] text-slate-400">{timeAgo(n.created_at)}</span>
      </span>
      {!n.is_read && <span className="mt-2 h-2 w-2 shrink-0 rounded-full bg-sky-500" aria-label="Unread" />}
    </button>
  );
}

export function NotificationBell({ allHref }: { allHref: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState<AppNotification[] | null>(null);
  const box = useRef<HTMLDivElement>(null);

  // v2.119: the count comes from the one combined background check (usePulse)
  const pulse = usePulse();
  useEffect(() => { if (pulse) setUnread(pulse.notifications); }, [pulse]);
  const refreshCount = useCallback(() => { refreshPulse(); }, []);
  const loadItems = useCallback(() => {
    notificationsService
      .list({ page_size: 10 })
      .then((p) => {
        setItems(p.items);
        setUnread(p.unread);
      })
      .catch(() => undefined);
  }, []);


  useRealtime((ev) => {
    if (ev.type === "notification") {
      refreshCount();
      if (open) loadItems();
    }
  }, [open, refreshCount, loadItems]);

  // Show the count in the browser tab, e.g. "(3) Yes Print CRM 360".
  useEffect(() => {
    const base = document.title.replace(/^\(\d+\+?\)\s*/, "");
    document.title = unread > 0 ? `(${unread > 99 ? "99+" : unread}) ${base}` : base;
  }, [unread]);

  useEffect(() => {
    if (!open) return;
    loadItems();
    const onClick = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, loadItems]);

  async function openItem(n: AppNotification) {
    if (!n.is_read) {
      setItems((all) => all?.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)) ?? null);
      setUnread((u) => Math.max(0, u - 1));
      await notificationsService.markRead(n.id).catch(() => undefined);
    }
    setOpen(false);
    if (n.link) router.push(n.link);
  }

  async function markAll() {
    await notificationsService.markAllRead().catch(() => undefined);
    setUnread(0);
    setItems((all) => all?.map((x) => ({ ...x, is_read: true })) ?? null);
  }

  return (
    <div ref={box} className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        className="relative rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-700"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        aria-expanded={open}
      >
        <Bell className="h-5 w-5" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-red-600 px-1 text-center text-[10px] font-semibold leading-4 text-white">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="fixed inset-x-2 top-14 z-50 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl sm:absolute sm:inset-x-auto sm:right-0 sm:top-10 sm:w-96">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
            <span className="text-sm font-semibold text-slate-900">Notifications</span>
            {unread > 0 && (
              <button onClick={() => void markAll()} className="inline-flex items-center gap-1 text-xs font-medium text-navy-700 hover:underline">
                <CheckCheck className="h-3.5 w-3.5" aria-hidden /> Mark all read
              </button>
            )}
          </div>
          <div className="max-h-[60vh] divide-y divide-slate-100 overflow-y-auto">
            {items === null ? (
              <p className="px-4 py-6 text-center text-sm text-slate-400">Loading…</p>
            ) : items.length === 0 ? (
              <p className="px-4 py-8 text-center text-sm text-slate-500">You’re all caught up.</p>
            ) : (
              items.map((n) => <NotificationItem key={n.id} n={n} onOpen={(x) => void openItem(x)} />)
            )}
          </div>
          <Link href={allHref} onClick={() => setOpen(false)} className="block border-t border-slate-100 px-4 py-2.5 text-center text-sm font-medium text-navy-700 hover:bg-slate-50">
            View all notifications
          </Link>
        </div>
      )}
    </div>
  );
}
