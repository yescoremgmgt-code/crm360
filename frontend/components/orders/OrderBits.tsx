"use client";

import { Check } from "lucide-react";

import { Badge, cx } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { ORDER_STEPS, statusTone, stepIndex, type OrderListItem } from "@/services/orders";

export function OrderStatusBadge({ order }: { order: Pick<OrderListItem, "stage" | "stage_status" | "status_label"> & { inactive_at?: string | null; order_type?: string } }) {
  const inactive = !!order.inactive_at && (order.stage === "design" || order.stage === "designing"); // v2.51
  return (
    <>
      {order.order_type === "digital" && <><Badge tone="blue">Digital Marketing</Badge> </>}
      <Badge tone={statusTone(order)}>{order.status_label}</Badge>
      {inactive && <> <Badge tone="slate">Inactive</Badge></>}
    </>
  );
}

export function PriorityTag({ priority }: { priority: string }) {
  if (priority === "normal") return null;
  return <Badge tone={priority === "urgent" ? "red" : "amber"}>{priority === "urgent" ? "Urgent" : "High"}</Badge>;
}

/** The 12 blueprint steps with the current one highlighted. */
export function StageTracker({ stage }: { stage: string }) {
  const current = stepIndex(stage);
  const cancelled = stage === "cancelled";
  return (
    <ol className="flex gap-1 overflow-x-auto pb-1" aria-label="Order progress">
      {ORDER_STEPS.map((s, i) => {
        const done = !cancelled && i < current;
        const now = !cancelled && i === current;
        return (
          <li key={s.key} className="flex min-w-[84px] flex-1 flex-col items-center gap-1 text-center">
            <span
              className={cx(
                "flex h-7 w-7 items-center justify-center rounded-full text-xs font-semibold ring-1",
                done && "bg-emerald-600 text-white ring-emerald-600",
                now && "bg-navy-900 text-white ring-navy-900",
                !done && !now && "bg-white text-slate-400 ring-slate-300",
              )}
              aria-current={now ? "step" : undefined}
            >
              {done ? <Check className="h-4 w-4" aria-hidden /> : i + 1}
            </span>
            <span className={cx("text-[11px] leading-tight", now ? "font-semibold text-slate-900" : "text-slate-500")}>
              {s.label}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export function formatQty(n: number, unit: string) {
  return `${n.toLocaleString("en-IN")} ${unit}`;
}

/** "Call by 14:35" / "Call overdue" while the designer still has to call the customer. */
export function CallFlag({ order }: { order: Pick<OrderListItem, "stage" | "first_call_at" | "call_due_at"> }) {
  if (order.stage !== "design" || order.first_call_at || !order.call_due_at) return null;
  const overdue = new Date(order.call_due_at).getTime() < Date.now();
  return (
    <div className={cx("mt-0.5 text-xs font-medium", overdue ? "text-red-700" : "text-amber-700")}>
      {overdue ? "Call overdue" : `Call by ${formatDateTime(order.call_due_at).split(", ").pop()}`}
    </div>
  );
}
