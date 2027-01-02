"use client";

import { MessageSquare } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { StatusBadge } from "@/components/TaskBits";
import { Alert, Avatar, Card, cx, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { useRealtime } from "@/lib/realtime";
import { conversationsService } from "@/services/conversations";
import type { ConversationSummary } from "@/types";
import { useVisibleInterval } from "@/lib/visible";

export function ConversationList({
  role,
  assigneeId,
  awaitingOnly = false,
}: {
  role: "admin" | "employee";
  assigneeId?: number;
  awaitingOnly?: boolean;
}) {
  const [items, setItems] = useState<ConversationSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const base = role === "admin" ? "/admin/tasks" : "/employee/tasks";

  const load = useCallback(() => {
    conversationsService
      .list({ assignee_id: assigneeId, awaiting: awaitingOnly })
      .then(setItems)
      .catch((e) => setError(errorMessage(e)));
  }, [assigneeId, awaitingOnly]);

  useEffect(load, [load]);
  useRealtime((ev) => {
    if (ev.type === "message.created" || ev.type === "message.updated") load();
  }, [load]);
  // Refresh now and then too, in case live updates are unavailable.
  useVisibleInterval(load, 30_000); // v2.119: paused while the app is in the background

  if (error) return <Alert>{error}</Alert>;
  if (!items) return <Spinner />;
  if (items.length === 0) {
    return (
      <Card className="flex flex-col items-center px-6 py-14 text-center">
        <MessageSquare className="h-10 w-10 text-navy-200" aria-hidden />
        <p className="mt-3 text-sm text-slate-500">
          {awaitingOnly ? "Nobody is waiting for a reply from you." : "No conversations yet. Open a task to start one."}
        </p>
      </Card>
    );
  }

  return (
    <Card>
      <ul className="divide-y divide-slate-100">
        {items.map((c) => (
          <li key={c.task_id}>
            <Link href={`${base}/${c.task_id}#conversation`} className="flex items-start gap-3 px-4 py-3 hover:bg-slate-50 sm:px-5">
              <Avatar name={c.last_author.full_name} color={c.last_author.avatar_color} size="sm" />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-[11px] text-slate-400">{c.task_code}</span>
                  <span className={cx("truncate text-sm", c.unread ? "font-semibold text-slate-900" : "font-medium text-slate-800")}>{c.title}</span>
                  <StatusBadge status={c.status} />
                  {role === "admin" && c.awaiting_admin_reply && c.status !== "completed" && c.status !== "cancelled" && (
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-800">Awaiting your reply</span>
                  )}
                </div>
                <p className={cx("mt-0.5 truncate text-sm", c.unread ? "text-slate-800" : "text-slate-500")}>
                  <span className="font-medium">{c.last_author.full_name}:</span> {c.last_snippet ?? "message deleted"}
                </p>
                {role === "admin" && <p className="truncate text-xs text-slate-400">{c.assignees.join(", ")}</p>}
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1">
                <span className="text-xs text-slate-400">{timeAgo(c.last_message_at)}</span>
                {c.unread > 0 && (
                  <span className="min-w-5 rounded-full bg-navy-700 px-1.5 py-0.5 text-center text-[11px] font-semibold text-white">{c.unread}</span>
                )}
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}
