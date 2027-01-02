import {
  MessageCircle,
  Send,
  Layers,
  ScrollText,
  FileText,
  HardDrive,
  IndianRupee,
  KeyRound,
  ShieldCheck,
  Calculator,
  Landmark,
  Palette,
  Truck,
  BarChart3,
  Bell,
  CalendarDays,
  CheckCircle2,
  CircleDashed,
  ClipboardCheck,
  ClipboardList,
  Factory,
  LayoutGrid,
  ReceiptText,
  BookOpen,
  FileSpreadsheet,
  Gauge,
  History,
  BadgeCheck,
  LayoutDashboard,
  PieChart,
  ListChecks,
  Loader,
  Megaphone,
  MessageSquare,
  MessagesSquare,
  CalendarCheck,
  Clapperboard,
  ImageIcon,
  Boxes,
  Package,
  PauseCircle,
  Settings,
  UserCircle,
  TrendingUp,
  UserCheck,
  UserCog,
  UserPlus,
  Users,
  Wallet,
  type LucideIcon,
  Star,
  Target,
} from "lucide-react";

export interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
  /** The build phase that delivers this page. Undefined = available now. */
  phase?: number;
  /** Show a live counter next to the item. */
  badge?: "unread" | "groups";
  /** Employees only see this if they have one of these work roles. */
  roles?: string[];
  /** Employees only see this if the Boss allowed them to assign tasks to others. */
  assigners?: boolean;
  /** v2.17: employees only see this if the Boss switched the feature on for them. */
  feature?: "drive" | "vault" | "ads" | "marketing";
  /** v2.31: video editors, plus anyone allowed to give jobs (assign tasks). */
  video?: boolean;
  /** v2.46: graphic designers, plus anyone allowed to give jobs */
  graphic?: boolean;
  /** v2.46: Design Analytics — designers, video editors and job givers */
  creative?: boolean;
}

/** Work roles that can see the Sales Orders section (sales, management, design, production). */
export const ORDER_ROLES = [
  "salesperson", "management", "designer", "designer_incharge", "design_escalation", "plate_designer",
  "plate", "printing", "paper", "lamination", "creasing_diecut", "pocklet_clipping",
  "packaging_incharge", "dispatch", "accounts",
];

/** Filter an employee menu by the person's work roles. */
export function navForUser(items: NavItem[], workRoles: string[] | undefined, canAssign = false,
  features: { drive?: boolean; vault?: boolean; ads?: boolean; marketing?: boolean } = {}): NavItem[] {
  const mine = new Set(workRoles ?? []);
  return items.filter((i) => (!i.roles || i.roles.some((r) => mine.has(r))) && (!i.assigners || canAssign)
    && (!i.feature || !!features[i.feature]) && (!i.video || mine.has("video_editor") || canAssign)
    && (!i.graphic || mine.has("graphic_designer") || canAssign)
    && (!i.creative || mine.has("graphic_designer") || mine.has("video_editor") || canAssign));
}

