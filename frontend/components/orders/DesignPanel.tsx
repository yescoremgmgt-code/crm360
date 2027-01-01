"use client";

import { AlarmClock, CheckCircle2, Download, FileUp, Lock, PhoneCall, ShieldCheck, Undo2, UserCog, XCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { DesignLightbox, ProtectedDesign } from "@/components/orders/DesignViewer";
import { Alert, Badge, Button, Card, cx, Modal, SelectField, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  ordersService,
  type DesignItem,
  type DesignOverview,
  type DesignVersion,
  type Order,
  type OrderMeta,
} from "@/services/orders";

/** Blueprint stages 3–5: customer call, designing & customer approval, salesperson review. */
export function DesignPanel({ order, meta, onOrder }: { order: Order; meta: OrderMeta | null; onOrder: (o: Order) => void }) {
  const [data, setData] = useState<DesignOverview | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    ordersService.design(order.id).then(setData).catch((e) => setError(errorMessage(e)));
  }, [order.id]);
  useEffect(load, [load, order.stage_status, order.design_rejections, order.extra_attempts_granted]);

  async function run(fn: () => Promise<Order>) {
    setError(null);
    try {
      onOrder(await fn());
      load();
    } catch (e) {
      setError(errorMessage(e));
      throw e;
    }
  }

  const relevant = ["design", "designing", "sales_review"].includes(order.stage) || (data && (data.calls.length || data.versions.length));
  if (!relevant) return null;

  return (
    <div className="space-y-5">
      {error && <Alert>{error}</Alert>}
      <CallCard order={order} data={data} run={run} meta={meta} />
      {data && (order.stage !== "design" || data.versions.length > 0 || order.can.design_update) && (
        <DesignCard order={order} data={data} run={run} />
      )}
      {order.can.send_to_review && data && <SendToReviewCard order={order} data={data} run={run} />}
      {order.can.client_change && data && <ClientChangeCard order={order} data={data} run={run} />}
      {order.can.sales_review && data && <SalesReviewCard order={order} data={data} run={run} />}
    </div>
  );
}

/** v2.113: the client approved, then asks for a change — that product goes back to design (approval again). */
function ClientChangeCard({ order, data, run }: { order: Order; data: DesignOverview; run: Run }) {
  const items = (data.items ?? []).filter((it) => it.status === "approved");
  const [pick, setPick] = useState<number | null>(null);
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!items.length) return null;
  const several = (data.items ?? []).length > 1;
  async function go() {
    if (pick == null) return;
    setBusy(true);
    setErr(null);
    try {
      const t = await ordersService.clientChange(order.id, pick, why.trim());
      if (t.id !== order.id) {
        const base = window.location.pathname.startsWith("/admin") ? "/admin" : "/employee";
        window.location.href = `${base}/orders/${t.id}`;
        return;
      }
      setPick(null);
      setWhy("");
      await run(async () => t);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="border-amber-200 p-5">
      <h2 className="mb-1 text-base font-semibold text-slate-900">Client asked for a change?</h2>
      <p className="mb-3 text-sm text-slate-600">
        The client approved the design but now wants a change. Send that product back to design — you send a new proof and
        the client approves it again.{several ? " The other products carry on; the changed product goes back as its own part." : ""}
      </p>
      <div className="flex flex-wrap gap-2">
        {items.map((it) => (
          <Button key={it.id} variant="secondary" onClick={() => { setPick(it.id); setErr(null); }}>Change: {it.label}</Button>
        ))}
      </div>
      <Modal open={pick != null} onClose={() => setPick(null)} title={`Client wants a change — ${items.find((i) => i.id === pick)?.label ?? ""}`}
        footer={<>
          <Button variant="ghost" onClick={() => setPick(null)}>Cancel</Button>
          <Button loading={busy} disabled={why.trim().length < 3} onClick={() => void go()}>Send back to design</Button>
        </>}>
        <div className="space-y-3">
          <TextAreaField label="What does the client want changed? *" name="cc-why" value={why} rows={3} maxLength={1000}
            onChange={(e) => setWhy(e.target.value)} placeholder="e.g. Change the phone number and make the logo bigger" />
          <p className="text-xs text-slate-500">The salesperson and the plate designer are told. The old approved proof stays in the history.</p>
          {err && <Alert>{err}</Alert>}
        </div>
      </Modal>
    </Card>
  );
}

