import {
  AlarmClock,
  AlertTriangle,
  Bell,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  FileUp,
  Megaphone,
  MessageSquare,
  Pencil,
  Phone,
  ReceiptText,
  RotateCcw,
  TrendingUp,
  Truck,
  XCircle,
  type LucideIcon,
} from "lucide-react";

export function notificationIcon(type: string): { icon: LucideIcon; cls: string } {
  switch (type) {
    case "task.self_added":
      return { icon: ClipboardList, cls: "bg-sky-50 text-sky-600" };
    case "task.assigned":
      return { icon: ClipboardList, cls: "bg-navy-50 text-navy-600" };
    case "message.new":
      return { icon: MessageSquare, cls: "bg-sky-50 text-sky-600" };
    case "task.submitted":
      return { icon: ClipboardCheck, cls: "bg-amber-50 text-amber-600" };
    case "task.approved":
      return { icon: CheckCircle2, cls: "bg-emerald-50 text-emerald-600" };
    case "task.revision_requested":
      return { icon: RotateCcw, cls: "bg-amber-50 text-amber-600" };
    case "task.rejected":
      return { icon: XCircle, cls: "bg-red-50 text-red-600" };
    case "task.overdue":
      return { icon: AlertTriangle, cls: "bg-red-50 text-red-600" };
    case "task.due_soon":
      return { icon: AlarmClock, cls: "bg-amber-50 text-amber-600" };
    case "attachment.uploaded":
      return { icon: FileUp, cls: "bg-slate-100 text-slate-600" };
    case "announcement":
      return { icon: Megaphone, cls: "bg-navy-50 text-navy-600" };
    case "task.updated":
    case "task.status_changed":
    case "task.progress_updated":
    case "task.result_updated":
    case "milestone.updated":
      return { icon: Pencil, cls: "bg-slate-100 text-slate-600" };
    case "order.submitted":
      return { icon: ReceiptText, cls: "bg-amber-50 text-amber-600" };
    case "order.rejected":
    case "order.cancelled":
      return { icon: XCircle, cls: "bg-red-50 text-red-600" };
    case "order.approved":
      return { icon: CheckCircle2, cls: "bg-emerald-50 text-emerald-600" };
    case "order.modified":
      return { icon: Pencil, cls: "bg-amber-50 text-amber-600" };
    case "order.designer":
    case "order.call_reminder":
      return { icon: Phone, cls: "bg-sky-50 text-sky-600" };
    case "order.call_missed":
    case "order.stage_delayed":
    case "order.design_blocked":
      return { icon: AlertTriangle, cls: "bg-red-50 text-red-600" };
    case "order.version_sent":
      return { icon: FileUp, cls: "bg-sky-50 text-sky-600" };
    case "order.customer_approved":
    case "order.plate":
    case "order.production":
    case "order.packaging":
      return { icon: CheckCircle2, cls: "bg-emerald-50 text-emerald-600" };
    case "order.permission":
    case "order.dispatch_approval":
      return { icon: ClipboardCheck, cls: "bg-amber-50 text-amber-600" };
    case "order.dispatch_rejected":
      return { icon: XCircle, cls: "bg-red-50 text-red-600" };
    case "order.dispatch":
    case "order.dispatched":
      return { icon: Truck, cls: "bg-sky-50 text-sky-600" };
    case "lead_report.imported":
    case "lead_report.assigned":
    case "lead_report.submitted":
    case "lead_report.updated":
    case "lead_report.unlocked":
      return { icon: TrendingUp, cls: "bg-sky-50 text-sky-600" };
    case "lead_report.reminder":
    case "lead_report.missing":
      return { icon: AlertTriangle, cls: "bg-amber-50 text-amber-600" };
    case "order.delivered":
      return { icon: CheckCircle2, cls: "bg-emerald-50 text-emerald-600" };
    case "order.sales_returned":
      return { icon: RotateCcw, cls: "bg-amber-50 text-amber-600" };
    default:
      return { icon: Bell, cls: "bg-slate-100 text-slate-600" };
  }
}