export const ADMIN_NAV: NavItem[] = [
  { label: "Dashboard", href: "/admin/dashboard", icon: LayoutDashboard },
  { label: "Analytics", href: "/admin/analytics", icon: PieChart }, // v2.25
  { label: "Command Center", href: "/admin/command-center", icon: Gauge },
  { label: "Team Members", href: "/admin/team", icon: Users },
  { label: "All Tasks", href: "/admin/tasks", icon: ListChecks },
  { label: "Team today", href: "/admin/team-today", icon: CalendarCheck }, // v2.75
  { label: "Ready to send plate", href: "/admin/plate-ready", icon: Send }, // v2.76
  { label: "Plates report", href: "/admin/plate-report", icon: Layers }, // v2.112
  { label: "Transport charges", href: "/admin/freight", icon: Truck }, // v2.96
  { label: "My Tasks", href: "/admin/my-tasks", icon: ClipboardList },
  { label: "Lead Reports", href: "/admin/lead-reports", icon: TrendingUp },
  { label: "WhatsApp Leads", href: "/admin/whatsapp-leads", icon: MessageCircle }, // v2.117
  { label: "Lead quality", href: "/admin/lead-quality", icon: Star }, // v2.106
  { label: "Sales Orders", href: "/admin/orders", icon: ReceiptText },
  { label: "Estimates", href: "/admin/estimates", icon: Calculator },
  { label: "Rate Calculator", href: "/admin/rates", icon: IndianRupee },
  { label: "Products", href: "/admin/products", icon: Package }, // v2.42
  { label: "My Drive", href: "/admin/drive", icon: HardDrive },
  { label: "Password Vault", href: "/admin/vault", icon: KeyRound },
  { label: "Marketing", href: "/admin/marketing", icon: Megaphone }, // v2.39
  { label: "Feature access", href: "/admin/drive-vault", icon: ShieldCheck },
  { label: "Order Pipeline", href: "/admin/orders/pipeline", icon: LayoutGrid },
  { label: "Vendors", href: "/admin/vendors", icon: Factory },
  { label: "Vendors Board", href: "/admin/boards/vendors", icon: Truck },
  // v2.80: Paper Stock hidden for now (page and logic kept): { label: "Paper Stock", href: "/admin/paper-stock", icon: Boxes },
  { label: "Expenses", href: "/admin/expenses", icon: Wallet }, // v2.38: Boss only
  { label: "Designers Board", href: "/admin/boards/designers", icon: Palette },
  { label: "Plates Board", href: "/admin/boards/plates", icon: Layers }, // v2.90
  { label: "Attendance record", href: "/admin/attendance", icon: CalendarCheck }, // v2.50
  { label: "Bills", href: "/admin/bills", icon: FileText },
  { label: "Client ledger", href: "/admin/ledger", icon: BookOpen }, // v2.54
  { label: "GST reports", href: "/admin/gst-reports", icon: FileSpreadsheet }, // v2.54
  { label: "Payments to verify", href: "/admin/payments-to-verify", icon: BadgeCheck }, // v2.26
  { label: "Bank Reconciliation", href: "/admin/reconcile", icon: Landmark },
  { label: "Task Calendar", href: "/admin/calendar", icon: CalendarDays },
  { label: "Pending Approvals", href: "/admin/approvals", icon: ClipboardCheck },
  { label: "Conversations", href: "/admin/conversations", icon: MessageSquare, badge: "unread" },
  { label: "Groups", href: "/admin/groups", icon: MessagesSquare, badge: "groups" }, // v2.30
  { label: "Video Jobs", href: "/admin/video-jobs", icon: Clapperboard }, // v2.31
  { label: "Graphic Jobs", href: "/admin/graphic-jobs", icon: ImageIcon }, // v2.46
  { label: "Design Analytics", href: "/admin/design-analytics", icon: PieChart }, // v2.46
  { label: "Notifications", href: "/admin/notifications", icon: Bell },
  { label: "Reports", href: "/admin/reports", icon: BarChart3 },
  { label: "Announcements", href: "/admin/announcements", icon: Megaphone },
  { label: "Activity Logs", href: "/admin/activity", icon: History },
  { label: "Speed report", href: "/admin/speed-report", icon: Gauge }, // v2.119
  { label: "Employee Management", href: "/admin/employees", icon: UserCog },
  { label: "Roles & responsibilities", href: "/admin/responsibilities", icon: ScrollText }, // v2.68
  { label: "Settings", href: "/admin/settings", icon: Settings },
];

