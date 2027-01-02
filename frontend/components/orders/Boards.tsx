"use client";

import { AlertTriangle, Factory, Palette, PauseCircle, Phone, PlayCircle, RefreshCw, UserCog } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { HoverDesign } from "@/components/orders/DesignViewer";
import { DesignerAttendance } from "@/components/orders/DesignerAttendance";
import { OrderDetail } from "@/components/orders/OrderDetail";
import { Alert, Badge, Button, Card, cx, Modal, PageHeader, SelectField, Spinner, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { ProofThumb } from "@/components/orders/ProofLightbox";
import { boardsService, type DesignersBoard, type PlateCard, type PlatesBoard, type VendorsBoard } from "@/services/boards";
import { ordersService, type OrderMeta } from "@/services/orders";
import { useVisibleInterval } from "@/lib/visible";

const rs = (v: string | null) => (v === null || v === "" ? "—" : `₹${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`);

function useBase(): string {
  const { user } = useAuth();
  return user?.role === "admin" ? "/admin" : "/employee";
}

function Stat({ label, value, danger }: { label: string; value: number; danger?: boolean }) {
  return (
    <Card className="p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cx("text-xl font-semibold tabular-nums", danger && value > 0 ? "text-red-600" : "text-slate-900")}>{value}</div>
    </Card>
  );
}

function useBoard<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(() => {
    load().then((d) => { setData(d); setError(null); }).catch((e) => setError(errorMessage(e)));
  }, [load]);
  useEffect(() => {
    refresh();
  }, [refresh]);
  useVisibleInterval(refresh, 120_000); // v2.119: paused while the app is in the background
  return { data, error, refresh };
}

// ----------------------------------------------------------------------------- vendors

