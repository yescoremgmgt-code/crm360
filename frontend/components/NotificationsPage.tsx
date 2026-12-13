"use client";

import { PushCard } from "@/components/PushCard";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { NotificationItem } from "@/components/NotificationBell";
import { Alert, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useRealtime } from "@/lib/realtime";
import { notificationsService } from "@/services/notifications";
import type { AppNotification, NotificationPage } from "@/types";

const PAGE_SIZE = 25;

export function NotificationsPage() {
  const router = useRouter();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<NotificationPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    notificationsService
      .list({ unread_only: unreadOnly, page, page_size: PAGE_SIZE })
      .then(setData)
      .catch((e) => setError(errorMessage(e)));
  }, [unreadOnly, page]);

  useEffect(load, [load]);
  useEffect(() => setPage(1), [unreadOnly]);
  useRealtime((ev) => ev.type === "notification" && page === 1 && load(), [load, page]);

  async function open(n: AppNotification) {
    if (!n.is_read) await notificationsService.markRead(n.id).catch(() => undefined);
    if (n.link) router.push(n.link);
    else load();
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <>
      <PageHeader
        title="Notifications"
        subtitle={data ? `${data.unread} unread` : undefined}
        actions={
          data && data.unread > 0 ? (
            <Button
              variant="secondary"
              onClick={async () => {
                await notificationsService.markAllRead();
                load();
              }}
            >
              Mark all as read
            </Button>
          ) : undefined
        }
      />
      <div className="mb-4">
        <PushCard compact />
      </div>
      <div className="mb-4 inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
        {[
          { v: false, label: "All" },
          { v: true, label: "Unread" },
        ].map((o) => (
          <button key={o.label} onClick={() => setUnreadOnly(o.v)} className={cx("rounded-md px-3 py-1.5", unreadOnly === o.v ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>
            {o.label}
          </button>
        ))}
      </div>
      {error && <Alert>{error}</Alert>}
      <Card>
        {!data ? (
          <Spinner />
        ) : data.items.length === 0 ? (
          <p className="px-5 py-12 text-center text-sm text-slate-500">{unreadOnly ? "No unread notifications." : "No notifications yet."}</p>
        ) : (
          <div className="divide-y divide-slate-100">
            {data.items.map((n) => (
              <NotificationItem key={n.id} n={n} onOpen={(x) => void open(x)} />
            ))}
          </div>
        )}
        {data && data.total > PAGE_SIZE && (
          <div className="flex items-center justify-end gap-1 border-t border-slate-200 px-4 py-3 text-sm text-slate-600">
            <Button variant="ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} aria-label="Previous page">
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <span className="px-2">
              Page {page} of {pages}
            </span>
            <Button variant="ghost" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} aria-label="Next page">
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        )}
      </Card>
    </>
  );
}
