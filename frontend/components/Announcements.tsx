"use client";

import { Megaphone, Pin } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Card } from "@/components/ui";
import { timeAgo } from "@/lib/format";
import { useRealtime } from "@/lib/realtime";
import { notificationsService } from "@/services/notifications";
import type { Announcement } from "@/types";

/** Current announcements, shown on dashboards. Renders nothing when there are none. */
export function AnnouncementsCard() {
  const [items, setItems] = useState<Announcement[]>([]);
  const [expanded, setExpanded] = useState<number | null>(null);
  const load = useCallback(() => {
    notificationsService.announcements().then(setItems).catch(() => undefined);
  }, []);
  useEffect(load, [load]);
  useRealtime((ev) => ev.type === "notification" && load(), [load]);

  if (items.length === 0) return null;
  return (
    <Card className="mb-6 border-navy-200">
      <h2 className="flex items-center gap-2 border-b border-slate-100 px-5 py-3 text-sm font-semibold text-slate-900">
        <Megaphone className="h-4 w-4 text-navy-500" aria-hidden /> Announcements
      </h2>
      <ul className="divide-y divide-slate-100">
        {items.slice(0, 5).map((a) => {
          const long = a.body.length > 220;
          const show = expanded === a.id || !long;
          return (
            <li key={a.id} className="px-5 py-3">
              <div className="flex items-start justify-between gap-3">
                <p className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                  {a.is_pinned && <Pin className="h-3.5 w-3.5 text-amber-500" aria-label="Pinned" />}
                  {a.title}
                </p>
                <span className="shrink-0 text-xs text-slate-400">{timeAgo(a.published_at)}</span>
              </div>
              <p className="mt-1 whitespace-pre-wrap text-sm text-slate-700">{show ? a.body : `${a.body.slice(0, 220)}…`}</p>
              {long && (
                <button onClick={() => setExpanded(show ? null : a.id)} className="mt-1 text-xs font-medium text-navy-700 hover:underline">
                  {show ? "Show less" : "Read more"}
                </button>
              )}
              <p className="mt-1 text-xs text-slate-400">— {a.created_by.full_name}</p>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
