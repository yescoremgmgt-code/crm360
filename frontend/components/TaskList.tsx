"use client";

import type { RefObject } from "react";
import { ArrowDown, ArrowUp, ChevronDown, ChevronLeft, ChevronRight, Filter, Plus, Search, Star, Tag, UserPlus, X } from "lucide-react";
import Link from "next/link";
import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";

import { VoiceBox } from "@/components/VoiceBox";
import { useAuth } from "@/components/AuthProvider";
import { AssigneeStack, DueDate, OverdueBadge, PriorityBadge, ProgressBar, SelfAddedBadge, StatusBadge } from "@/components/TaskBits";
import { TaskFormModal } from "@/components/TaskFormModal";
import { LabelChip, LabelManager, LabelPicker } from "@/components/TaskLabels";
import { VoiceTaskButton } from "@/components/VoiceTaskButton";
import { Alert, Button, Card, cx, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { PRIORITIES, PRIORITY_META, STATUS_META, STATUSES } from "@/lib/taskMeta";
import { tasksService, type TaskQuery } from "@/services/tasks";
import { usersService } from "@/services/users";
import type { Department, Task, TaskLabel, TaskList as TaskListData, TaskPriority, TaskStatus, User } from "@/types";

interface Props {
  role: "admin" | "employee";
  /** Lock the list to one status (employee sidebar pages). */
  fixedStatus?: TaskStatus;
  /** Lock the list to one employee (employee management page). */
  fixedAssigneeId?: number;
  /** Employee: show the tasks I assigned to others. */
  assignedByMe?: boolean;
  /** Quick preset used by tabs, e.g. only overdue. */
  preset?: Partial<TaskQuery>;
  allowCreate?: boolean;
  compact?: boolean;
}

const selectCls =
  "rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm text-slate-700 focus:border-navy-500 focus:outline-none focus:ring-2 focus:ring-navy-100";

type SortKey = "task_number" | "title" | "priority" | "status" | "start_date" | "due_date" | "updated_at";

// v2.19: quick tabs and grouping, remembered per person on this device
// v2.75: views worked out on the server (Today = due today + overdue, not yet sent for review)
type Tab = "today" | "overdue" | "upcoming" | "in_review" | "done" | "cancel_requests" | "starred" | "all";
const VIEW_TABS: Tab[] = ["today", "overdue", "upcoming", "in_review", "done", "cancel_requests"];
type GroupBy = "none" | "due" | "status" | "priority" | "given" | "label";
const TABS: [Tab, string][] = [["today", "Today"], ["overdue", "Overdue"], ["upcoming", "Upcoming"], ["in_review", "In review"],
  ["done", "Done"], ["cancel_requests", "Cancel requests"], ["starred", "Starred"], ["all", "All"]];
const GROUPS: [GroupBy, string][] = [["none", "No grouping"], ["due", "Due date"], ["status", "Status"], ["priority", "Priority"], ["given", "Who gave it"], ["label", "My label"]];
const DUE_ORDER = ["Overdue", "Due today", "This week", "Later", "No due date", "Done"];
const indiaToday = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const plusDays = (iso: string, n: number) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};
function loadView(key: string): { tab: Tab; group: GroupBy } {
  try {
    const v = JSON.parse(localStorage.getItem(key) || "{}");
    return { tab: TABS.some(([k]) => k === v.tab) ? v.tab : "today", group: GROUPS.some(([k]) => k === v.group) ? v.group : "none" };
  } catch {
    return { tab: "today", group: "none" };
  }
}

