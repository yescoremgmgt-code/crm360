"use client";

import { Calculator, Clock, ShoppingBag } from "lucide-react";
import Link from "next/link";

import { ProgressBar } from "@/components/TaskBits";
import { Avatar, Badge, Card, cx } from "@/components/ui";
import { timeAgo } from "@/lib/format";
import type { SalespersonStats } from "@/services/boards";
import type { EmployeeStats } from "@/types";

function Stat({ label, value, danger }: { label: string; value: number; danger?: boolean }) {
  return (
    <div className="rounded-lg bg-slate-50 px-2 py-1.5 text-center">
      <div className={cx("text-base font-semibold tabular-nums", danger && value > 0 ? "text-red-600" : "text-slate-900")}>
        {value}
      </div>
      <div className="text-[11px] leading-tight text-slate-500">{label}</div>
    </div>
  );
}

/** Team member cards with live task statistics from the database. */
export function TeamGrid({ members, orders }: { members: EmployeeStats[]; orders?: Record<string, SalespersonStats> | null }) {
  if (members.length === 0) {
    return (
      <Card className="px-6 py-10 text-center text-sm text-slate-500">
        No employee accounts yet. Add them from{" "}
        <Link href="/admin/employees" className="font-medium text-navy-700 underline">
          Employee Management
        </Link>
        .
      </Card>
    );
  }
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {members.map(({ user, counts, completion_percent, last_activity_at, is_active }) => (
        <Link key={user.id} href={`/admin/team/${user.slug}`} className="group">
          <Card className="h-full p-5 transition-shadow group-hover:shadow-md">
            <div className="flex items-start gap-3">
              <Avatar name={user.full_name} color={user.avatar_color} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <h3 className="truncate font-semibold text-slate-900">{user.full_name}</h3>
                  {!is_active && <Badge tone="red">Inactive</Badge>}
                </div>
                <p className="truncate text-sm text-slate-500">{user.designation ?? "—"}</p>
              </div>
              <div className="text-right">
                <div className="text-lg font-semibold tabular-nums text-slate-900">{counts.total}</div>
                <div className="text-[11px] text-slate-500">assigned</div>
              </div>
            </div>
            <div className="mt-4 grid grid-cols-4 gap-2">
              <Stat label="Done" value={counts.completed} />
              <Stat label="Pending" value={counts.pending} />
              <Stat label="Active" value={counts.in_progress} />
              <Stat label="Overdue" value={counts.overdue} danger />
            </div>
            <div className="mt-4">
              <div className="mb-1 text-xs text-slate-500">Completion</div>
              <ProgressBar value={completion_percent} />
            </div>
            {orders?.[String(user.id)] && (
              <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-navy-50 px-2.5 py-1.5 text-xs text-navy-900">
                <ShoppingBag className="h-3.5 w-3.5" aria-hidden />
                <span><b>{orders[String(user.id)].total}</b> orders</span>
                <span><b>{orders[String(user.id)].open}</b> open</span>
                <span><b>{orders[String(user.id)].completed}</b> completed</span>
                {Number(orders[String(user.id)].value) > 0 && (
                  <span>₹{Number(orders[String(user.id)].value).toLocaleString("en-IN", { maximumFractionDigits: 0 })}</span>
                )}
              </div>
            )}
            {(orders?.[String(user.id)]?.estimates ?? 0) > 0 && (
              <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-amber-50 px-2.5 py-1.5 text-xs text-amber-900">
                <Calculator className="h-3.5 w-3.5" aria-hidden />
                <span><b>{orders![String(user.id)].estimates}</b> estimates</span>
                <span><b>{orders![String(user.id)].estimates_open ?? 0}</b> open</span>
                <span><b>{orders![String(user.id)].estimates_accepted ?? 0}</b> accepted</span>
                {(orders![String(user.id)].estimates_expired ?? 0) > 0 && (
                  <span><b>{orders![String(user.id)].estimates_expired}</b> expired</span>
                )}
              </div>
            )}
            <div className="mt-3 flex items-center gap-1.5 text-xs text-slate-500">
              <Clock className="h-3.5 w-3.5" aria-hidden />
              Last activity: {timeAgo(last_activity_at)}
            </div>
          </Card>
        </Link>
      ))}
    </div>
  );
}