export function VendorsBoardPage() {
  const base = useBase();
  const { data, error, refresh } = useBoard<VendorsBoard>(boardsService.vendors);
  const [onlyBusy, setOnlyBusy] = useState(true);

  return (
    <>
      <PageHeader
        title="Vendors board"
        subtitle="Every vendor's open jobs and when each is due back. Point at a job to see its design; click it for the full order."
        actions={<Button variant="secondary" onClick={refresh}><RefreshCw className="mr-1 h-4 w-4" aria-hidden /> Refresh</Button>}
      />
      {error && <Alert>{error}</Alert>}
      {data?.warnings_paused && (
        <div className="mb-3"><Alert tone="amber">Order warnings are paused by the Boss — no delay or overdue marks until they are resumed.</Alert></div>
      )}
      {!data ? (
        !error && <Spinner />
      ) : (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Active vendors" value={data.totals.vendors} />
            <Stat label="With open jobs" value={data.totals.busy} />
            <Stat label="Open jobs" value={data.totals.jobs} />
            <Stat label="Overdue" value={data.totals.overdue} danger />
          </div>
          <label className="mb-3 flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={onlyBusy} onChange={(e) => setOnlyBusy(e.target.checked)} /> Only vendors with open jobs
          </label>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {data.vendors.filter((v) => !onlyBusy || v.open > 0).map((v) => (
              <Card key={v.id} className={cx("flex flex-col", v.overdue > 0 && "border-red-200")}>
                <div className="border-b border-slate-100 px-4 py-3">
                  <div className="flex items-center gap-2">
                    <Factory className="h-4 w-4 text-slate-400" aria-hidden />
                    <span className="font-semibold text-slate-900">{v.name}</span>
                    <span className="ml-auto flex gap-1">
                      <Badge tone="navy">{v.open} open</Badge>
                      {v.overdue > 0 && <Badge tone="red">{v.overdue} overdue</Badge>}
                    </span>
                  </div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    {v.contact && <><Phone className="mr-1 inline h-3 w-3" aria-hidden />{v.contact} · </>}
                    {v.services.join(", ")}
                  </div>
                </div>
                {v.jobs.length === 0 ? (
                  <p className="px-4 py-4 text-sm text-slate-400">No open jobs.</p>
                ) : (
                  <ul className="space-y-2 p-3">
                    {v.jobs.map((j) => (
                      <li key={`${j.order_id}-${j.step}`}>
                        <HoverDesign orderId={j.order_id} versionId={j.version_id} orderCode={j.order_code}>
                          <Link href={`${base}/orders/${j.order_id}`}
                            className={cx("block rounded-lg border px-3 py-2 pr-8 text-sm hover:bg-slate-50",
                              j.overdue ? "border-red-200 bg-red-50/40" : j.due_today ? "border-amber-200 bg-amber-50/40" : "border-slate-200")}>
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-[11px] text-slate-500">{j.order_code}</span>
                              <Badge tone="slate">{j.step}</Badge>
                            </div>
                            <div className="truncate font-medium text-slate-900">{j.customer_name} · {j.product}</div>
                            {j.part_of && <div className="text-[11px] text-sky-700">Part of {j.part_of}</div>}
                            <div className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-slate-500">
                              <span>{j.status}</span>
                              <span>{j.quantity.toLocaleString("en-IN")} {j.unit}</span>
                              {j.sent_on && <span>Sent {formatDate(j.sent_on)}{j.days_at_vendor != null ? ` · ${j.days_at_vendor} day${j.days_at_vendor === 1 ? "" : "s"} at vendor` : ""}</span>}
                              {j.old_job && <span className="text-slate-400">Old job</span>}
                            </div>
                            <div className={cx("mt-1 text-xs font-medium", j.overdue ? "text-red-600" : j.due_today ? "text-amber-700" : "text-slate-700")}>
                              {j.overdue && <AlertTriangle className="mr-1 inline h-3 w-3" aria-hidden />}
                              {j.due ? <>Due {formatDate(j.due)}{j.due_today ? " (today)" : ""}{j.due_source === "delivery" ? " · order delivery date" : ""}</> : "No due date"}
                            </div>
                          </Link>
                        </HoverDesign>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            ))}
          </div>
          <p className="mt-3 text-xs text-slate-500">
            Due date = the &quot;Expected back on&quot; date entered in the production step; if it&apos;s empty, the order&apos;s delivery date.
          </p>
        </>
      )}
    </>
  );
}

// ----------------------------------------------------------------------------- designers

export function DesignersBoardPage({ mine = false }: { mine?: boolean } = {}) {
  const base = useBase();
  // v2.55: mine = a designer's own board ("My Board") — only their card, no reassign or attendance
  const { data, error, refresh } = useBoard<DesignersBoard>(mine ? boardsService.myDesign : boardsService.designers);
  const [open, setOpen] = useState<{ id: number; code: string } | null>(null);
  // v2.22: the Boss, Satish and Lallan (management) can move a job to another designer from here
  const [meta, setMeta] = useState<OrderMeta | null>(null);
  const [moving, setMoving] = useState<{ id: number; customer: string; from: number } | null>(null);
  useEffect(() => { ordersService.meta().then(setMeta).catch(() => undefined); }, []);
  const canMove = !mine && !!meta && (meta.my_roles.includes("*") || meta.my_roles.includes("management")
    || meta.my_roles.includes("designer_incharge")); // v2.52: Designer In-charge
  // v2.51: Active / Inactive tab per designer, and marking jobs inactive / active
  const [tabs, setTabs] = useState<Record<number, "active" | "approved" | "inactive">>({});
  const [inact, setInact] = useState<{ id: number; customer: string; activate: boolean } | null>(null);

  return (
    <>
      <PageHeader
        title={mine ? "My Board" : "Designers board"}
        subtitle={mine ? "Your open design jobs — Active, and Inactive when the client isn't responding. Click a job to open the order."
          : "Every designer and their open design jobs. Point at a job to see the latest design; click it to see the order."}
        actions={<Button variant="secondary" onClick={refresh}><RefreshCw className="mr-1 h-4 w-4" aria-hidden /> Refresh</Button>}
      />
      {!mine && <DesignerAttendance mode="board" onChange={refresh} />}
      {error && <Alert>{error}</Alert>}
      {!data ? (
        !error && <Spinner />
      ) : (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {!mine && <Stat label="Designers" value={data.totals.designers} />}
            <Stat label={mine ? "My active jobs" : "Active design jobs"} value={data.totals.jobs} />
            <Stat label="Inactive (client not responding)" value={data.totals.inactive ?? 0} />
            <Stat label="Past delivery date" value={data.totals.overdue} danger />
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {data.designers.map((d) => {
              const tab = tabs[d.id] ?? "active";
              const activeJobs = d.jobs.filter((j) => !j.inactive && !j.approved);
              const approvedJobs = d.jobs.filter((j) => j.approved); // v2.59: until the plate process is done
              const inactiveJobs = d.jobs.filter((j) => j.inactive);
              const shown = tab === "active" ? activeJobs : tab === "approved" ? approvedJobs : inactiveJobs;
              return (
              <Card key={d.id} className={cx("flex flex-col", d.overdue > 0 && "border-red-200")}>
                <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-3">
                  <Palette className="h-4 w-4 text-slate-400" aria-hidden />
                  <span className="font-semibold text-slate-900">{d.name}</span>
                  {!d.is_designer && <Badge tone="slate">no designer role</Badge>}
                  <span className="ml-auto text-sm text-slate-700">
                    <b className="text-base font-bold text-slate-900">{activeJobs.length}</b> {activeJobs.length === 1 ? "job" : "jobs"}
                  </span>
                </div>
                <div className="flex gap-1 border-b border-slate-100 px-3 pt-2" role="tablist">
                  {(["active", "approved", "inactive"] as const).map((k) => {
                    const n = k === "active" ? activeJobs.length : k === "approved" ? approvedJobs.length : inactiveJobs.length;
                    return (
                      <button key={k} type="button" role="tab" aria-selected={tab === k}
                        onClick={() => setTabs((t) => ({ ...t, [d.id]: k }))}
                        className={cx("-mb-px rounded-t-md border-b-2 px-3 py-1.5 text-sm font-medium",
                          tab === k ? "border-navy-700 text-navy-700" : "border-transparent text-slate-500 hover:text-slate-800")}>
                        {k === "active" ? "Active" : k === "approved" ? "Approved" : "Inactive"} <span className="tabular-nums">({n})</span>
                      </button>
                    );
                  })}
                </div>
                {shown.length === 0 ? (
                  <p className="px-4 py-4 text-sm text-slate-400">{tab === "active" ? "No active design jobs." : tab === "approved" ? "No approved designs waiting for sales review (plate-stage orders are on the Plates board)." : "No inactive clients."}</p>
                ) : (
                  <ul className="space-y-1.5 p-3">
                    {shown.map((j) => (
                      <li key={j.order_id} className="relative">
                        {canMove && !j.inactive && !j.approved && (
                          <button type="button" title="Reassign to another designer" aria-label={`Reassign ${j.customer_name}`}
                            onClick={() => setMoving({ id: j.order_id, customer: j.customer_name, from: d.id })}
                            className="absolute right-1.5 top-1.5 z-10 rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-navy-700">
                            <UserCog className="h-4 w-4" />
                          </button>
                        )}
                        {(data.can_manage || data.can_mark_own) && !j.approved && (
                          <button type="button" title={j.inactive ? "Make active again" : "Mark inactive"}
                            aria-label={`${j.inactive ? "Make active" : "Mark inactive"}: ${j.customer_name}`}
                            onClick={() => setInact({ id: j.order_id, customer: j.customer_name, activate: !!j.inactive })}
                            className={cx("absolute top-1.5 z-10 rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-navy-700",
                              j.inactive || !canMove ? "right-1.5" : "right-8")}>
                            {j.inactive ? <PlayCircle className="h-4 w-4" /> : <PauseCircle className="h-4 w-4" />}
                          </button>
                        )}
                        <HoverDesign orderId={j.order_id} versionId={j.version_id} orderCode={j.order_code}>
                          <button type="button" onClick={() => setOpen({ id: j.order_id, code: j.order_code })}
                            className={cx("block w-full rounded-lg border border-slate-200 px-3 py-2 text-left text-sm hover:bg-slate-50",
                              canMove && (data.can_manage || data.can_mark_own) && !j.inactive ? "pr-14" : "pr-8", j.inactive && "bg-slate-50")}>
                            <div className="truncate font-medium text-slate-900">{j.customer_name}</div>
                            <div className="mt-0.5 flex gap-4 text-xs text-slate-600">
                              <span>Amount <b className="tabular-nums text-slate-900">{rs(j.amount)}</b></span>
                              <span>Advance <b className="tabular-nums text-slate-900">{rs(j.advance)}</b></span>
                            </div>
                            {(j.products ?? 1) > 1 && (
                              <div className="mt-0.5 truncate text-[11px] text-slate-500" title={j.design_for ?? ""}>
                                {j.products_approved ?? 0} of {j.products} products approved{j.design_for ? ` · latest proof: ${j.design_for}` : ""}
                              </div>
                            )}
                            {j.approved && (
                              <div className="mt-1 text-[11px] text-emerald-700">
                                Approved by client{j.approved_at ? ` · ${formatDate(new Date(j.approved_at).toLocaleDateString("en-CA"))}` : ""}
                                {" · "}{j.stage === "sales_review" ? "Sales review (2nd payment)" : `Plate: ${j.plate_label ?? "Pending"}`}
                              </div>
                            )}
                            {j.inactive && (
                              <div className="mt-1 text-[11px] text-slate-500" title={j.inactive_reason ?? ""}>
                                Inactive since {j.inactive_at ? formatDate(new Date(j.inactive_at).toLocaleDateString("en-CA")) : "—"} · {j.inactive_days ?? 0} {j.inactive_days === 1 ? "day" : "days"}
                                {" · "}{j.inactive_auto ? "auto" : `by ${j.inactive_by ?? "—"}`}
                                <div className="truncate">{j.inactive_reason}</div>
                              </div>
                            )}
                          </button>
                        </HoverDesign>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              );
            })}
          </div>
        </>
      )}
      {inact && (
        <InactiveDialog job={inact} onClose={() => setInact(null)} onDone={() => { setInact(null); refresh(); }} />
      )}
      {moving && meta && (
        <ReassignDialog meta={meta} job={moving} onClose={() => setMoving(null)} onDone={() => { setMoving(null); refresh(); }} />
      )}
      {open && (
        <Modal open size="xl" title={`Order ${open.code}`} onClose={() => { setOpen(null); refresh(); }}>
          <div className="mb-3 text-right">
            <Link href={`${base}/orders/${open.id}`} className="text-sm text-navy-700 underline">Open full page</Link>
          </div>
          <OrderDetail orderId={open.id} base={base === "/admin" ? "/admin/orders" : "/employee/orders"} />
        </Modal>
      )}
    </>
  );
}


// ----------------------------------------------------------------------------- v2.90 Plates board

const STEP_TONE: Record<string, string> = {
  final_needed: "bg-amber-100 text-amber-800",
  sent_back: "bg-red-100 text-red-700",
  with_lallan: "bg-indigo-100 text-indigo-700",
  ready_to_send: "bg-sky-100 text-sky-800",
  in_process: "bg-violet-100 text-violet-700",
  plate_sent: "bg-emerald-100 text-emerald-700",
};

/** v2.100: tap-tap pairing — the props a card needs for it. */
type PairProps = {
  pairing: PlateCard | null;
  onPairStart: (c: PlateCard) => void;
  onPairWith: (c: PlateCard) => void;
  // v2.109: print groups (no plate)
  grouping?: number[] | null;
  onGroupStart?: (c: PlateCard) => void;
  onGroupToggle?: (c: PlateCard) => void;
};

/** A single-product order still waiting for its final copy, not paired yet, can share a plate. */
// v2.111.2: "Sent back" by Lallan Sir is also waiting for a (new) final copy
const waitingFinal = (c: PlateCard) => c.step === "final_needed" || c.step === "sent_back";
const canPair = (c: PlateCard) => waitingFinal(c) && !c.pair && c.products === 1 && !c.no_plate;
/** v2.109: a no-plate job still waiting for its final copy can join a print group. */
const canGroup = (c: PlateCard) => !!c.no_plate && waitingFinal(c) && (!c.final_file_id || c.step === "sent_back");

/** v2.97: move to another plate designer, unpair, confirm changes were checked. */
function PlateTools({ c, board, onDone, pair }: { c: PlateCard; board: PlatesBoard; onDone: () => void; pair: PairProps }) {
  const [moving, setMoving] = useState(false);
  const [to, setTo] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr(null);
    try { await fn(); setMoving(false); onDone(); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  };
  const btn = "rounded-md px-2 py-1 text-[11px] font-medium ring-1 ring-slate-200 hover:bg-slate-50 disabled:opacity-50";
  const { pairing } = pair;
  const grouping = pair.grouping ?? null;
  const isTarget = !!pairing && pairing.order_id !== c.order_id && canPair(c);
  const isSource = pairing?.order_id === c.order_id;
  const inGroupPick = !!grouping && (grouping.includes(c.order_id) || (c.group?.members ?? []).some((m) => grouping.includes(m.id)));
  return (
    <>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {/* v2.109: no plate (direct print) and print groups */}
        {grouping && canGroup(c) && (
          <button type="button" onClick={() => pair.onGroupToggle?.(c)}
            className={cx("rounded-md px-3 py-1.5 text-xs font-semibold", inGroupPick ? "bg-teal-600 text-white" : "bg-white text-teal-700 ring-1 ring-teal-300")}>
            {inGroupPick ? "✓ In this group" : "Add to group"}
          </button>
        )}
        {c.can_mark && !pairing && !grouping && !c.no_plate && waitingFinal(c) && !c.pair && (
          <button type="button" className={cx(btn, "text-teal-700 ring-teal-200")} disabled={busy}
            onClick={() => void run(() => ordersService.plateNoPlate(c.order_id, true))}>No plate – direct print</button>
        )}
        {c.can_mark && !grouping && c.no_plate && waitingFinal(c) && !c.group && (
          <button type="button" className={btn} disabled={busy}
            onClick={() => void run(() => ordersService.plateNoPlate(c.order_id, false))}>Back to plates</button>
        )}
        {c.can_mark && !grouping && canGroup(c) && (
          <button type="button" className={cx(btn, "text-teal-700 ring-teal-200")} onClick={() => pair.onGroupStart?.(c)}>
            {c.group ? "Add jobs to group" : "Group (one print job)"}
          </button>
        )}
        {c.can_mark && !grouping && c.group && waitingFinal(c) && (
          <button type="button" className={cx(btn, "text-red-700 ring-red-200")} disabled={busy}
            onClick={() => void run(() => ordersService.plateUngroup(c.order_id))}>✕ Ungroup</button>
        )}
        {c.edited && <button type="button" className={cx(btn, "bg-red-600 text-white ring-red-600 hover:bg-red-700")} disabled={busy}
          onClick={() => void run(() => ordersService.plateEditChecked(c.order_id))}>I&apos;ve checked the changes</button>}
        {c.can_manage && isTarget && (
          <button type="button" onClick={() => pair.onPairWith(c)}
            className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700">Pair with this</button>
        )}
        {c.can_manage && !pairing && canPair(c) && (
          <button type="button" className={cx(btn, "text-indigo-700 ring-indigo-200")} onClick={() => pair.onPairStart(c)}>Pair (one plate)</button>
        )}
        {c.can_manage && !pairing && c.pair && c.step === "final_needed" && (
          <button type="button" className={cx(btn, "text-red-700 ring-red-200")} disabled={busy}
            onClick={() => void run(() => ordersService.plateUnlink(c.order_id))}>✕ Unpair</button>
        )}
        {c.can_manage && !pairing && !isSource && (
          <button type="button" className={btn} onClick={() => { setMoving(true); setTo(""); setReason(""); setErr(null); }}>Move to…</button>
        )}
      </div>
      {err && !moving && <p className="mt-1 text-[11px] text-red-700">{err}</p>}
      {moving && (
        <Modal open title={`Move ${c.order_code}${c.pair ? ` + ${c.pair.order_code}` : ""}`} onClose={() => setMoving(false)}
          footer={<><Button variant="secondary" onClick={() => setMoving(false)} disabled={busy}>Cancel</Button>
            <Button loading={busy} disabled={!to} onClick={() => void run(() => ordersService.plateMove(c.order_id, Number(to), reason))}>Move</Button></>}>
          <SelectField label="To plate designer" name="pm-to" value={to} onChange={setTo}
            options={[{ value: "", label: "Choose…" }, ...(board.plate_designers ?? []).filter((d) => d.id !== c.designer_id).map((d) => ({ value: String(d.id), label: d.name }))]} />
          <div className="mt-3"><TextAreaField label="Why?" name="pm-reason" value={reason} rows={2} maxLength={500}
            placeholder="e.g. Nitin is on leave today" onChange={(e) => setReason(e.target.value)} /></div>
          {c.pair && <p className="mt-2 text-xs text-slate-500">The paired order {c.pair.order_code} moves too.</p>}
          {err && <div className="mt-3"><Alert>{err}</Alert></div>}
        </Modal>
      )}
    </>
  );
}

function PlateCardView({ c, partner, showDesigner, onOpen, base, board, onDone, pair }: {
  c: PlateCard; partner?: PlateCard | null; showDesigner: boolean; onOpen: () => void; base: string; board?: PlatesBoard;
  onDone?: () => void; pair?: PairProps;
}) {
  const action = c.can_approve && c.step === "with_lallan" ? "Approve / Send back"
    : c.can_upload && (c.step === "final_needed" || c.step === "sent_back") ? (c.pair ? "Upload final copy (both)" : c.group ? `Upload final copy (all ${c.group.members.length})` : "Upload final copy")
    : c.can_email && c.step === "ready_to_send" ? (c.no_plate ? "Send to printer" : "Send plate e-mail") : null;
  const others = (c.group?.members ?? []).filter((m) => m.id !== c.order_id); // v2.109
  const edits = [...c.edit_changes, ...(partner?.edit_changes ?? []).map((x) => ({ ...x, label: `${partner!.order_code}: ${x.label}` }))];
  const edited = c.edited || !!partner?.edited;
  const pairing = pair?.pairing ?? null;
  const dim = !!pairing && pairing.order_id !== c.order_id && !canPair(c);
  return (
    <div className={cx("rounded-lg border bg-white p-2.5 text-sm transition-opacity",
      edited ? "border-red-400 ring-2 ring-red-200" : c.pair ? "border-indigo-300 ring-1 ring-indigo-100" : "border-slate-200",
      pairing?.order_id === c.order_id && "ring-2 ring-indigo-500", dim && "opacity-40")}>
      {edited && (
        <div className="mb-2 rounded-md bg-red-50 px-2 py-1.5 text-[11px] text-red-800">
          <b className="flex items-center gap-1"><AlertTriangle className="h-3.5 w-3.5" aria-hidden /> Order edited after design approval — check carefully before the plate proof.</b>
          <ul className="mt-0.5 list-disc pl-4">
            {edits.slice(-4).map((x, i) => <li key={i}>{x.label}: <s>{x.old ?? "—"}</s> → <b>{x.new ?? "—"}</b> <span className="text-red-600/70">({x.by})</span></li>)}
          </ul>
          {edits.length > 4 && <span>+{edits.length - 4} more — open the order</span>}
        </div>
      )}
      {c.pair && <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-indigo-700">One plate · 2 orders</div>}
      {c.group && <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-teal-700">One print job · {c.group.members.length} orders</div>}
      {c.no_plate && !c.group && <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-teal-700">No plate · direct print</div>}
      <div className="flex gap-2.5">
        {c.final_file_id && (
          <ProofThumb fileId={c.final_file_id} name={c.final_file_name} type={c.final_file_type} height={64} />
        )}
        <button type="button" onClick={onOpen} className="min-w-0 flex-1 text-left">
          <div className="flex items-center gap-1.5">
            <span className="font-mono text-[11px] font-semibold text-navy-700">{c.order_code}{c.pair ? ` + ${c.pair.order_code}` : ""}</span>
            <span className={cx("rounded px-1.5 py-0.5 text-[10px] font-semibold", STEP_TONE[c.step] ?? "bg-slate-100 text-slate-600")}>{c.step_label}</span>
          </div>
          <div className="truncate font-medium text-slate-900">{c.customer_name}</div>
          <div className="truncate text-xs text-slate-500">{c.product} × {c.quantity.toLocaleString("en-IN")} {c.unit}{c.delivery_date ? ` · deliver ${formatDate(c.delivery_date)}` : ""}</div>
          {partner ? (
            <>
              <div className="mt-1 truncate border-t border-dashed border-slate-200 pt-1 font-medium text-slate-900">{partner.customer_name}</div>
              <div className="truncate text-xs text-slate-500">{partner.product} × {partner.quantity.toLocaleString("en-IN")} {partner.unit}{partner.delivery_date ? ` · deliver ${formatDate(partner.delivery_date)}` : ""}</div>
            </>
          ) : c.pair && (
            <div className="mt-1 truncate border-t border-dashed border-slate-200 pt-1 text-xs text-slate-700">+ {c.pair.order_code} · {c.pair.customer_name}</div>
          )}
          {others.map((m) => (
            <div key={m.id} className="mt-1 truncate border-t border-dashed border-slate-200 pt-1 text-xs text-slate-700">
              + <span className="font-mono">{m.order_code}</span> · {m.customer_name} · {m.product} × {m.quantity.toLocaleString("en-IN")} {m.unit}
            </div>
          ))}
          {showDesigner && c.designer && <div className="text-[11px] text-slate-500">Designer: {c.designer}</div>}
          <div className="mt-0.5 text-[11px] font-medium text-slate-700">{c.with_whom}</div>
          {c.sent_back_reason && <div className="mt-0.5 line-clamp-2 text-[11px] text-red-700">Lallan Sir: {c.sent_back_reason}</div>}
          {(c.printer || (c.step === "in_process" || c.step === "plate_sent")) && (
            <div className="text-[11px] text-slate-500">{c.printer ? `Printer: ${c.printer}` : ""}{c.plate_sent_on ? ` · sent ${formatDate(c.plate_sent_on)}` : ""}</div>
          )}
        </button>
      </div>
      {action && !pairing && (
        <div className="mt-2 flex justify-end">
          {c.step === "ready_to_send" && c.can_email ? (
            <Link href={`${base}/plate-ready?order=${c.order_id}${c.no_plate ? "&direct=1" : ""}`} className="rounded-md bg-navy-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-navy-800">{action}</Link>
          ) : (
            <button type="button" onClick={onOpen} className="rounded-md bg-navy-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-navy-800">{action}</button>
          )}
        </div>
      )}
      {board && onDone && pair && (c.can_manage || c.can_mark || edited) && <PlateTools c={c} board={board} onDone={onDone} pair={pair} />}
    </div>
  );
}

/** v2.100: a paired couple shows as ONE card (the first order, with its partner inside). */
function withPartners(cs: PlateCard[], everyone: PlateCard[]): { c: PlateCard; partner: PlateCard | null }[] {
  const byId = new Map(everyone.map((x) => [x.order_id, x]));
  const shown = new Set(cs.map((x) => x.order_id));
  const out: { c: PlateCard; partner: PlateCard | null }[] = [];
  for (const c of cs) {
    const p = c.pair ? byId.get(c.pair.id) ?? null : null;
    if (p && shown.has(p.order_id) && p.order_id < c.order_id) continue; // shown inside its partner's card
    // v2.109: a print group shows as one card (its first order, with the others inside)
    if (c.group && c.group.lead_id !== c.order_id && shown.has(c.group.lead_id)) continue;
    out.push({ c, partner: p });
  }
  return out;
}

/** v2.90 (Boss, 25 Dec 2026): plate-stage orders after sales review (2nd payment). Designer rows, or step columns.
 * Cards open the order, where the same plate steps are done (final copy → Lallan Sir → plate e-mail). */
export function PlatesBoardPage({ mine = false }: { mine?: boolean } = {}) {
  const base = useBase();
  const { data, error, refresh } = useBoard<PlatesBoard>(mine ? boardsService.myPlates : boardsService.plates);
  const [open, setOpen] = useState<{ id: number; code: string } | null>(null);
  const [view, setView] = useState<"products" | "rows" | "steps">("products"); // v2.110: by product is the default
  const [step, setStep] = useState("");
  const [who, setWho] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    try {
      const v = localStorage.getItem("ct360.plates.view2");
      if (v === "steps" || v === "rows") setView(v);
    } catch { /* no storage */ }
  }, []);
  const pickView = (v: "products" | "rows" | "steps") => {
    setView(v);
    try { localStorage.setItem("ct360.plates.view2", v); } catch { /* no storage */ }
  };
  // v2.109: Plates | No plates (direct print)
  const [kind, setKind] = useState<"plates" | "direct">("plates");
  const ofKind = (c: PlateCard) => !!c.no_plate === (kind === "direct");
  const match = (c: PlateCard) => ofKind(c) && (!step || c.step === step) && (!who || String(c.designer_id) === who)
    && (!q.trim() || `${c.order_code} ${c.customer_name} ${c.product}`.toLowerCase().includes(q.trim().toLowerCase()));
  const everyone = (data?.designers ?? []).flatMap((d) => d.cards);
  const all = everyone.filter(match);
  const nDirect = everyone.filter((c) => c.no_plate).length;
  const kindCards = everyone.filter(ofKind);
  const [grouping, setGrouping] = useState<number[] | null>(null);
  const [groupBusy, setGroupBusy] = useState(false);
  // v2.100: tap-tap pairing
  const [pairing, setPairing] = useState<PlateCard | null>(null);
  const [pairErr, setPairErr] = useState<string | null>(null);
  const pair: PairProps = {
    pairing,
    grouping,
    onGroupStart: (c) => { setPairErr(null); setGrouping([c.order_id]); },
    onGroupToggle: (c) => setGrouping((g) => {
      const ids = g ?? [];
      const mine = [c.order_id, ...(c.group?.members ?? []).map((m) => m.id)];
      return mine.some((x) => ids.includes(x)) ? ids.filter((x) => !mine.includes(x)) : [...ids, c.order_id];
    }),
    onPairStart: (c) => { setPairErr(null); setPairing(c); },
    onPairWith: async (b) => {
      if (!pairing) return;
      try {
        await ordersService.plateLink(pairing.order_id, b.order_id);
        setPairing(null);
        refresh();
      } catch (e) {
        setPairErr(errorMessage(e));
      }
    },
  };

  return (
    <>
      <PageHeader
        title={mine ? "My Plates" : "Plates board"}
        subtitle={mine ? "Your orders in the plate stage — after sales review (2nd payment) until production. Click a card to open the order."
          : "Every order in the plate stage, per designer. Click a card to open the order and do the next step."}
        actions={<Button variant="secondary" onClick={refresh}><RefreshCw className="mr-1 h-4 w-4" aria-hidden /> Refresh</Button>}
      />
      {error && <Alert>{error}</Alert>}
      {pairing && (
        <div className="sticky top-2 z-20 mb-3 flex flex-wrap items-center gap-3 rounded-lg border border-indigo-300 bg-indigo-50 px-4 py-3 text-sm text-indigo-900 shadow">
          <span>Pairing <b>{pairing.order_code}</b> ({pairing.customer_name}) — tap <b>Pair with this</b> on the other order for the same plate.</span>
          {pairErr && <span className="font-medium text-red-700">{pairErr}</span>}
          <Button variant="secondary" onClick={() => { setPairing(null); setPairErr(null); }}>Cancel</Button>
        </div>
      )}
      {grouping && (
        <div className="sticky top-2 z-20 mb-3 flex flex-wrap items-center gap-3 rounded-lg border border-teal-300 bg-teal-50 px-4 py-3 text-sm text-teal-900 shadow">
          <span>Grouping <b>{grouping.length}</b> job(s) as one print job — tap <b>Add to group</b> on the others (one final copy, one approval, one e-mail).</span>
          {pairErr && <span className="font-medium text-red-700">{pairErr}</span>}
          <Button loading={groupBusy} disabled={grouping.length < 2} onClick={async () => {
            setGroupBusy(true);
            try { await ordersService.plateGroup(grouping); setGrouping(null); setPairErr(null); refresh(); }
            catch (e) { setPairErr(errorMessage(e)); }
            finally { setGroupBusy(false); }
          }}>Group {grouping.length} jobs</Button>
          <Button variant="secondary" onClick={() => { setGrouping(null); setPairErr(null); }}>Cancel</Button>
        </div>
      )}
      {!data ? (!error && <Spinner />) : (
        <>
          {/* v2.109: Plates | No plates (direct print) */}
          <div className="mb-3 inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm" role="tablist" aria-label="Board">
            {([["plates", `Plates (${everyone.length - nDirect})`], ["direct", `No plates – direct print (${nDirect})`]] as const).map(([k, l]) => (
              <button key={k} type="button" role="tab" aria-selected={kind === k} onClick={() => { setKind(k); setGrouping(null); setPairing(null); }}
                className={cx("rounded-md px-3 py-1.5 font-medium", kind === k ? (k === "direct" ? "bg-teal-700 text-white" : "bg-navy-900 text-white") : "text-slate-600 hover:bg-slate-50")}>{l}</button>
            ))}
          </div>
          <div className="mb-3 flex flex-wrap gap-2">
            <button type="button" onClick={() => setStep("")}
              className={cx("rounded-full px-3 py-1 text-xs font-medium ring-1", !step ? "bg-navy-900 text-white ring-navy-900" : "bg-white text-slate-700 ring-slate-200")}>
              All <b className="tabular-nums">{kindCards.length}</b>
            </button>
            {data.steps.filter((s) => kind === "plates" || s.key !== "in_process").map((s) => (
              <button key={s.key} type="button" onClick={() => setStep(step === s.key ? "" : s.key)}
                className={cx("rounded-full px-3 py-1 text-xs font-medium ring-1", step === s.key ? "bg-navy-900 text-white ring-navy-900" : "bg-white text-slate-700 ring-slate-200")}>
                {kind === "direct" && s.key === "ready_to_send" ? "Ready to send to printer" : s.label} <b className="tabular-nums">{kindCards.filter((c) => c.step === s.key).length}</b>
              </button>
            ))}
          </div>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Order no., customer, product" aria-label="Search"
              className="w-60 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            {!mine && (
              <select value={who} onChange={(e) => setWho(e.target.value)} aria-label="Designer" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                <option value="">All designers</option>
                {data.designers.map((d) => <option key={d.id} value={String(d.id)}>{d.name}</option>)}
              </select>
            )}
            <div className="ml-auto inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs" role="group" aria-label="View">
              {([["products", "By product"], ["rows", "By designer"], ["steps", "By step"]] as const).map(([v, l]) => (
                <button key={v} type="button" onClick={() => pickView(v)}
                  className={cx("rounded-md px-3 py-1.5 font-medium", view === v ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>{l}</button>
              ))}
            </div>
          </div>
          {view === "products" ? (
            // v2.110: same products together — one column per product (the Products list order, then Other)
            <div className="flex gap-3 overflow-x-auto pb-2">
              {(() => {
                const order = data.product_types ?? [];
                const types = [...order, ...Array.from(new Set(all.map((c) => c.product_type ?? "Other"))).filter((t) => !order.includes(t))];
                const cols = types.map((t) => ({ t, cs: all.filter((c) => (c.product_type ?? "Other") === t) })).filter((x) => x.cs.length);
                if (!cols.length) return <p className="px-1 py-6 text-sm text-slate-400">Nothing here.</p>;
                return cols.map(({ t, cs }) => (
                  <div key={t} className="w-72 shrink-0 rounded-xl bg-slate-50 p-2 ring-1 ring-slate-200">
                    <div className="mb-2 flex items-center gap-2 px-1">
                      <span className="font-semibold text-slate-900">{t}</span>
                      <span className="ml-auto text-sm font-bold tabular-nums text-slate-700">{cs.length}</span>
                    </div>
                    <div className="space-y-1.5">
                      {withPartners(cs, everyone).map(({ c, partner }) => <PlateCardView key={c.order_id} c={c} partner={partner} showDesigner={!mine} base={base} board={data} onDone={refresh} pair={pair} onOpen={() => setOpen({ id: c.order_id, code: c.order_code })} />)}
                    </div>
                  </div>
                ));
              })()}
            </div>
          ) : view === "rows" ? (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {data.designers.filter((d) => !who || String(d.id) === who).map((d) => {
                const cs = d.cards.filter(match);
                if (!mine && cs.length === 0 && (step || q.trim())) return null;
                return (
                  <Card key={d.id} className="flex flex-col">
                    <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-3">
                      <Factory className="h-4 w-4 text-slate-400" aria-hidden />
                      <span className="font-semibold text-slate-900">{d.name}</span>
                      <span className="ml-auto text-sm text-slate-700"><b className="text-base font-bold text-slate-900">{cs.length}</b> {cs.length === 1 ? "order" : "orders"}</span>
                    </div>
                    {cs.length === 0 ? <p className="px-4 py-4 text-sm text-slate-400">No orders in the plate stage.</p> : (
                      <div className="space-y-1.5 p-3">
                        {withPartners(cs, everyone).map(({ c, partner }) => <PlateCardView key={c.order_id} c={c} partner={partner} showDesigner={false} base={base} board={data} onDone={refresh} pair={pair} onOpen={() => setOpen({ id: c.order_id, code: c.order_code })} />)}
                      </div>
                    )}
                  </Card>
                );
              })}
            </div>
          ) : (
            <div className="flex gap-3 overflow-x-auto pb-2">
              {data.steps.filter((s) => !step || s.key === step).map((s) => {
                const cs = all.filter((c) => c.step === s.key);
                return (
                  <div key={s.key} className="w-72 shrink-0 rounded-xl bg-slate-50 p-2 ring-1 ring-slate-200">
                    <div className="mb-2 flex items-center gap-2 px-1">
                      <span className={cx("rounded px-1.5 py-0.5 text-xs font-semibold", STEP_TONE[s.key])}>{s.label}</span>
                      <span className="ml-auto text-sm font-bold tabular-nums text-slate-700">{cs.length}</span>
                    </div>
                    <div className="space-y-1.5">
                      {cs.length === 0 ? <p className="px-1 py-3 text-xs text-slate-400">Nothing here.</p>
                        : withPartners(cs, everyone).map(({ c, partner }) => <PlateCardView key={c.order_id} c={c} partner={partner} showDesigner={!mine} base={base} board={data} onDone={refresh} pair={pair} onOpen={() => setOpen({ id: c.order_id, code: c.order_code })} />)}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
      {open && (
        <Modal open size="xl" title={`Order ${open.code}`} onClose={() => { setOpen(null); refresh(); }}>
          <div className="mb-3 text-right">
            <Link href={`${base}/orders/${open.id}`} className="text-sm text-navy-700 underline">Open full page</Link>
          </div>
          <OrderDetail orderId={open.id} base={base === "/admin" ? "/admin/orders" : "/employee/orders"} />
        </Modal>
      )}
    </>
  );
}

/** v2.51: mark a design job inactive (reason required) or make it active again, from the Designers board. */
function InactiveDialog({ job, onClose, onDone }: {
  job: { id: number; customer: string; activate: boolean }; onClose: () => void; onDone: () => void;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal open title={`${job.activate ? "Make active" : "Mark inactive"} — ${job.customer}`} onClose={onClose}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!job.activate && reason.trim().length < 3} onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            if (job.activate) await ordersService.markActive(job.id, reason.trim());
            else await ordersService.markInactive(job.id, reason.trim());
            onDone();
          } catch (e) {
            setError(errorMessage(e));
            setBusy(false);
          }
        }}>{job.activate ? "Make active" : "Mark inactive"}</Button>
      </>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <TextAreaField label={job.activate ? "Remark (optional)" : "Reason *"} name="inactive-reason" value={reason}
          onChange={(e) => setReason(e.target.value)} maxLength={1000} rows={2} />
        <p className="text-sm text-slate-500">
          {job.activate ? "It goes back to the Active tab and the 5-working-day count starts again."
            : "The designer and the salesperson are told. It becomes active again by itself when a proof is uploaded or a payment is received."}
        </p>
      </div>
    </Modal>
  );
}


/** v2.22: move a design job to another designer straight from the Designers Board. */
function ReassignDialog({ meta, job, onClose, onDone }: {
  meta: OrderMeta; job: { id: number; customer: string; from: number }; onClose: () => void; onDone: () => void;
}) {
  const options = meta.designers.filter((d) => d.id !== job.from);
  const [designer, setDesigner] = useState(options[0] ? String(options[0].id) : "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal open title={`Reassign — ${job.customer}`} onClose={onClose}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!designer || reason.trim().length < 3} onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            await ordersService.changeDesigner(job.id, Number(designer), reason.trim());
            onDone();
          } catch (e) {
            setError(errorMessage(e));
            setBusy(false);
          }
        }}>Reassign</Button>
      </>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        {options.length === 0 ? <Alert tone="amber">No other designer is set up.</Alert> : (
          <SelectField label="New designer" name="new-designer" value={designer} onChange={setDesigner}
            options={options.map((d) => ({ value: String(d.id), label: d.full_name }))} />
        )}
        <TextAreaField label="Reason *" name="reassign-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} rows={2} />
        <p className="text-sm text-slate-500">Both designers are told, and the order&apos;s timeline records the change.</p>
      </div>
    </Modal>
  );
}