/** v2.108: product-wise work — approved products go on to sales review without waiting for the others. */
function SendToReviewCard({ order, data, run }: { order: Order; data: DesignOverview; run: Run }) {
  const items = data.items ?? [];
  const approved = items.filter((it) => it.status === "approved");
  const others = items.filter((it) => it.status !== "approved");
  const [pick, setPick] = useState<number[]>(() => approved.map((it) => it.id));
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  useEffect(() => setPick(approved.map((it) => it.id)), [approved.map((it) => it.id).join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!approved.length) return null;
  const all = pick.length === items.length;
  async function go() {
    setBusy(true);
    setDone(null);
    const before = new Set((order.parts_info?.jobs ?? []).map((j) => j.order_code));
    try {
      let made = "";
      await run(async () => {
        const o = await ordersService.sendToReview(order.id, pick);
        made = (o.parts_info?.jobs ?? []).map((j) => j.order_code).find((c) => !before.has(c)) ?? "";
        return o;
      });
      setDone(made ? `Sent to the salesperson for review as ${made}.` : "Sent to the salesperson for review.");
    } catch {
      /* shown above */
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="border-emerald-200 p-5">
      <h2 className="mb-1 text-base font-semibold text-slate-900">Send approved products to sales review</h2>
      <p className="mb-3 text-sm text-slate-600">
        No need to wait for every product. The approved products you tick go on to the salesperson&apos;s review now
        {others.length ? <> as a <b>part</b> of this order (e.g. {order.order_code}-1); the others stay here in design.</> : "."}
        {" "}Each part then goes through final copy, plate and production on its own; the whole order is dispatched together.
      </p>
      <div className="mb-3 flex flex-wrap gap-2">
        {approved.map((it) => (
          <label key={it.id} className={cx("inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm",
            pick.includes(it.id) ? "border-emerald-500 bg-emerald-50 text-emerald-900" : "border-slate-300 text-slate-700")}>
            <input type="checkbox" checked={pick.includes(it.id)}
              onChange={(e) => setPick((p) => (e.target.checked ? [...p, it.id] : p.filter((x) => x !== it.id)))} />
            {it.label}
          </label>
        ))}
        {others.map((it) => (
          <span key={it.id} className="inline-flex items-center gap-1.5 rounded-full border border-dashed border-slate-300 px-3 py-1 text-sm text-slate-400">
            {it.label} · still in design
          </span>
        ))}
      </div>
      {done && <div className="mb-3"><Alert tone="green">{done}</Alert></div>}
      <div className="flex justify-end">
        <Button loading={busy} disabled={busy || !pick.length} onClick={() => void go()}>
          {all ? "Send the order to sales review" : `Send ${pick.length} product${pick.length > 1 ? "s" : ""} to sales review`}
        </Button>
      </div>
    </Card>
  );
}

type Run = (fn: () => Promise<Order>) => Promise<void>;

// ----------------------------------------------------------------------------- stage 3: call

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [active]);
  return now;
}

function CallTimer({ order }: { order: Order }) {
  const waiting = !order.first_call_at && !!order.call_due_at && order.stage === "design";
  const now = useNow(waiting);
  if (order.first_call_at) {
    const late = order.call_due_at && new Date(order.first_call_at) > new Date(order.call_due_at);
    return (
      <Badge tone={late ? "amber" : "green"}>
        First call {formatDateTime(order.first_call_at)}
        {late ? " · after the 30 minutes" : " · on time"}
      </Badge>
    );
  }
  if (!waiting || !order.call_due_at) return null;
  const ms = new Date(order.call_due_at).getTime() - now;
  const over = ms < 0;
  const abs = Math.abs(ms);
  const mm = Math.floor(abs / 60000);
  const ss = Math.floor((abs % 60000) / 1000).toString().padStart(2, "0");
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-mono text-sm font-semibold",
        over ? "bg-red-50 text-red-700" : ms < 10 * 60000 ? "bg-amber-50 text-amber-700" : "bg-sky-50 text-sky-700",
      )}
      role="timer"
    >
      <AlarmClock className="h-4 w-4" aria-hidden />
      {over ? `Overdue by ${mm}:${ss}` : `Call within ${mm}:${ss}`}
    </span>
  );
}

