"use client";

import { ChevronLeft, ChevronRight, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert, Avatar, Button, Card, cx, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { actionLabel, formatDateTime } from "@/lib/format";
import { describeActivity } from "@/lib/taskMeta";
import { tasksService } from "@/services/tasks";
import { usersService } from "@/services/users";
import type { ActivityFeed, User } from "@/types";

const CATEGORIES = [
  { value: "", label: "All activity" },
  { value: "tasks", label: "Tasks" },
  { value: "milestones", label: "Milestones" },
  { value: "attachments", label: "Files" },
  { value: "messages", label: "Messages" },
  { value: "announcements", label: "Announcements" },
  { value: "logins", label: "Logins" },
  { value: "accounts", label: "Accounts" },
];

const selectCls = "rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-700";
const PAGE_SIZE = 50;

function sentence(action: string, details: Record<string, unknown>): string {
  const text = describeActivity(action, details);
  // describeActivity returns the raw action name for non-task events; use the short label then.
  return text === action ? actionLabel(action) : text;
}

export default function ActivityLogPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [actor, setActor] = useState("");
  const [category, setCategory] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<ActivityFeed | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    usersService.list().then(setUsers).catch(() => undefined);
  }, []);

  useEffect(() => setPage(1), [actor, category, from, to]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    tasksService
      .activityFeed({ actor_id: actor || undefined, category: category || undefined, date_from: from || undefined, date_to: to || undefined, page, page_size: PAGE_SIZE })
      .then((d) => active && setData(d))
      .catch((e) => active && setError(errorMessage(e)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [actor, category, from, to, page]);

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <>
      <PageHeader title="Activity Logs" subtitle="Permanent record of who did what, and when" />
      <div className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
        <ShieldCheck className="h-4 w-4 shrink-0" aria-hidden />
        These records cannot be edited or deleted by anyone — the database itself blocks changes.
      </div>
      {error && <Alert>{error}</Alert>}

      <Card>
        <div className="flex flex-wrap items-end gap-2 border-b border-slate-200 p-3">
          <select aria-label="Person" className={selectCls} value={actor} onChange={(e) => setActor(e.target.value)}>
            <option value="">Everyone</option>
            {users.map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name}
              </option>
            ))}
          </select>
          <select aria-label="Type" className={selectCls} value={category} onChange={(e) => setCategory(e.target.value)}>
            {CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
          <label className="text-xs text-slate-600">
            From
            <input type="date" className={cx(selectCls, "ml-1")} value={from} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label className="text-xs text-slate-600">
            To
            <input type="date" className={cx(selectCls, "ml-1")} value={to} onChange={(e) => setTo(e.target.value)} />
          </label>
          {(actor || category || from || to) && (
            <Button
              variant="ghost"
              onClick={() => {
                setActor("");
                setCategory("");
                setFrom("");
                setTo("");
              }}
            >
              Clear
            </Button>
          )}
        </div>

        {!data && loading ? (
          <Spinner />
        ) : data && data.items.length === 0 ? (
          <p className="px-5 py-10 text-center text-sm text-slate-500">No activity matches these filters.</p>
        ) : data ? (
          <ul className={cx("divide-y divide-slate-100", loading && "opacity-60")}>
            {data.items.map((a) => (
              <li key={a.id} className="flex items-start gap-3 px-5 py-3">
                {a.actor ? <Avatar name={a.actor.full_name} color={a.actor.avatar_color} size="sm" /> : <span className="h-8 w-8 shrink-0 rounded-full bg-slate-200" />}
                <div className="min-w-0 flex-1">
                  <p className="text-sm">
                    <span className="font-medium text-slate-900">{a.actor?.full_name ?? (a.action === "auth.login_failed" ? "Unknown user" : "System")}</span>{" "}
                    <span className="text-slate-600">{sentence(a.action, a.details).replace(/^./, (c) => c.toLowerCase())}</span>
                    {a.action === "auth.login_failed" && typeof a.details.username === "string" && (
                      <span className="text-slate-500"> (username “{a.details.username}”)</span>
                    )}
                  </p>
                  {a.task && (
                    <Link href={`/admin/tasks/${a.task.id}`} className="mt-0.5 block truncate text-xs text-navy-700 hover:underline">
                      {a.task.task_code} · {a.task.title}
                    </Link>
                  )}
                  {typeof a.details.note === "string" && a.details.note && (
                    <p className="mt-0.5 text-xs italic text-slate-500">“{a.details.note}”</p>
                  )}
                </div>
                <div className="shrink-0 text-right text-xs text-slate-400">
                  <div>{formatDateTime(a.created_at)}</div>
                  {a.ip_address && <div className="font-mono">{a.ip_address}</div>}
                </div>
              </li>
            ))}
          </ul>
        ) : null}

        {data && data.total > 0 && (
          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-sm text-slate-600">
            <span>{data.total} entries</span>
            <div className="flex items-center gap-1">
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
          </div>
        )}
      </Card>
    </>
  );
}
