"use client";

import { ArrowLeft, Building2, Calculator, Mail, Phone, Plus, ShoppingBag, UserCog } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { ProgressBar } from "@/components/TaskBits";
import { ConversationList } from "@/components/ConversationList";
import { TaskFormModal } from "@/components/TaskFormModal";
import { TaskList } from "@/components/TaskList";
import { Alert, Avatar, Badge, Button, Card, cx, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { actionLabel, formatDateTime, timeAgo } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import type { TaskQuery } from "@/services/tasks";
import { tasksService } from "@/services/tasks";
import { boardsService, type SalespersonStats } from "@/services/boards";
import { ordersService } from "@/services/orders";
import { usersService } from "@/services/users";

const TABS: { key: string; label: string; preset?: TaskQuery; phase?: number }[] = [
  { key: "overview", label: "Overview" },
  { key: "all", label: "All Tasks", preset: { sort: "due_date", order: "asc" } },
  { key: "in_progress", label: "In Progress", preset: { status: ["in_progress"], sort: "due_date", order: "asc" } },
  { key: "completed", label: "Completed", preset: { status: ["completed"], sort: "updated_at", order: "desc" } },
  { key: "overdue", label: "Overdue", preset: { overdue: true, sort: "due_date", order: "asc" } },
  { key: "orders", label: "Sales Orders" },
  { key: "conversations", label: "Conversations" },
  { key: "activity", label: "Activity History" },
];

export default function EmployeeManagementPage() {
  const { slug } = useParams<{ slug: string }>();
  const [tab, setTab] = useState("overview");
  const [creating, setCreating] = useState(false);
  const [listKey, setListKey] = useState(0);

  const member = useAsync(() => usersService.bySlug(slug), [slug]);
  const dashboard = useAsync(() => tasksService.adminDashboard(), [listKey]);
  const orderStats = useAsync(() => boardsService.salespersonStats().catch(() => ({} as Record<string, never>)), []);
  const activity = useAsync(
    async () => (member.data ? usersService.activity(member.data.id, 100) : []),
    [member.data?.id],
  );

  if (member.loading) return <Spinner />;
  if (member.error || !member.data) {
    return (
      <>
        <Alert>{member.error ?? "Employee not found."}</Alert>
        <Link href="/admin/team" className="mt-4 inline-block text-sm text-navy-700 underline">
          Back to team
        </Link>
      </>
    );
  }
  const m = member.data;
  const stats = dashboard.data?.team.find((t) => t.user.id === m.id);
  const os = (orderStats.data as Record<string, SalespersonStats> | null)?.[String(m.id)];
  const isSales = (m.work_roles ?? []).includes("salesperson") || !!os;
  const tabs = TABS.filter((t) => t.key !== "orders" || isSales);
  const current = tabs.find((t) => t.key === tab) ?? tabs[0];
  const workload = stats ? stats.counts.in_progress + stats.counts.pending + stats.counts.under_review : 0;

  return (
    <>
      <Link href="/admin/team" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-700">
        <ArrowLeft className="h-4 w-4" aria-hidden /> Team Members
      </Link>

      <Card className="p-5 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-4">
            <Avatar name={m.full_name} color={m.avatar_color} size="lg" />
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-semibold text-slate-900">{m.full_name}</h1>
                {m.is_active ? <Badge tone="green">Active</Badge> : <Badge tone="red">Inactive</Badge>}
              </div>
              <p className="text-sm text-slate-600">{m.designation ?? "No designation"}</p>
              <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-500">
                <Building2 className="h-3.5 w-3.5" aria-hidden /> {m.department?.name ?? "No department"}
              </p>
            </div>
          </div>
          <div className="flex gap-2">
            <Button onClick={() => setCreating(true)} disabled={!m.is_active} title={m.is_active ? undefined : "Account is deactivated"}>
              <Plus className="h-4 w-4" aria-hidden /> New task
            </Button>
            <Link
              href="/admin/employees"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <UserCog className="h-4 w-4" aria-hidden /> Manage account
            </Link>
          </div>
        </div>

        {stats && (
          <div className="mt-5 grid grid-cols-3 gap-3 border-t border-slate-100 pt-5 sm:grid-cols-6">
            {[
              ["Assigned", stats.counts.total],
              ["Completed", stats.counts.completed],
              ["Pending", stats.counts.pending],
              ["In progress", stats.counts.in_progress],
              ["Under review", stats.counts.under_review],
              ["Overdue", stats.counts.overdue],
            ].map(([label, value]) => (
              <div key={label as string}>
                <div className={cx("text-xl font-semibold tabular-nums", label === "Overdue" && (value as number) > 0 ? "text-red-600" : "text-slate-900")}>
                  {value}
                </div>
                <div className="text-xs text-slate-500">{label}</div>
              </div>
            ))}
          </div>
        )}
        {isSales && (
          <div className="mt-5 border-t border-slate-100 pt-5">
            <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <ShoppingBag className="h-3.5 w-3.5" aria-hidden /> Sales orders
            </div>
            <div className="grid grid-cols-3 gap-3 sm:grid-cols-7">
              {[
                ["Total", os?.total ?? 0],
                ["Waiting approval", os?.review ?? 0],
                ["In design", os?.design ?? 0],
                ["In production", os?.production ?? 0],
                ["Dispatch", os?.dispatch ?? 0],
                ["Completed", os?.completed ?? 0],
                ["Returned", os?.returned ?? 0],
              ].map(([label, value]) => (
                <button key={label as string} type="button" onClick={() => setTab("orders")} className="text-left">
                  <div className={cx("text-xl font-semibold tabular-nums", label === "Returned" && (value as number) > 0 ? "text-amber-600" : "text-slate-900")}>
                    {value}
                  </div>
                  <div className="text-xs text-slate-500">{label}</div>
                </button>
              ))}
            </div>
            {os && Number(os.value) > 0 && (
              <p className="mt-3 text-sm text-slate-600">
                Order value <b>₹{Number(os.value).toLocaleString("en-IN", { maximumFractionDigits: 0 })}</b>
                {" · "}advance ₹{Number(os.advance).toLocaleString("en-IN", { maximumFractionDigits: 0 })}
                {" · "}balance <b>₹{Number(os.balance).toLocaleString("en-IN", { maximumFractionDigits: 0 })}</b>
                {os.old > 0 && <span className="text-slate-400"> · includes {os.old} old</span>}
                {os.cancelled > 0 && <span className="text-slate-400"> · {os.cancelled} cancelled not counted</span>}
              </p>
            )}
            <div className="mb-2 mt-5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <Calculator className="h-3.5 w-3.5" aria-hidden /> Estimates
            </div>
            <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
              {[
                ["Total", os?.estimates ?? 0],
                ["Open", os?.estimates_open ?? 0],
                ["Accepted", os?.estimates_accepted ?? 0],
                ["Rejected", os?.estimates_rejected ?? 0],
                ["Expired", os?.estimates_expired ?? 0],
                ["Made into orders", os?.estimates_converted ?? 0],
              ].map(([label, value]) => (
                <div key={label as string}>
                  <div className={cx("text-xl font-semibold tabular-nums", label === "Expired" && (value as number) > 0 ? "text-amber-600" : "text-slate-900")}>
                    {value}
                  </div>
                  <div className="text-xs text-slate-500">{label}</div>
                </div>
              ))}
            </div>
            {Number(os?.estimates_value ?? 0) > 0 && (
              <p className="mt-3 text-sm text-slate-600">
                Estimate value <b>₹{Number(os!.estimates_value).toLocaleString("en-IN", { maximumFractionDigits: 0 })}</b>
              </p>
            )}
          </div>
        )}
      </Card>

      <div className="mt-6 flex gap-1 overflow-x-auto border-b border-slate-200">
        {tabs.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={cx(
              "whitespace-nowrap border-b-2 px-3 py-2 text-sm",
              tab === t.key ? "border-navy-800 font-medium text-navy-900" : "border-transparent text-slate-500 hover:text-slate-700",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="mt-5">
        {current.key === "orders" ? (
          <SalespersonOrders salespersonId={m.id} />
        ) : current.key === "conversations" ? (
          <ConversationList role="admin" assigneeId={m.id} />
        ) : current.preset ? (
          <TaskList key={`${tab}-${listKey}`} role="admin" fixedAssigneeId={m.id} preset={current.preset} compact />
        ) : current.key === "overview" ? (
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-5">
              <h2 className="text-sm font-semibold text-slate-900">Profile</h2>
              <dl className="mt-3 space-y-3 text-sm">
                <div>
                  <dt className="text-slate-500">Username</dt>
                  <dd className="font-medium text-slate-900">{m.username}</dd>
                </div>
                <div className="flex items-center gap-2">
                  <Mail className="h-4 w-4 text-slate-400" aria-hidden />
                  <dd className="text-slate-700">{m.email ?? "—"}</dd>
                </div>
                <div className="flex items-center gap-2">
                  <Phone className="h-4 w-4 text-slate-400" aria-hidden />
                  <dd className="text-slate-700">{m.phone ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Last login</dt>
                  <dd className="text-slate-900">{formatDateTime(m.last_login_at)}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Last activity</dt>
                  <dd className="text-slate-900">{timeAgo(m.last_activity_at)}</dd>
                </div>
              </dl>
            </Card>
            <Card className="p-5 lg:col-span-2">
              <h2 className="text-sm font-semibold text-slate-900">Workload &amp; performance</h2>
              {stats ? (
                <div className="mt-3 space-y-4">
                  <div>
                    <div className="mb-1 flex justify-between text-xs text-slate-500">
                      <span>Completion rate (completed ÷ assigned, excluding cancelled)</span>
                    </div>
                    <ProgressBar value={stats.completion_percent} />
                  </div>
                  <p className="text-sm text-slate-600">
                    Current open workload: <strong>{workload}</strong> task{workload === 1 ? "" : "s"}
                    {stats.counts.overdue > 0 && (
                      <>
                        , of which <strong className="text-red-600">{stats.counts.overdue} overdue</strong>
                      </>
                    )}
                    .
                  </p>
                </div>
              ) : (
                <Spinner />
              )}
              <h2 className="mt-6 text-sm font-semibold text-slate-900">Recent activity</h2>
              <ActivityList entries={(activity.data ?? []).slice(0, 5)} loading={activity.loading} />
            </Card>
          </div>
        ) : (
          <Card className="p-5">
            <ActivityList entries={activity.data ?? []} loading={activity.loading} />
          </Card>
        )}
      </div>

      {creating && (
        <TaskFormModal
          defaultAssigneeIds={[m.id]}
          onClose={() => setCreating(false)}
          onSaved={() => {
            setCreating(false);
            setListKey((k) => k + 1);
          }}
        />
      )}
    </>
  );
}

function ActivityList({ entries, loading }: { entries: { id: number; action: string; created_at: string }[]; loading: boolean }) {
  if (loading) return <Spinner />;
  if (entries.length === 0) return <p className="mt-2 text-sm text-slate-500">No activity recorded yet.</p>;
  return (
    <ol className="mt-3 space-y-3">
      {entries.map((e) => (
        <li key={e.id} className="flex items-start justify-between gap-4 text-sm">
          <span className="text-slate-700">{actionLabel(e.action)}</span>
          <time className="shrink-0 text-xs text-slate-400" dateTime={e.created_at}>
            {formatDateTime(e.created_at)}
          </time>
        </li>
      ))}
    </ol>
  );
}

function SalespersonOrders({ salespersonId }: { salespersonId: number }) {
  const [open, setOpen] = useState(true);
  const [page, setPage] = useState(1);
  const list = useAsync(
    () => ordersService.list({ salesperson_id: salespersonId, include_closed: !open, page, page_size: 25 }),
    [salespersonId, open, page],
  );
  const d = list.data;
  return (
    <Card className="p-4">
      <div className="mb-3 flex items-center gap-2">
        <button onClick={() => { setOpen(true); setPage(1); }} className={cx("rounded-full px-3 py-1 text-sm", open ? "bg-navy-900 text-white" : "bg-white ring-1 ring-slate-200")}>Open</button>
        <button onClick={() => { setOpen(false); setPage(1); }} className={cx("rounded-full px-3 py-1 text-sm", !open ? "bg-navy-900 text-white" : "bg-white ring-1 ring-slate-200")}>All</button>
        {d && <span className="ml-auto text-xs text-slate-500">{d.total} orders</span>}
      </div>
      {list.error && <Alert>{list.error}</Alert>}
      {!d ? (
        <Spinner />
      ) : d.items.length === 0 ? (
        <p className="py-6 text-center text-sm text-slate-500">No orders.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {d.items.map((o) => (
            <li key={o.id}>
              <Link href={`/admin/orders/${o.id}`} className="flex flex-wrap items-center gap-3 px-1 py-2.5 hover:bg-slate-50">
                <span className="w-20 font-mono text-sm font-semibold text-navy-800">{o.order_code}</span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm text-slate-900">{o.customer_name} · {o.product}</div>
                  <div className="text-xs text-slate-500">{o.quantity.toLocaleString("en-IN")} {o.unit}</div>
                </div>
                {o.is_old && <Badge tone="slate">Old</Badge>}
                <Badge tone={o.stage === "completed" ? "green" : o.stage === "cancelled" ? "red" : "navy"}>{o.status_label}</Badge>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {d && d.total > 25 && (
        <div className="mt-3 flex justify-end gap-2">
          <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <Button variant="secondary" disabled={page * 25 >= d.total} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </Card>
  );
}