function CallCard({ order, data, run, meta }: { order: Order; data: DesignOverview | null; run: Run; meta: OrderMeta | null }) {
  const [outcome, setOutcome] = useState("connected");
  const [remarks, setRemarks] = useState("");
  const [calledAt, setCalledAt] = useState("");
  const [callbackAt, setCallbackAt] = useState("");
  const [busy, setBusy] = useState(false);
  const [changing, setChanging] = useState(false);

  async function submit() {
    setBusy(true);
    try {
      await run(() =>
        ordersService.logCall(order.id, {
          outcome,
          remarks: remarks.trim(),
          called_at: calledAt ? new Date(calledAt).toISOString() : null,
          callback_at: outcome === "callback_required" && callbackAt ? new Date(callbackAt).toISOString() : null,
        }),
      );
      setRemarks("");
      setCalledAt("");
      setCallbackAt("");
    } catch {
      /* shown above */
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <PhoneCall className="h-4 w-4 text-slate-400" aria-hidden /> Customer call
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <CallTimer order={order} />
          {order.can.change_designer && (
            <Button variant="ghost" onClick={() => setChanging(true)}>
              <UserCog className="h-4 w-4" aria-hidden /> Change designer
            </Button>
          )}
        </div>
      </div>
      {order.call_missed_at && !order.first_call_at && (
        <div className="mb-3">
          <Alert>The 30-minute call deadline was missed. Management has been alerted.</Alert>
        </div>
      )}
      {order.next_callback_at && order.call_status === "callback_required" && (
        <div className="mb-3">
          <Alert tone="amber">Customer asked for a call back at {formatDateTime(order.next_callback_at)}.</Alert>
        </div>
      )}

      {data && data.calls.length > 0 ? (
        <ul className="mb-3 space-y-2">
          {data.calls.map((c) => (
            <li key={c.id} className="rounded-lg bg-slate-50 px-3 py-2 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={c.outcome === "connected" ? "green" : c.outcome === "callback_required" ? "amber" : "slate"}>
                  {c.outcome_label}
                </Badge>
                <span className="text-xs text-slate-500">
                  {formatDateTime(c.called_at)} · {c.designer.full_name}
                </span>
              </div>
              {c.remarks && <p className="mt-1 text-slate-700">{c.remarks}</p>}
              {c.callback_at && <p className="text-xs text-slate-500">Call back at {formatDateTime(c.callback_at)}</p>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mb-3 text-sm text-slate-500">
          No call logged yet. Customer: <a href={`tel:${order.customer_phone}`} className="font-medium text-navy-700 underline">{order.customer_phone}</a>
        </p>
      )}

      {order.can.log_call && data && (
        <div className="space-y-3 rounded-lg border border-slate-200 p-3">
          <div className="text-sm font-medium text-slate-700">Log a call</div>
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Call result">
            {Object.entries(data.call_outcomes).map(([k, label]) => (
              <button
                key={k}
                type="button"
                role="radio"
                aria-checked={outcome === k}
                onClick={() => setOutcome(k)}
                className={cx(
                  "rounded-full px-3 py-1.5 text-sm",
                  outcome === k ? "bg-navy-900 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200",
                )}
              >
                {label}
              </button>
            ))}
          </div>
          <TextAreaField label="Remarks *" name="call-remarks" value={remarks} onChange={(e) => setRemarks(e.target.value)} maxLength={2000} rows={2} />
          <div className="grid gap-3 sm:grid-cols-2">
            <DateTimeInput label="Called at (leave empty for now)" value={calledAt} onChange={setCalledAt} past />
            {outcome === "callback_required" && (
              <DateTimeInput label="Call back at *" value={callbackAt} onChange={setCallbackAt} />
            )}
          </div>
          <div className="flex justify-end">
            <Button onClick={submit} loading={busy} disabled={remarks.trim().length < 2}>
              Save call
            </Button>
          </div>
        </div>
      )}
      {changing && meta && (
        <ChangeDesignerDialog order={order} meta={meta} onClose={() => setChanging(false)} run={run} />
      )}
    </Card>
  );
}

// v2.23: office hours only (10:00 AM – 7:00 PM), every 15 minutes, shown in 12-hour AM/PM
const OFFICE_TIMES: { value: string; label: string }[] = (() => {
  const out: { value: string; label: string }[] = [];
  for (let m = 10 * 60; m <= 19 * 60; m += 15) {
    const h = Math.floor(m / 60);
    const mm = String(m % 60).padStart(2, "0");
    const h12 = h % 12 === 0 ? 12 : h % 12;
    out.push({ value: `${String(h).padStart(2, "0")}:${mm}`, label: `${h12}:${mm} ${h < 12 ? "AM" : "PM"}` });
  }
  return out;
})();

export function DateTimeInput({ label, value, onChange, past }: { label: string; value: string; onChange: (v: string) => void; past?: boolean }) {
  const [day, time] = value ? value.split("T") : ["", ""];
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const set = (d: string, t: string) => onChange(d || t ? `${d || today}T${t || "10:00"}` : "");
  return (
    <div className="block text-sm">
      <span className="mb-1.5 block font-medium text-slate-700">{label}</span>
      <div className="flex gap-2">
        <input
          type="date"
          value={day}
          aria-label={`${label} — date`}
          max={past ? today : undefined}
          min={past ? undefined : today}
          onChange={(e) => set(e.target.value, time)}
          className="block w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
        />
        <select
          value={time ?? ""}
          aria-label={`${label} — time`}
          onChange={(e) => set(day, e.target.value)}
          className="block w-32 shrink-0 rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm"
        >
          <option value="">Time…</option>
          {OFFICE_TIMES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
        </select>
      </div>
      {value && (
        <button type="button" onClick={() => onChange("")} className="mt-1 text-xs text-slate-500 underline">Clear</button>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- stage 4: designing

const STEP_ORDER = ["matter_received", "template_selected", "sent_for_approval", "approved"];

function DesignCard({ order, data, run }: { order: Order; data: DesignOverview; run: Run }) {
  const [busy, setBusy] = useState("");
  const items = data.items ?? [];
  const multi = items.length > 1; // v2.28: designs per product
  const approved = data.versions.find((v) => v.result === "approved");
  const pending = data.versions.find((v) => v.result === "pending");
  const pendings = data.versions.filter((v) => v.result === "pending");
  const labels = versionLabels(data);
  const reached = approved
    ? 3
    : pending
      ? 2
      : data.versions.length > 0
        ? 1
        : Math.max(0, STEP_ORDER.indexOf(order.stage_status));
  const pendingRequests = data.permissions.filter((p) => p.status === "pending");
  const blockedItems = items.filter((it) => it.blocked);
  const blocked = !multi && order.stage === "designing" && !pending && !data.sends_allowed;

  async function step(status: "matter_received" | "template_selected") {
    setBusy(status);
    try {
      await run(() => ordersService.designStatus(order.id, status));
    } catch {
      /* shown above */
    } finally {
      setBusy("");
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-slate-900">Design & customer approval</h2>
        {multi ? (
          <span className="text-sm text-slate-600">
            <b className="text-slate-900">{items.filter((i) => i.status === "approved").length} of {items.length}</b> products approved
          </span>
        ) : <RejectionMeter data={data} />}
      </div>

      {multi && (
        <div className="mb-4 grid gap-2 sm:grid-cols-2">
          {items.map((it) => <ItemCard key={it.id} item={it} free={data.free_rejections} />)}
        </div>
      )}

      <ol className="mb-4 flex flex-wrap gap-2 text-xs">
        {["Matter received", "Template selected", "Sent for approval", "Customer approved"].map((label, i) => (
          <li
            key={label}
            className={cx(
              "rounded-full px-2.5 py-1 font-medium",
              order.stage !== "design" && i <= reached ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500",
            )}
          >
            {label}
          </li>
        ))}
      </ol>

      {order.can.design_update && (
        <div className="mb-4 flex flex-wrap gap-2">
          <Button variant="secondary" loading={busy === "matter_received"} onClick={() => step("matter_received")}>
            Mark matter received
          </Button>
          <Button variant="secondary" loading={busy === "template_selected"} onClick={() => step("template_selected")}>
            Mark template selected
          </Button>
        </div>
      )}

      {blocked && (
        <div className="mb-4">
          <Alert tone="amber">
            <span className="flex items-start gap-2">
              <Lock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>
                The customer has rejected {data.rejections} versions. Another version can only be sent after Lallan Sir
                grants permission.
              </span>
            </span>
          </Alert>
        </div>
      )}
      {pendingRequests.map((p) => <PermissionBox key={p.id} order={order} request={p} run={run} />)}
      {order.can.request_permission && (
        <RequestPermission order={order} run={run}
          items={multi ? blockedItems.filter((it) => !it.permission_request_id) : []}
          hidden={!multi && pendingRequests.length > 0} />
      )}

      {data.versions.length > 0 && (
        <ul className="mb-4 space-y-2">
          {[...data.versions].reverse().map((v) => (
            <VersionRow key={v.id} v={v} order={order} lockedId={multi ? null : order.approved_version_id} label={multi ? labels[v.id] : undefined}
              locked={multi && items.some((it) => it.approved_version_id === v.id)} run={run} />
          ))}
        </ul>
      )}

      {order.can.record_response && pendings.map((v) => (
        <ResponseForm key={v.id} order={order} version={v} run={run} label={multi ? labels[v.id] : undefined} />
      ))}
      {order.can.send_version && <SendVersion order={order} data={data} run={run} />}

      {data.permissions.some((p) => p.status !== "pending") && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-slate-600">Permission history</summary>
          <ul className="mt-2 space-y-1.5">
            {data.permissions.filter((p) => p.status !== "pending").map((p) => (
              <li key={p.id} className="text-slate-700">
                <Badge tone={p.status === "granted" ? "green" : "red"}>{p.status === "granted" ? "Granted" : "Refused"}</Badge>{" "}
                after {p.rejections_at_request} rejections — asked by {p.requested_by.full_name}: “{p.reason}”
                {p.decided_by && <> · {p.decided_by.full_name}, {formatDateTime(p.decided_at)}</>}
                {p.decision_remarks && <> · “{p.decision_remarks}”</>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}

function RejectionMeter({ data }: { data: DesignOverview }) {
  const extra = data.extra_granted;
  return (
    <span className="text-sm text-slate-600" title="Customer rejections never reset">
      Customer rejections:{" "}
      <b className={data.rejections >= data.free_rejections ? "text-red-700" : "text-slate-900"}>{data.rejections}</b> of{" "}
      {data.free_rejections} allowed
      {extra > 0 && <> · {extra} extra granted ({data.extra_used} used)</>}
    </span>
  );
}

/** v2.28: "File cover v2", "Letterhead v1 + Envelope v1" — proofs numbered per product */
function versionLabels(data: DesignOverview): Record<number, string> {
  const items = data.items ?? [];
  const count: Record<number, number> = {};
  const out: Record<number, string> = {};
  for (const v of [...data.versions].sort((a, b) => a.version_no - b.version_no)) {
    const ids = v.item_ids && v.item_ids.length ? v.item_ids : items.map((i) => i.id);
    out[v.id] = ids.map((id) => {
      count[id] = (count[id] ?? 0) + 1;
      const it = items.find((i) => i.id === id);
      return `${it ? it.label : "Product"} v${count[id]}`;
    }).join(" + ") || `Version ${v.version_no}`;
  }
  return out;
}

const ITEM_STATUS: Record<DesignItem["status"], { label: string; tone: "slate" | "amber" | "red" | "green" }> = {
  not_started: { label: "Not started", tone: "slate" },
  pending: { label: "With the customer", tone: "amber" },
  changes: { label: "Changes asked", tone: "red" },
  approved: { label: "Approved", tone: "green" },
};

function ItemCard({ item, free }: { item: DesignItem; free: number }) {
  const st = ITEM_STATUS[item.status];
  return (
    <div className={cx("rounded-lg border px-3 py-2 text-sm",
      item.status === "approved" ? "border-emerald-200 bg-emerald-50/50" : item.blocked ? "border-red-200 bg-red-50/40" : "border-slate-200")}>
      <div className="flex items-center justify-between gap-2">
        <span className="truncate font-medium text-slate-900" title={item.label}>{item.label}</span>
        <Badge tone={st.tone}>{st.label}</Badge>
      </div>
      <div className="mt-0.5 text-xs text-slate-500">
        Rejections <b className={item.rejections >= free ? "text-red-700" : "text-slate-700"}>{item.rejections}</b> of {free} free
        {item.extra_granted > 0 && <> · {item.extra_granted} extra granted ({item.extra_used} used)</>}
        {item.blocked && <span className="ml-1 font-medium text-red-700">· needs Lallan Sir&apos;s permission</span>}
      </div>
    </div>
  );
}

function VersionRow({ v, order, lockedId, label, locked, run }: { v: DesignVersion; order: Order; lockedId: number | null; label?: string; locked?: boolean; run?: Run }) {
  const tone = v.result === "approved" ? "green" : v.result === "rejected" ? "red" : "amber";
  const isLocked = locked || v.id === lockedId;
  const files = v.files?.length ? v.files : [v.file]; // v2.36
  const addRef = useRef<HTMLInputElement>(null);
  const [adding, setAdding] = useState(false);
  const canAdd = !!run && v.result === "pending" && order.can.design_update && files.length < 10;
  return (
    <li className={cx("rounded-lg border px-3 py-2.5 text-sm", isLocked ? "border-emerald-300 bg-emerald-50/50" : "border-slate-200")}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-slate-900">{label ?? `Version ${v.version_no}`}</span>
        <Badge tone={tone}>{v.result === "pending" ? "Waiting for customer" : v.result === "approved" ? "Customer approved" : "Rejected"}</Badge>
        {isLocked && (
          <Badge tone="green">
            <Lock className="mr-1 inline h-3 w-3" aria-hidden />
            Locked for production
          </Badge>
        )}
        {v.used_permission && <Badge tone="navy">Sent with Lallan Sir&apos;s permission</Badge>}
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 text-xs text-slate-500">
        <span>Sent {formatDateTime(v.sent_at)} by {v.sent_by.full_name} via {v.channel_label}
          {files.length > 1 && <> · {files.length} files</>}</span>
      </div>
      <ul className="mt-1 space-y-0.5 text-xs">
        {files.map((f, i) => (
          <li key={f.id} className="flex flex-wrap items-center gap-x-3">
            {files.length > 1 && <span className="text-slate-400">{i + 1}.</span>}
            <DesignLink order={order} versionId={v.id} fileId={f.id} name={f.original_filename} contentType={f.content_type} />
          </li>
        ))}
      </ul>
      {canAdd && (
        <div className="mt-1">
          <input ref={addRef} type="file" multiple className="hidden" onChange={async (e) => {
            const picked = Array.from<File>(e.target.files ?? []);
            e.target.value = "";
            if (!picked.length || !run) return;
            setAdding(true);
            try { await run(() => ordersService.addVersionFiles(order.id, v.id, picked)); } catch { /* shown above */ } finally { setAdding(false); }
          }} />
          <button type="button" disabled={adding} onClick={() => addRef.current?.click()} className="text-xs font-medium text-navy-700 hover:underline disabled:opacity-50">
            {adding ? "Adding…" : "+ Add a forgotten file to this proof"}
          </button>
        </div>
      )}
      {v.note && <p className="mt-1 text-slate-700">{v.note}</p>}
      {v.result !== "pending" && (
        <p className="mt-1 text-slate-700">
          {v.feedback ? <>“{v.feedback}”</> : null}
          <span className="text-xs text-slate-500">
            {" "}
            — {v.result_by?.full_name}, {formatDateTime(v.result_at)}
          </span>
          {v.proof_file && (
            <a href={ordersService.fileUrl(v.proof_file.id)} className="ml-2 text-xs font-medium text-navy-700 hover:underline">
              Proof: {v.proof_file.original_filename}
            </a>
          )}
        </p>
      )}
    </li>
  );
}

function SendVersion({ order, data, run }: { order: Order; data: DesignOverview; run: Run }) {
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]); // v2.36: several files in one proof
  const [note, setNote] = useState("");
  const [channel, setChannel] = useState("whatsapp");
  const [busy, setBusy] = useState(false);
  const items = data.items ?? [];
  const multi = items.length > 1;
  const open = items.filter((it) => it.sendable);
  const [pick, setPick] = useState<number[]>(() => (open[0] ? [open[0].id] : []));
  const chosen = items.filter((it) => pick.includes(it.id));
  const usesGrant = multi ? chosen.some((it) => it.rejections >= data.free_rejections) : data.rejections >= data.free_rejections;

  async function submit() {
    if (!files.length || (multi && pick.length === 0)) return;
    setBusy(true);
    try {
      await run(() => ordersService.sendVersion(order.id, files, note, channel, multi ? pick : []));
      setPick([]);
      setFiles([]);
      setNote("");
      if (input.current) input.current.value = "";
    } catch {
      /* shown above */
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3 rounded-lg border border-slate-200 p-3">
      <div className="text-sm font-medium text-slate-700">
        {multi ? "Send a proof for customer approval" : `Send version ${data.versions.length + 1} for customer approval`}
        {usesGrant && <span className="ml-2 text-xs font-normal text-navy-700">(uses Lallan Sir&apos;s permission)</span>}
      </div>
      {multi && (
        <div>
          <p className="mb-1 text-xs font-medium text-slate-600">This proof is for (tick more than one if one file covers several products):</p>
          <div className="flex flex-wrap gap-2">
            {items.map((it) => {
              const can = it.sendable;
              const on = pick.includes(it.id);
              return (
                <label key={it.id} title={can ? "" : ITEM_STATUS[it.status].label}
                  className={cx("inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm",
                    !can ? "cursor-not-allowed border-slate-200 text-slate-400" : on ? "border-navy-600 bg-navy-50 text-navy-900" : "border-slate-300 text-slate-700")}>
                  <input type="checkbox" disabled={!can} checked={on}
                    onChange={(e) => setPick((p) => (e.target.checked ? [...p, it.id] : p.filter((x) => x !== it.id)))} />
                  {it.label}
                  {!can && <span className="text-[11px]">({ITEM_STATUS[it.status].label.toLowerCase()}{it.blocked ? ", blocked" : ""})</span>}
                </label>
              );
            })}
          </div>
        </div>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <input ref={input} type="file" multiple className="hidden"
          onChange={(e) => { const add = Array.from<File>(e.target.files ?? []); setFiles((f) => [...f, ...add].slice(0, 10)); e.target.value = ""; }} />
        <Button variant="secondary" onClick={() => input.current?.click()}>
          <FileUp className="h-4 w-4" aria-hidden /> {files.length ? "Add more files" : "Choose design file(s)"}
        </Button>
        {files.length > 0 && (
          <ul className="w-full space-y-1 text-xs text-slate-700">
            {files.map((f, i) => (
              <li key={`${f.name}-${i}`} className="flex items-center gap-2">
                <span className="text-slate-400">{i + 1}.</span>
                <span className="min-w-0 flex-1 truncate">{f.name}</span>
                <button type="button" onClick={() => setFiles((x) => x.filter((_, j) => j !== i))} className="text-red-600 hover:underline">Remove</button>
              </li>
            ))}
            <li className="text-slate-500">All these files go to the customer as one proof (one attempt). Up to 10.</li>
          </ul>
        )}
        <div className="w-48">
          <SelectField
            label="Shared by"
            name="channel"
            value={channel}
            onChange={setChannel}
            options={Object.entries(data.channels).map(([value, label]) => ({ value, label }))}
          />
        </div>
      </div>
      <TextAreaField label="Note (optional)" name="version-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} rows={2} />
      <div className="flex justify-end">
        <Button onClick={submit} loading={busy} disabled={!files.length || (multi && pick.length === 0)}>
          Mark as sent to customer
        </Button>
      </div>
    </div>
  );
}

function ResponseForm({ order, version, run, label }: { order: Order; version: DesignVersion; run: Run; label?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [answer, setAnswer] = useState<"" | "approved" | "rejected">("");
  const [feedback, setFeedback] = useState("");
  const [proof, setProof] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (!answer) return;
    setBusy(true);
    try {
      await run(() => ordersService.customerResponse(order.id, version.id, answer === "approved", feedback.trim(), proof));
      setAnswer("");
      setFeedback("");
      setProof(null);
    } catch {
      /* shown above */
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mb-4 space-y-3 rounded-lg border border-amber-200 bg-amber-50/40 p-3">
      <div className="text-sm font-medium text-slate-800">Customer&apos;s answer to {label ?? `version ${version.version_no}`}</div>
      <div className="flex flex-wrap gap-2">
        <Button variant={answer === "approved" ? "primary" : "secondary"} onClick={() => setAnswer("approved")}>
          <CheckCircle2 className="h-4 w-4" aria-hidden /> Customer approved
        </Button>
        <Button variant={answer === "rejected" ? "danger" : "secondary"} onClick={() => setAnswer("rejected")}>
          <XCircle className="h-4 w-4" aria-hidden /> Customer rejected
        </Button>
      </div>
      {answer && (
        <>
          <TextAreaField
            label={answer === "rejected" ? "What does the customer want changed? *" : "Customer's words (optional)"}
            name="feedback"
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            maxLength={2000}
            rows={2}
          />
          <div className="flex flex-wrap items-center gap-2">
            <input ref={input} type="file" className="hidden" onChange={(e) => setProof(e.target.files?.[0] ?? null)} />
            <Button variant="secondary" onClick={() => input.current?.click()}>
              <FileUp className="h-4 w-4" aria-hidden /> {proof ? proof.name : "Attach proof (WhatsApp screenshot)"}
            </Button>
            <span className="text-xs text-slate-500">Optional but recommended.</span>
          </div>
          {answer === "approved" && (
            <p className="text-xs text-slate-600">
              {label ? "This proof will be locked for these products. When every product is approved, the order goes to the salesperson for review."
                : "This version will be locked as the production reference and sent to the salesperson for review."}
            </p>
          )}
          <div className="flex justify-end">
            <Button onClick={submit} loading={busy} disabled={answer === "rejected" && feedback.trim().length < 2}>
              Save customer&apos;s answer
            </Button>
          </div>
        </>
      )}
    </div>
  );
}

function RequestPermission({ order, run, items, hidden }: { order: Order; run: Run; items: DesignItem[]; hidden?: boolean }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [itemId, setItemId] = useState(items[0] ? String(items[0].id) : "");
  if (hidden || (items.length === 0 && (order.items?.length ?? 1) > 1)) return null;
  return (
    <div className="mb-4 space-y-2 rounded-lg border border-slate-200 p-3">
      {items.length > 0 && (
        <SelectField label="Product that needs another proof" name="perm-item" value={itemId} onChange={setItemId}
          options={items.map((it) => ({ value: String(it.id), label: `${it.label} — ${it.rejections} rejections` }))} />
      )}
      <TextAreaField
        label="Ask Lallan Sir for permission to send another version *"
        name="permission-reason"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        maxLength={2000}
        rows={2}
        placeholder="Why is another version needed?"
      />
      <div className="flex justify-end">
        <Button
          loading={busy}
          disabled={reason.trim().length < 5}
          onClick={async () => {
            setBusy(true);
            try {
              await run(() => ordersService.requestPermission(order.id, reason.trim(), itemId ? Number(itemId) : null));
              setReason("");
            } catch {
              /* shown above */
            } finally {
              setBusy(false);
            }
          }}
        >
          Send request
        </Button>
      </div>
    </div>
  );
}

function PermissionBox({ order, request, run }: { order: Order; request: DesignOverview["permissions"][number]; run: Run }) {
  const [remarks, setRemarks] = useState("");
  const [busy, setBusy] = useState<"" | "grant" | "deny">("");

  async function decide(grant: boolean) {
    setBusy(grant ? "grant" : "deny");
    try {
      await run(() => ordersService.decidePermission(order.id, request.id, grant, remarks.trim()));
    } catch {
      /* shown above */
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="mb-4 rounded-lg border border-navy-200 bg-navy-50 p-3 text-sm text-navy-900">
      <div className="flex items-center gap-2 font-semibold">
        <ShieldCheck className="h-4 w-4" aria-hidden /> Waiting for Lallan Sir&apos;s permission
      </div>
      <p className="mt-1">
        {request.requested_by.full_name}, {formatDateTime(request.requested_at)}: “{request.reason}”
      </p>
      {order.can.decide_permission && (
        <div className="mt-3 space-y-2">
          <TextAreaField label="Remarks (required to refuse)" name="decision" value={remarks} onChange={(e) => setRemarks(e.target.value)} maxLength={2000} rows={2} />
          <div className="flex justify-end gap-2">
            <Button variant="secondary" loading={busy === "deny"} disabled={!!busy || remarks.trim().length < 2} onClick={() => decide(false)}>
              Refuse
            </Button>
            <Button loading={busy === "grant"} disabled={!!busy} onClick={() => decide(true)}>
              Allow one more version
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- stage 5: sales review

function SalesReviewCard({ order, data, run }: { order: Order; data: DesignOverview; run: Run }) {
  const [remarks, setRemarks] = useState("");
  const [mode, setMode] = useState<"" | "return">("");
  const [busy, setBusy] = useState(false);
  const approved = data.versions.find((v) => v.id === order.approved_version_id);
  const items = data.items ?? [];
  const multi = items.length > 1;
  const designs = order.approved_designs ?? [];
  const [back, setBack] = useState<number[]>([]);

  async function go(fn: () => Promise<Order>) {
    setBusy(true);
    try {
      await run(fn);
      setRemarks("");
      setMode("");
    } catch {
      /* shown above */
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="border-emerald-200 p-5">
      <h2 className="mb-1 text-base font-semibold text-slate-900">Your review</h2>
      <p className="mb-3 text-sm text-slate-600">
        The customer approved{" "}
        {approved ? (
          <>version {approved.version_no}</>
        ) : (
          "the design"
        )}
        . Check it against the order details, then approve it for plate.
      </p>
      {multi && designs.length > 0 ? (
        <div className="mb-3 space-y-3">
          {designs.map((d) => {
            const v = data.versions.find((x) => x.id === d.version_id);
            const fs = v?.files?.length ? v.files : v ? [v.file] : [];
            return (
              <div key={d.version_id}>
                <div className="mb-1 text-xs font-semibold text-slate-600">{d.label}{fs.length > 1 ? ` · ${fs.length} files` : ""}</div>
                <div className="space-y-2">
                  {(fs.length ? fs : [null]).map((f, i) => (
                    <ProtectedDesign key={f?.id ?? i} orderId={order.id} versionId={d.version_id} fileId={f?.id} orderCode={order.order_code}
                      isPdf={f?.content_type === "application/pdf"} maxHeight={360} />
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      ) : approved && (
        <div className="mb-3 space-y-2">
          {(approved.files?.length ? approved.files : [approved.file]).map((f) => (
            <ProtectedDesign key={f.id} orderId={order.id} versionId={approved.id} fileId={f.id} orderCode={order.order_code}
              isPdf={f.content_type === "application/pdf"} maxHeight={420} />
          ))}
        </div>
      )}
      {mode === "return" && multi && (
        <div className="mb-3">
          <p className="mb-1 text-sm font-medium text-slate-700">Which product(s) need correcting?</p>
          <div className="flex flex-wrap gap-2">
            {items.map((it) => (
              <label key={it.id} className={cx("inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm",
                back.includes(it.id) ? "border-red-400 bg-red-50 text-red-800" : "border-slate-300 text-slate-700")}>
                <input type="checkbox" checked={back.includes(it.id)}
                  onChange={(e) => setBack((b) => (e.target.checked ? [...b, it.id] : b.filter((x) => x !== it.id)))} />
                {it.label}
              </label>
            ))}
          </div>
          <p className="mt-1 text-xs text-slate-500">Only the ticked products go back to the designer; the others stay approved.</p>
        </div>
      )}
      <TextAreaField
        label={mode === "return" ? "What needs correcting? *" : "Remarks (optional)"}
        name="sales-review"
        value={remarks}
        onChange={(e) => setRemarks(e.target.value)}
        maxLength={2000}
        rows={2}
      />
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        {mode === "return" ? (
          <>
            <Button variant="ghost" onClick={() => setMode("")}>Back</Button>
            <Button variant="danger" loading={busy} disabled={remarks.trim().length < 5 || (multi && back.length === 0)}
              onClick={() => go(() => ordersService.salesReturn(order.id, remarks.trim(), multi ? back : []))}>
              Send back to designer
            </Button>
          </>
        ) : (
          <>
            <Button variant="secondary" onClick={() => setMode("return")}>
              <Undo2 className="h-4 w-4" aria-hidden /> Design doesn&apos;t match
            </Button>
            <Button loading={busy} onClick={() => go(() => ordersService.salesApprove(order.id, remarks.trim()))}>
              <CheckCircle2 className="h-4 w-4" aria-hidden /> Approve for plate
            </Button>
          </>
        )}
      </div>
    </Card>
  );
}

function ChangeDesignerDialog({ order, meta, onClose, run }: { order: Order; meta: OrderMeta; onClose: () => void; run: Run }) {
  const options = meta.designers.filter((d) => d.id !== order.designer?.id);
  const [designer, setDesigner] = useState(options[0] ? String(options[0].id) : "");
  const [reason, setReason] = useState("");
  const [assignedAt, setAssignedAt] = useState(""); // v2.34.4: optional back-date
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title="Change designer"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            loading={busy}
            disabled={!designer || reason.trim().length < 3}
            onClick={async () => {
              setBusy(true);
              try {
                await run(() => ordersService.changeDesigner(order.id, Number(designer), reason.trim(),
                  assignedAt ? new Date(assignedAt).toISOString() : null));
                onClose();
              } catch {
                setBusy(false);
              }
            }}
          >
            Change
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {options.length === 0 ? (
          <Alert tone="amber">No other designer is set up.</Alert>
        ) : (
          <SelectField label="New designer" name="new-designer" value={designer} onChange={setDesigner} options={options.map((d) => ({ value: String(d.id), label: d.full_name }))} />
        )}
        <TextAreaField label="Reason *" name="change-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} rows={2} />
        <DateTimeInput label="Assigned on (leave empty for now)" value={assignedAt} onChange={setAssignedAt} past />
        <p className="-mt-2 text-xs text-slate-500">For an old job, choose the real day — it can go back to the order date.</p>
        {!order.first_call_at && <p className="text-sm text-slate-500">No call was made yet, so the new designer gets a fresh 30 minutes.</p>}
      </div>
    </Modal>
  );
}


/** View the design (everyone who can open the order); download only for the people who work on it. */
function DesignLink({ order, versionId, fileId, name, contentType }: { order: Order; versionId: number; fileId: number; name: string; contentType: string }) {
  const [open, setOpen] = useState(false);
  const viewable = contentType.startsWith("image/") || contentType === "application/pdf";
  return (
    <>
      {viewable && (
        <button type="button" onClick={() => setOpen(true)} className="inline-flex items-center gap-1 font-medium text-navy-700 hover:underline">
          View design
        </button>
      )}
      {order.can.download_design ? (
        <a href={ordersService.fileUrl(fileId)} className="inline-flex items-center gap-1 font-medium text-navy-700 hover:underline">
          <Download className="h-3.5 w-3.5" aria-hidden /> {name}
        </a>
      ) : (
        <span className="text-slate-400">{name} (view only)</span>
      )}
      <DesignLightbox open={open} onClose={() => setOpen(false)} orderId={order.id} versionId={versionId} fileId={fileId} orderCode={order.order_code}
        isPdf={contentType === "application/pdf"} title={name} />
    </>
  );
}
