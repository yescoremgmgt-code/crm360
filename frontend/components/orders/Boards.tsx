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
import { boardsService, type DesignersBoard, type VendorsBoard } from "@/services/boards";
import { ordersService, type OrderMeta } from "@/services/orders";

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
    const t = setInterval(refresh, 120_000);
    return () => clearInterval(t);
  }, [refresh]);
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
                  <p className="px-4 py-4 text-sm text-slate-400">{tab === "active" ? "No active design jobs." : tab === "approved" ? "No approved designs waiting for sales review or plate." : "No inactive clients."}</p>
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