export const EMPLOYEE_NAV: NavItem[] = [
  { label: "My Dashboard", href: "/employee/dashboard", icon: LayoutDashboard },
  { label: "My Tasks", href: "/employee/tasks", icon: ClipboardList },
  { label: "Assigned by me", href: "/employee/tasks/assigned", icon: UserPlus, assigners: true },
  { label: "To approve", href: "/employee/approvals", icon: UserCheck, assigners: true },
  { label: "Lead Report", href: "/employee/lead-reports", icon: TrendingUp, roles: ["lead_reporter"] },
  { label: "Ad sets", href: "/employee/lead-reports/ad-sets", icon: Target, roles: ["ad_sets_manager"] }, // v2.106
  { label: "WhatsApp Leads", href: "/employee/whatsapp-leads", icon: MessageCircle, roles: ["ad_sets_manager", "management"] }, // v2.117
  { label: "Lead quality", href: "/employee/lead-quality", icon: Star, roles: ["lead_quality"] }, // v2.106
  { label: "Not Started", href: "/employee/tasks/status/not-started", icon: CircleDashed },
  { label: "In Progress", href: "/employee/tasks/status/in-progress", icon: Loader },
  { label: "On Hold", href: "/employee/tasks/status/on-hold", icon: PauseCircle },
  { label: "Under Review", href: "/employee/tasks/status/under-review", icon: ClipboardCheck },
  { label: "Completed", href: "/employee/tasks/status/completed", icon: CheckCircle2 },
  { label: "Sales Orders", href: "/employee/orders", icon: ReceiptText, roles: ORDER_ROLES },
  { label: "Estimates", href: "/employee/estimates", icon: Calculator, roles: ["salesperson", "management"] },
  { label: "Rate Calculator", href: "/employee/rates", icon: IndianRupee, roles: ["salesperson", "management"] },
  { label: "My Drive", href: "/employee/drive", icon: HardDrive, feature: "drive" },
  { label: "Password Vault", href: "/employee/vault", icon: KeyRound, feature: "vault" },
  { label: "Marketing", href: "/employee/marketing", icon: Megaphone, feature: "marketing" }, // v2.39
  { label: "Analytics", href: "/employee/analytics", icon: PieChart, roles: ["analytics"] }, // v2.83: Lalan Sir
  { label: "Order Pipeline", href: "/employee/orders/pipeline", icon: LayoutGrid, roles: ["management", "design_escalation"] },
  { label: "Vendors", href: "/employee/vendors", icon: Factory, roles: ["management"] },
  { label: "Team today", href: "/employee/team-today", icon: CalendarCheck, roles: ["management"] }, // v2.75
  { label: "Roles & responsibilities", href: "/employee/responsibilities", icon: ScrollText, roles: ["management"] }, // v2.68
  { label: "Vendors Board", href: "/employee/boards/vendors", icon: Truck, roles: ["management"] },
  // v2.80: hidden for now: { label: "Paper Stock", href: "/employee/paper-stock", icon: Boxes, roles: ["paper"] },
  { label: "Designers Board", href: "/employee/boards/designers", icon: Palette, roles: ["management", "designer_incharge"] },
  { label: "Plates Board", href: "/employee/boards/plates", icon: Layers, roles: ["management", "designer_incharge", "plate", "plate_designer"] }, // v2.90, v2.97
  { label: "Ready to send plate", href: "/employee/plate-ready", icon: Send, roles: ["designer_incharge", "plate_designer"] }, // v2.76, v2.97
  { label: "Plates report", href: "/employee/plate-report", icon: Layers, roles: ["plate"] }, // v2.112: Lallan Sir
  { label: "Transport charges", href: "/employee/freight", icon: Truck, roles: ["dispatch", "management", "accounts"] }, // v2.96
  { label: "My Board", href: "/employee/boards/my-design", icon: Palette, roles: ["designer"] }, // v2.55: own jobs
  { label: "My Plates", href: "/employee/boards/my-plates", icon: Layers, roles: ["designer", "plate_designer"] }, // v2.90; v2.97 plate designers
  { label: "Attendance record", href: "/employee/attendance", icon: CalendarCheck, roles: ["management", "designer_incharge"] }, // v2.50 / v2.52
  { label: "Bills", href: "/employee/bills", icon: FileText, roles: ["salesperson", "management"] },
  { label: "Client ledger", href: "/employee/ledger", icon: BookOpen, roles: ["management", "accounts"] }, // v2.54
  { label: "GST reports", href: "/employee/gst-reports", icon: FileSpreadsheet, roles: ["management"] }, // v2.54
  { label: "Payments to verify", href: "/employee/payments-to-verify", icon: BadgeCheck, roles: ["accounts", "management"] }, // v2.26 / v2.54
  { label: "Bank Reconciliation", href: "/employee/reconcile", icon: Landmark, roles: ["accounts", "bank_statements"] },
  { label: "My Conversations", href: "/employee/conversations", icon: MessageSquare, badge: "unread" },
  { label: "Groups", href: "/employee/groups", icon: MessagesSquare, badge: "groups" }, // v2.30
  { label: "Video Jobs", href: "/employee/video-jobs", icon: Clapperboard, video: true }, // v2.31
  { label: "Graphic Jobs", href: "/employee/graphic-jobs", icon: ImageIcon, graphic: true }, // v2.46
  { label: "Design Analytics", href: "/employee/design-analytics", icon: PieChart, creative: true }, // v2.46
  { label: "Notifications", href: "/employee/notifications", icon: Bell },
  { label: "My Profile", href: "/employee/profile", icon: UserCircle },
];

export const PHASE_NAMES: Record<number, string> = {
  2: "Phase 2 — Task management",
  3: "Phase 3 — Task detail, milestones, calendar & activity logs",
  4: "Phase 4 — Review & approval workflow",
  5: "Phase 5 — Real-time task conversations",
  6: "Phase 6 — Notifications & announcements",
  7: "Phase 7 — Command center, reports & analytics",
  8: "Phase 8 — Settings, backups & hardening",
};

export function findNavItem(items: NavItem[], pathname: string): NavItem | undefined {
  return [...items]
    .sort((a, b) => b.href.length - a.href.length)
    .find((i) => pathname === i.href || pathname.startsWith(`${i.href}/`));
}