export function TaskList({ role, fixedStatus, fixedAssigneeId, preset, allowCreate, compact, assignedByMe }: Props) {
  const isAdmin = role === "admin";
  const base = isAdmin ? "/admin/tasks" : "/employee/tasks";
  const { user } = useAuth();

  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<TaskStatus | "">("");
  const [priority, setPriority] = useState<TaskPriority | "">("");
  const [assignee, setAssignee] = useState("");
  const [department, setDepartment] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [archived, setArchived] = useState(false);
  const [addedBy, setAddedBy] = useState<"" | "admin" | "employee" | "assigned">("");
  const [startFrom, setStartFrom] = useState("");
  const [startTo, setStartTo] = useState("");
  const [dueFrom, setDueFrom] = useState("");
  const [dueTo, setDueTo] = useState("");
  const [moreFilters, setMoreFilters] = useState(false);
  const [sort, setSort] = useState<SortKey>((preset?.sort as SortKey | undefined) ?? "updated_at");
  const [order, setOrder] = useState<"asc" | "desc">(preset?.order ?? "desc");
  const [page, setPage] = useState(1);
  const organise = !compact; // v2.19: tabs, labels, stars and grouping on full lists
  const viewKey = `ct360.tasks.view2.${role}${assignedByMe ? ".given" : ""}${fixedStatus ? `.${fixedStatus}` : ""}`;
  const [tab, setTab] = useState<Tab>("today");
  const [viewCounts, setViewCounts] = useState<Record<string, number>>({});
  const [groupBy, setGroupBy] = useState<GroupBy>("none");
  const [labelId, setLabelId] = useState("");
  const [myLabels, setMyLabels] = useState<TaskLabel[]>([]);
  const [teamLabels, setTeamLabels] = useState<TaskLabel[]>([]);
  const [labelsKey, setLabelsKey] = useState(0);
  const [managing, setManaging] = useState(false);
  const [picking, setPicking] = useState<Task | null>(null);
  const [folded, setFolded] = useState<string[]>([]);
  const pageSize = compact ? 10 : groupBy !== "none" ? 100 : 25;

  useEffect(() => {
    if (!organise) return;
    const v = loadView(viewKey);
    setTab(v.tab);
    setGroupBy(v.group);
  }, [organise, viewKey]);

  function saveView(next: { tab?: Tab; group?: GroupBy }) {
    try {
      localStorage.setItem(viewKey, JSON.stringify({ tab: next.tab ?? tab, group: next.group ?? groupBy }));
    } catch {
      /* private mode: just don't remember */
    }
  }

  useEffect(() => {
    if (!organise) return;
    tasksService.labels().then((r) => setMyLabels(r.labels)).catch(() => undefined);
    if (isAdmin) tasksService.labels(true).then((r) => setTeamLabels(r.labels.filter((l) => l.owner_id !== user?.id))).catch(() => undefined);
  }, [organise, isAdmin, user?.id, labelsKey]);

  const [data, setData] = useState<TaskListData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState<false | "own" | "assign">(false);
  const canAssign = !!user && user.role !== "admin" && (user.assign_scope ?? "none") !== "none";
  const showPeople = (isAdmin && !fixedAssigneeId) || !!assignedByMe;
  const [reloadKey, setReloadKey] = useState(0);

  const [employees, setEmployees] = useState<User[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);

  useEffect(() => {
    if (!isAdmin) return;
    usersService.list({ role: "employee" }).then(setEmployees).catch(() => undefined);
    usersService.departments().then(setDepartments).catch(() => undefined);
  }, [isAdmin]);

  // Debounce the search box.
  useEffect(() => {
    const t = setTimeout(() => setQ(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const query = useMemo<TaskQuery>(() => {
    const s = fixedStatus ?? status;
    const tabQ: Partial<TaskQuery> = !organise ? {} : tab === "starred" ? { starred: true } : VIEW_TABS.includes(tab) ? { view: tab as TaskQuery["view"] } : {};
    const groupSort: Partial<TaskQuery> = groupBy === "due" ? { sort: "due_date", order: "asc" } : groupBy === "status" ? { sort: "status", order: "asc" }
      : groupBy === "priority" ? { sort: "priority", order: "desc" } : {};
    return {
      ...preset,
      q: q || undefined,
      status: s ? [s] : preset?.status,
      priority: priority ? [priority] : undefined,
      assignee_id: fixedAssigneeId ?? (assignee ? Number(assignee) : undefined),
      department_id: department ? Number(department) : undefined,
      overdue: overdueOnly ? true : preset?.overdue,
      include_archived: isAdmin && archived ? true : undefined,
      added_by: addedBy || undefined,
      assigned_by_me: assignedByMe || undefined,
      start_from: startFrom || undefined,
      start_to: startTo || undefined,
      due_from: dueFrom || undefined,
      due_to: dueTo || undefined,
      sort,
      order,
      ...tabQ,
      ...groupSort,
      label_id: labelId ? Number(labelId) : undefined,
      page,
      page_size: pageSize,
    };
  }, [preset, q, status, fixedStatus, priority, assignee, fixedAssigneeId, department, overdueOnly, archived, isAdmin, startFrom, startTo, dueFrom, dueTo, addedBy, assignedByMe, sort, order, page, pageSize, organise, tab, groupBy, labelId]);

  // Go back to page 1 whenever a filter changes.
  useEffect(() => {
    setPage(1);
  }, [q, status, priority, assignee, department, overdueOnly, archived, startFrom, startTo, dueFrom, dueTo, addedBy, sort, order, tab, groupBy, labelId]);

  useEffect(() => {
    let active = true; // ignore responses from superseded requests
    setLoading(true);
    setError(null);
    tasksService
      .list(query)
      .then((d) => active && setData(d))
      .catch((e) => active && setError(errorMessage(e)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [query, reloadKey]);

  // v2.75: counts on the view tabs
  useEffect(() => {
    if (!organise || fixedStatus || fixedAssigneeId) return;
    tasksService.viewCounts(!!assignedByMe).then(setViewCounts).catch(() => undefined);
  }, [organise, fixedStatus, fixedAssigneeId, assignedByMe, reloadKey, data]);

  function toggleSort(key: SortKey) {
    if (sort === key) setOrder((o) => (o === "asc" ? "desc" : "asc"));
    else {
      setSort(key);
      setOrder(key === "updated_at" || key === "priority" ? "desc" : "asc");
    }
  }

  const activeFilterCount = [status, priority, assignee, department, startFrom, startTo, dueFrom, dueTo, addedBy, labelId].filter(Boolean).length + (overdueOnly ? 1 : 0) + (archived ? 1 : 0);

  function clearFilters() {
    setSearch("");
    setStatus("");
    setPriority("");
    setAssignee("");
    setDepartment("");
    setOverdueOnly(false);
    setArchived(false);
    setStartFrom("");
    setStartTo("");
    setDueFrom("");
    setDueTo("");
    setAddedBy("");
    setLabelId("");
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;

  // v2.19: stars, labels and groups
  const starredIds = new Set(data?.starred ?? []);
  const labelsOf = (t: Task) => data?.labels?.[String(t.id)] ?? [];
  const teamOf = (t: Task) => data?.team_labels?.[String(t.id)] ?? [];
  async function toggleStar(t: Task) {
    try {
      await tasksService.star(t.id, !starredIds.has(t.id));
      setReloadKey((k) => k + 1);
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  function groupsOf(t: Task): string[] {
    const td = indiaToday();
    switch (groupBy) {
      case "due":
        if (t.status === "completed" || t.status === "cancelled") return ["Done"];
        if (t.is_overdue) return ["Overdue"];
        if (!t.due_date) return ["No due date"];
        if (t.due_date === td) return ["Due today"];
        if (t.due_date <= plusDays(td, 6)) return ["This week"];
        return ["Later"];
      case "status":
        return [STATUS_META[t.status].label];
      case "priority":
        return [PRIORITY_META[t.priority].label];
      case "given":
        return [t.assigner?.full_name ?? t.created_by?.full_name ?? "Unknown"];
      case "label": {
        const ls = labelsOf(t);
        return ls.length ? ls.map((l) => l.name) : ["No label"];
      }
      default:
        return [""];
    }
  }
  const grouped = (() => {
    if (!data || groupBy === "none") return null;
    const map = new Map<string, Task[]>();
    for (const t of data.items) for (const g of groupsOf(t)) map.set(g, [...(map.get(g) ?? []), t]);
    const keys = [...map.keys()];
    if (groupBy === "due") keys.sort((a, b) => DUE_ORDER.indexOf(a) - DUE_ORDER.indexOf(b));
    else if (groupBy === "given" || groupBy === "label") keys.sort((a, b) => (a === "No label") ? 1 : (b === "No label") ? -1 : a.localeCompare(b));
    return keys.map((k) => ({ key: k, rows: map.get(k) ?? [] }));
  })();
  const colCount = 6 + (showPeople ? 1 : 0) + (compact ? 0 : 2);

  const Th = ({ k, children, className }: { k?: SortKey; children: ReactNode; className?: string }) => (
    <th className={cx("px-3 py-3 font-medium", className)}>
      {k ? (
        <button onClick={() => toggleSort(k)} className="inline-flex items-center gap-1 uppercase hover:text-slate-700">
          {children}
          {sort === k && (order === "asc" ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
        </button>
      ) : (
        children
      )}
    </th>
  );

  return (
    <>
      <Card>
        <div className="flex flex-col gap-3 border-b border-slate-200 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <VoiceBox
              className="min-w-48 flex-1"
              render={(ref, pad) => (
                <>
                  <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
                  <input
                    ref={ref as RefObject<HTMLInputElement>}
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search title, task ID or description…"
                    className={`w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-navy-500 focus:outline-none focus:ring-2 focus:ring-navy-100 ${pad}`}
                  />
                </>
              )}
            />
            {!fixedStatus && (
              <select className={selectCls} value={status} onChange={(e) => setStatus(e.target.value as TaskStatus | "")} aria-label="Status">
                <option value="">All statuses</option>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {STATUS_META[s].label}
                  </option>
                ))}
              </select>
            )}
            <select className={selectCls} value={priority} onChange={(e) => setPriority(e.target.value as TaskPriority | "")} aria-label="Priority">
              <option value="">All priorities</option>
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {PRIORITY_META[p].label}
                </option>
              ))}
            </select>
            {isAdmin && !fixedAssigneeId && (
              <select className={selectCls} value={assignee} onChange={(e) => setAssignee(e.target.value)} aria-label="Employee">
                <option value="">All employees</option>
                {employees.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.full_name}
                  </option>
                ))}
              </select>
            )}
            <label className="flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-700">
              <input type="checkbox" checked={overdueOnly} onChange={(e) => setOverdueOnly(e.target.checked)} className="accent-red-600" />
              Overdue
            </label>
            <Button variant="secondary" onClick={() => setMoreFilters((m) => !m)}>
              <Filter className="h-4 w-4" aria-hidden /> More
            </Button>
            {activeFilterCount > 0 && (
              <Button variant="ghost" onClick={clearFilters}>
                <X className="h-4 w-4" aria-hidden /> Clear
              </Button>
            )}
            {allowCreate && (
              <div className="ml-auto flex flex-wrap gap-2">
                <VoiceTaskButton onCreated={() => setReloadKey((k) => k + 1)} />
                {!isAdmin && canAssign && (
                  <Button variant={assignedByMe ? "primary" : "secondary"} onClick={() => setCreating("assign")}>
                    <UserPlus className="h-4 w-4" aria-hidden /> Assign a task
                  </Button>
                )}
                {!assignedByMe && (
                  <Button onClick={() => setCreating("own")}>
                    <Plus className="h-4 w-4" aria-hidden /> {isAdmin ? "New task" : "Add my task"}
                  </Button>
                )}
              </div>
            )}
          </div>

          {moreFilters && (
            <div className="grid gap-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-2 lg:grid-cols-4">
              <label className="text-xs text-slate-600">
                Added by
                <select
                  className={cx(selectCls, "mt-1 w-full")}
                  value={addedBy}
                  onChange={(e) => setAddedBy(e.target.value as "" | "admin" | "employee" | "assigned")}
                >
                  <option value="">Anyone</option>
                  <option value="admin">{isAdmin ? "Me (the boss)" : "The boss"}</option>
                  <option value="employee">{isAdmin ? "Employees themselves" : "Me (self-added)"}</option>
                  <option value="assigned">{isAdmin ? "Assigned by employees" : "Another employee"}</option>
                </select>
              </label>
              {isAdmin && (
                <label className="text-xs text-slate-600">
                  Department
                  <select className={cx(selectCls, "mt-1 w-full")} value={department} onChange={(e) => setDepartment(e.target.value)}>
                    <option value="">All departments</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="text-xs text-slate-600">
                Start date from
                <input type="date" className={cx(selectCls, "mt-1 w-full")} value={startFrom} onChange={(e) => setStartFrom(e.target.value)} />
              </label>
              <label className="text-xs text-slate-600">
                Start date to
                <input type="date" className={cx(selectCls, "mt-1 w-full")} value={startTo} onChange={(e) => setStartTo(e.target.value)} />
              </label>
              <label className="text-xs text-slate-600">
                Due date from
                <input type="date" className={cx(selectCls, "mt-1 w-full")} value={dueFrom} onChange={(e) => setDueFrom(e.target.value)} />
              </label>
              <label className="text-xs text-slate-600">
                Due date to
                <input type="date" className={cx(selectCls, "mt-1 w-full")} value={dueTo} onChange={(e) => setDueTo(e.target.value)} />
              </label>
              {isAdmin && (
                <label className="flex items-center gap-2 self-end pb-2 text-sm text-slate-700">
                  <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
                  Include archived
                </label>
              )}
            </div>
          )}

          {organise && (
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {TABS.filter(([k]) => k !== "cancel_requests" || isAdmin || (viewCounts.cancel_requests ?? 0) > 0).map(([k, label]) => (
                  <button key={k} type="button" onClick={() => { setTab(k); saveView({ tab: k }); }}
                    className={cx("inline-flex items-center gap-1 rounded-full border px-3 py-1 text-sm",
                      tab === k ? "border-navy-700 bg-navy-50 font-medium text-navy-900" : "border-slate-300 text-slate-600 hover:bg-slate-50")}>
                    {k === "starred" && <Star className="h-3.5 w-3.5" aria-hidden />} {label}
                    {viewCounts[k] != null && viewCounts[k] > 0 && (
                      <span className={cx("rounded-full px-1.5 text-xs font-semibold",
                        k === "overdue" || k === "cancel_requests" ? "bg-red-100 text-red-700" : "bg-slate-200 text-slate-700")}>{viewCounts[k]}</span>
                    )}
                  </button>
                ))}
                <label className="ml-auto flex items-center gap-1.5 text-sm text-slate-600">
                  Group by
                  <select className={selectCls} value={groupBy} aria-label="Group by"
                    onChange={(e) => { const g = e.target.value as GroupBy; setGroupBy(g); setFolded([]); saveView({ group: g }); }}>
                    {GROUPS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                  </select>
                </label>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <Tag className="h-4 w-4 text-slate-400" aria-hidden />
                {myLabels.length === 0 && <span className="text-xs text-slate-500">No labels yet —</span>}
                {myLabels.map((l) => (
                  <LabelChip key={l.id} label={l} active={labelId === String(l.id)}
                    onClick={() => setLabelId((cur) => (cur === String(l.id) ? "" : String(l.id)))} />
                ))}
                {isAdmin && teamLabels.length > 0 && (
                  <select className={cx(selectCls, "py-1 text-xs")} aria-label="Team labels"
                    value={teamLabels.some((l) => String(l.id) === labelId) ? labelId : ""}
                    onChange={(e) => setLabelId(e.target.value)}>
                    <option value="">Team labels…</option>
                    {teamLabels.map((l) => <option key={l.id} value={l.id}>{l.owner_name}: {l.name} ({l.tasks ?? 0})</option>)}
                  </select>
                )}
                <button type="button" onClick={() => setManaging(true)} className="text-xs text-navy-700 underline">
                  {myLabels.length ? "Manage labels" : "make your first label"}
                </button>
              </div>
            </div>
          )}
        </div>

        {error ? (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        ) : !data && loading ? (
          <Spinner />
        ) : data && data.items.length === 0 ? (
          <div className="px-6 py-14 text-center text-sm text-slate-500">
            {data.total === 0 && activeFilterCount === 0 && !q
              ? isAdmin
                ? "No tasks yet. Click “New task” to assign the first one."
                : "No tasks here yet."
              : tab === "starred" ? "No starred tasks. Click the ☆ next to a task to pin it here." : "No tasks match these filters."}
          </div>
        ) : data ? (
          <div className={cx("overflow-x-auto", loading && "opacity-60")}>
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <Th k="task_number">ID</Th>
                  <Th k="title">Task</Th>
                  {showPeople && <Th>Assigned to</Th>}
                  <Th k="priority">Priority</Th>
                  {!compact && <Th k="start_date">Start</Th>}
                  <Th k="due_date">Due</Th>
                  <Th k="status">Status</Th>
                  <Th className="w-36">Progress</Th>
                  {!compact && <Th k="updated_at">Updated</Th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(grouped ?? [{ key: "", rows: data.items }]).map(({ key: gk, rows }) => (
                  <Fragment key={gk || "all"}>
                    {grouped && (
                      <tr className="bg-slate-50">
                        <td colSpan={colCount} className="px-3 py-2">
                          <button type="button" className="inline-flex items-center gap-1.5 text-sm font-semibold text-slate-800"
                            onClick={() => setFolded((f) => (f.includes(gk) ? f.filter((x) => x !== gk) : [...f, gk]))}>
                            {folded.includes(gk) ? <ChevronRight className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                            {gk} <span className="rounded-full bg-slate-200 px-2 text-xs font-medium text-slate-700">{rows.length}</span>
                          </button>
                        </td>
                      </tr>
                    )}
                    {!folded.includes(gk) && rows.map((t) => (
                  <tr key={`${gk}-${t.id}`} className={cx(t.is_overdue && t.status !== "under_review" ? "bg-red-50/70 hover:bg-red-50" : "hover:bg-slate-50/70", t.archived_at && "opacity-60")}>
                    <td className="whitespace-nowrap px-3 py-3 font-mono text-xs text-slate-500">
                      {organise && (
                        <button type="button" onClick={() => void toggleStar(t)} className="mr-1.5 align-middle"
                          aria-label={starredIds.has(t.id) ? "Unstar" : "Star"} title={starredIds.has(t.id) ? "Starred — click to unstar" : "Star (pin to top)"}>
                          <Star className={cx("inline h-4 w-4", starredIds.has(t.id) ? "fill-amber-400 text-amber-500" : "text-slate-300 hover:text-amber-500")} />
                        </button>
                      )}
                      <Link href={`${base}/${t.id}`} className="hover:text-navy-700 hover:underline">
                        {t.task_code}
                      </Link>
                    </td>
                    <td className="max-w-xs px-3 py-3">
                      <Link href={`${base}/${t.id}`} className="block truncate font-medium text-slate-900 hover:text-navy-700 hover:underline">
                        {t.title}
                      </Link>
                      <div className="flex items-center gap-1.5">
                        {t.department && <span className="truncate text-xs text-slate-400">{t.department.name}</span>}
                        <SelfAddedBadge task={t} />
                      </div>
                      {organise && (
                        <div className="mt-1 flex flex-wrap items-center gap-1">
                          {labelsOf(t).map((l) => <LabelChip key={l.id} label={l} />)}
                          {teamOf(t).map((l) => <LabelChip key={l.id} label={l} owner />)}
                          <button type="button" onClick={() => setPicking(t)} className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-navy-700"
                            aria-label="Labels" title="Add or remove my labels">
                            <Tag className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      )}
                    </td>
                    {showPeople && (
                      <td className="px-3 py-3">
                        <AssigneeStack users={t.assignees.map((a) => a.user)} />
                      </td>
                    )}
                    <td className="px-3 py-3">
                      <PriorityBadge priority={t.priority} />
                    </td>
                    {!compact && <td className="whitespace-nowrap px-3 py-3 text-slate-600">{t.start_date ? new Date(t.start_date + "T00:00:00").toLocaleDateString("en-IN", { day: "2-digit", month: "short" }) : "—"}</td>}
                    <td className="px-3 py-3">
                      <DueDate date={t.due_date} status={t.status} overdue={t.is_overdue} />
                    </td>
                    <td className="px-3 py-3">
                      <div className="flex flex-col items-start gap-1">
                        <StatusBadge status={t.status} />
                        {t.is_overdue && <OverdueBadge />}
                        {t.archived_at && <span className="text-xs text-slate-400">Archived</span>}
                      </div>
                    </td>
                    <td className="px-3 py-3">
                      <ProgressBar value={t.progress} />
                    </td>
                    {!compact && <td className="whitespace-nowrap px-3 py-3 text-xs text-slate-500">{timeAgo(t.updated_at)}</td>}
                  </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}

        {data && data.total > 0 && (
          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-sm text-slate-600">
            <span>
              {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, data.total)} of {data.total}
            </span>
            <div className="flex items-center gap-1">
              <Button variant="ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} aria-label="Previous page">
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <span className="px-2">
                Page {page} of {totalPages}
              </span>
              <Button variant="ghost" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)} aria-label="Next page">
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          </div>
        )}
      </Card>

      {managing && (
        <LabelManager labels={myLabels} onClose={() => setManaging(false)}
          onChanged={() => { setLabelsKey((k) => k + 1); setReloadKey((k) => k + 1); }} />
      )}
      {picking && (
        <LabelPicker taskId={picking.id} taskTitle={`${picking.task_code} · ${picking.title}`} labels={myLabels}
          selected={labelsOf(picking).map((l) => l.id)} onClose={() => setPicking(null)}
          onManage={() => { setPicking(null); setManaging(true); }}
          onSaved={() => { setPicking(null); setReloadKey((k) => k + 1); setLabelsKey((k) => k + 1); }} />
      )}
      {creating && (
        <TaskFormModal
          defaultAssigneeIds={fixedAssigneeId ? [fixedAssigneeId] : []}
          selfUserId={isAdmin ? undefined : user?.id}
          assignMode={creating === "assign"}
          onClose={() => setCreating(false)}
          onSaved={() => {
            setCreating(false);
            setReloadKey((k) => k + 1);
          }}
        />
      )}
    </>
  );
}
