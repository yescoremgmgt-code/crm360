"use client";

import { CheckCircle2, ClipboardCheck, Package, ShieldCheck, Truck, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, cx, Field, Modal, SelectField, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import {
  DELIVERY_CHARGES,
  ordersService,
  vendorsService,
  type DispatchUpdate,
  type Freight,
  type FulfilmentOverview,
  type Order,
  type PackagingUpdate,
  type Vendor,
} from "@/services/orders";

const STAGES = ["packaging", "dispatch", "completed"];

const num = (v: string): number | null => (v.trim() === "" ? null : Math.max(0, Math.floor(Number(v))));
const str = (v: number | null | undefined): string => (v === null || v === undefined ? "" : String(v));

/** Blueprint stages 11–12: packaging & bill matching, the dispatch approval gate, dispatch and delivery. */
export function FulfilmentPanel({ order, onOrder }: { order: Order; onOrder: (o: Order) => void }) {
  const [data, setData] = useState<FulfilmentOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const relevant = STAGES.includes(order.stage);

  const load = useCallback(() => {
    if (!relevant) return;
    ordersService.fulfilment(order.id).then(setData).catch((e) => setError(errorMessage(e)));
  }, [order.id, relevant]);
  useEffect(load, [load, order.stage, order.stage_status]);

  if (!relevant) return null;

  async function saved(next: FulfilmentOverview) {
    setData(next);
    try {
      onOrder(await ordersService.get(order.id));
    } catch {
      /* panel already shows the latest data */
    }
  }

  return (
    <div className="space-y-5">
      {error && <Alert>{error}</Alert>}
      {order.stage === "completed" && data?.dispatch.delivered_at && (
        <Alert tone="green">
          <b>Order Completed.</b> Delivered on {formatDate(data.dispatch.delivered_on)} — received by {data.dispatch.received_by}.
        </Alert>
      )}
      {data && <PackagingCard order={order} data={data} onSaved={saved} />}
      {data && <ApprovalCard order={order} data={data} onSaved={saved} />}
      {data && (order.stage !== "packaging" || data.dispatch.status) && <DispatchCard order={order} data={data} onSaved={saved} />}
      {data && order.order_type !== "digital" && (data.dispatch.freight?.amount != null || (data.dispatch.can_freight && !order.can.dispatch)) && (
        <FreightCard order={order} data={data} onSaved={saved} />
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- packaging

function PackagingCard({ order, data, onSaved }: { order: Order; data: FulfilmentOverview; onSaved: (d: FulfilmentOverview) => void }) {
  const p = data.packaging;
  const [f, setF] = useState(() => fromPackaging(data));
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setF(fromPackaging(data)), [data]);
  const can = order.can.packaging;
  const idx = data.packaging_statuses.findIndex((s) => s.key === p.status);
  const packed = num(f.packed_quantity);
  const billed = num(f.billed_quantity); // v2.16: kept as it was saved; no longer entered or matched here

  async function save(status?: string) {
    setBusy(status ?? "save");
    setError(null);
    const body: PackagingUpdate = {
      packed_quantity: packed,
      shortage_quantity: num(f.shortage_quantity),
      excess_quantity: num(f.excess_quantity),
      damaged_quantity: num(f.damaged_quantity),
      packages_count: num(f.packages_count),
      spec_check_ok: f.spec_check_ok,
      condition_ok: f.condition_ok,
      bill_number: f.bill_number.trim() || null,
      bill_date: f.bill_date || null,
      billed_quantity: billed,
      packaging_remarks: f.remarks.trim() || null,
    };
    if (status) body.status = status;
    try {
      onSaved(await ordersService.updatePackaging(order.id, body));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <Package className="h-4 w-4 text-slate-400" aria-hidden /> Packaging
        </h2>
        <Badge tone={p.status === "completed" ? "green" : p.status === "pending" ? "amber" : "blue"}>{p.status_label}</Badge>
      </div>

      <ol className="mb-4 flex flex-wrap gap-1.5 text-xs">
        {data.packaging_statuses.map((s, i) => (
          <li key={s.key} className={cx("rounded-full px-2.5 py-1", i <= idx ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-500")}>
            {s.label}
          </li>
        ))}
      </ol>

      <dl className="mb-4 grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-3">
        <Item k="Ordered" v={`${data.order_quantity} ${data.unit}`} />
        {data.expected_quantity !== null && <Item k="From production" v={`${data.expected_quantity}`} />}
        {p.packed_quantity !== null && <Item k="Packed" v={`${p.packed_quantity}`} />}
        {p.quantity_verified_at && <Item k="Quantity verified" v={`${formatDateTime(p.quantity_verified_at)}${p.quantity_verified_by ? ` · ${p.quantity_verified_by.full_name}` : ""}`} />}
        {p.completed_at && <Item k="Packaging completed" v={formatDateTime(p.completed_at)} />}
        {p.by && <Item k="Updated by" v={p.by.full_name} />}
      </dl>

      {error && <div className="mb-3"><Alert>{error}</Alert></div>}

      {can ? (
        <div className="space-y-4 rounded-lg border border-slate-200 p-3">
          <fieldset>
            <legend className="mb-2 text-sm font-semibold text-slate-800">Quantity check</legend>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Packed quantity" name="packed" type="number" min={0} inputMode="numeric" value={f.packed_quantity} onChange={(e) => setF({ ...f, packed_quantity: e.target.value })} />
              <Field label="Packages / cartons" name="packages" type="number" min={0} inputMode="numeric" value={f.packages_count} onChange={(e) => setF({ ...f, packages_count: e.target.value })} />
              <Field label="Shortage" name="shortage" type="number" min={0} inputMode="numeric" value={f.shortage_quantity} onChange={(e) => setF({ ...f, shortage_quantity: e.target.value })} />
              <Field label="Excess" name="excess" type="number" min={0} inputMode="numeric" value={f.excess_quantity} onChange={(e) => setF({ ...f, excess_quantity: e.target.value })} />
              <Field label="Damaged" name="damaged" type="number" min={0} inputMode="numeric" value={f.damaged_quantity} onChange={(e) => setF({ ...f, damaged_quantity: e.target.value })} />
            </div>
          </fieldset>
          <div className="flex flex-col gap-2 text-sm text-slate-800 sm:flex-row sm:gap-6">
            <label className="flex items-center gap-2">
              <input type="checkbox" className="h-4 w-4" checked={!!f.spec_check_ok} onChange={(e) => setF({ ...f, spec_check_ok: e.target.checked })} />
              Specifications checked (size, paper, printing, finishing)
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" className="h-4 w-4" checked={!!f.condition_ok} onChange={(e) => setF({ ...f, condition_ok: e.target.checked })} />
              Packaging condition OK
            </label>
          </div>
          <p className="text-xs text-slate-500">
            The bill is a separate record: it is made from the order (Make bill) after full payment and is not needed here.
          </p>
          <TextAreaField label="Remarks" name="pack-remarks" value={f.remarks} rows={2} maxLength={2000} onChange={(e) => setF({ ...f, remarks: e.target.value })} />
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" loading={busy === "save"} disabled={!!busy} onClick={() => save()}>
              Save
            </Button>
            {data.packaging_statuses.slice(Math.max(idx, 0) + 1).map((s) => (
              <Button
                key={s.key}
                variant={s.key === "completed" ? "primary" : "secondary"}
                loading={busy === s.key}
                disabled={!!busy}
                onClick={() => save(s.key)}
              >
                {s.key === "completed" ? "Mark packaging completed" : `Move to ${s.label.toLowerCase()}`}
              </Button>
            ))}
          </div>
        </div>
      ) : (
        order.stage === "packaging" && p.status !== "completed" && (
          <p className="text-sm text-slate-500">Waiting for the Packaging In-charge to pack, verify quantity and match the bill.</p>
        )
      )}
    </Card>
  );
}

function fromPackaging(d: FulfilmentOverview) {
  const p = d.packaging;
  return {
    packed_quantity: str(p.packed_quantity ?? d.expected_quantity),
    shortage_quantity: str(p.shortage_quantity),
    excess_quantity: str(p.excess_quantity),
    damaged_quantity: str(p.damaged_quantity),
    packages_count: str(p.packages_count),
    spec_check_ok: p.spec_check_ok ?? false,
    condition_ok: p.condition_ok ?? false,
    bill_number: p.bill_number ?? "",
    bill_date: p.bill_date ?? "",
    billed_quantity: str(p.billed_quantity),
    remarks: p.remarks ?? "",
  };
}

// ----------------------------------------------------------------------------- dispatch approval gate

function ApprovalCard({ order, data, onSaved }: { order: Order; data: FulfilmentOverview; onSaved: (d: FulfilmentOverview) => void }) {
  const a = data.approval;
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");

  if (!a.status && order.stage === "packaging") return null;

  async function decide(approve: boolean) {
    setBusy(approve ? "approve" : "reject");
    setError(null);
    try {
      onSaved(await ordersService.decideDispatch(order.id, approve, approve ? "" : reason.trim()));
      setRejecting(false);
      setReason("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  const tone = a.status === "approved" ? "green" : a.status === "rejected" ? "red" : "amber";
  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <ShieldCheck className="h-4 w-4 text-slate-400" aria-hidden /> Dispatch approval
        </h2>
        {a.status_label && <Badge tone={tone}>{a.status_label}</Badge>}
      </div>
      <dl className="mb-3 grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
        {a.approved_by && <Item k="Approved by" v={`${a.approved_by.full_name} · ${formatDateTime(a.approved_at)}`} />}
        {a.rejections > 0 && <Item k="Rejections" v={String(a.rejections)} />}
        {a.rejection_reason && <Item k="Last rejection reason" v={a.rejection_reason} wide />}
      </dl>
      {a.status === "pending" && (
        <ul className="mb-3 space-y-1 text-sm">
          {a.missing.length === 0 ? (
            <li className="flex items-center gap-2 text-emerald-700">
              <ClipboardCheck className="h-4 w-4" aria-hidden /> All checks done — ready to approve.
            </li>
          ) : (
            a.missing.map((m) => (
              <li key={m} className="flex items-center gap-2 text-red-700">
                <XCircle className="h-4 w-4" aria-hidden /> {m}
              </li>
            ))
          )}
        </ul>
      )}
      {error && <div className="mb-2"><Alert>{error}</Alert></div>}
      {order.can.approve_dispatch ? (
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="danger" disabled={!!busy} onClick={() => setRejecting(true)}>
            Reject – needs correction
          </Button>
          <Button loading={busy === "approve"} disabled={!!busy || a.missing.length > 0} onClick={() => decide(true)}>
            <CheckCircle2 className="h-4 w-4" aria-hidden /> Approve for dispatch
          </Button>
        </div>
      ) : (
        a.status === "pending" && <p className="text-sm text-slate-500">Waiting for the Packaging In-charge to approve dispatch.</p>
      )}
      <Modal
        open={rejecting}
        title="Reject dispatch readiness"
        onClose={() => setRejecting(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setRejecting(false)}>Cancel</Button>
            <Button variant="danger" loading={busy === "reject"} disabled={reason.trim().length < 5} onClick={() => decide(false)}>
              Reject
            </Button>
          </>
        }
      >
        <TextAreaField
          label="Reason (required)"
          name="dispatch-reject"
          value={reason}
          rows={3}
          maxLength={2000}
          onChange={(e) => setReason(e.target.value)}
          hint="The order goes back to packaging for correction."
        />
      </Modal>
    </Card>
  );
}

// ----------------------------------------------------------------------------- dispatch & delivery

function DispatchCard({ order, data, onSaved }: { order: Order; data: FulfilmentOverview; onSaved: (d: FulfilmentOverview) => void }) {
  const d = data.dispatch;
  const [f, setF] = useState(() => fromDispatch(data));
  const [transporters, setTransporters] = useState<Vendor[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setF(fromDispatch(data)), [data]);
  const can = order.can.dispatch;
  useEffect(() => {
    if (can) vendorsService.list({ service: "transport" }).then(setTransporters).catch(() => undefined);
  }, [can]);
  const current = d.status ?? "ready";
  const idx = data.dispatch_statuses.findIndex((s) => s.key === current);

  async function save(status?: string) {
    setBusy(status ?? "save");
    setError(null);
    const body: DispatchUpdate = {
      dispatch_date: f.dispatch_date || null,
      transporter: f.transporter.trim() || null,
      transporter_vendor_id: f.vendor ? Number(f.vendor) : null,
      vehicle_number: f.vehicle_number.trim() || null,
      lr_number: f.lr_number.trim() || null,
      dispatch_packages: num(f.dispatch_packages),
      dispatch_quantity: num(f.dispatch_quantity),
      delivery_address: f.delivery_address.trim() || null,
      dispatch_remarks: f.remarks.trim() || null,
    };
    if (f.freight.trim() !== "") { // v2.96
      body.freight_amount = Math.max(0, Number(f.freight));
      body.freight_paid_by = (f.paid_by || null) as "client" | "us" | null;
      if (!data.dispatch.freight?.delivery_charges || f.dc !== data.dispatch.freight?.delivery_charges) body.delivery_charges = f.dc || null;
    }
    if (status === "delivered" || current === "in_transit" || current === "dispatched") {
      body.delivered_on = f.delivered_on || null;
      body.received_by = f.received_by.trim() || null;
    }
    if (status) body.status = status;
    try {
      onSaved(await ordersService.updateDispatch(order.id, body));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <Truck className="h-4 w-4 text-slate-400" aria-hidden /> Dispatch & delivery
        </h2>
        {d.status_label && <Badge tone={d.status === "delivered" ? "green" : d.status === "ready" ? "amber" : "blue"}>{d.status_label}</Badge>}
      </div>
      <dl className="mb-4 grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
        {d.dispatch_date && <Item k="Dispatch date" v={formatDate(d.dispatch_date)} />}
        {d.transporter && <Item k="Transporter / courier" v={d.transporter} />}
        {d.vehicle_number && <Item k="Vehicle" v={d.vehicle_number} />}
        {d.lr_number && <Item k="LR / tracking no." v={d.lr_number} />}
        {d.dispatch_packages !== null && <Item k="Packages" v={String(d.dispatch_packages)} />}
        {d.dispatch_quantity !== null && <Item k="Quantity" v={`${d.dispatch_quantity} ${data.unit}`} />}
        {d.delivery_address && <Item k="Delivery address" v={d.delivery_address} wide />}
        {d.delivered_on && <Item k="Delivered on" v={formatDate(d.delivered_on)} />}
        {d.received_by && <Item k="Received by" v={d.received_by} />}
        {d.remarks && <Item k="Remarks" v={d.remarks} wide />}
        {d.by && <Item k="Updated by" v={d.by.full_name} />}
      </dl>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {can ? (
        <div className="space-y-3 rounded-lg border border-slate-200 p-3">
          <div className="grid gap-3 sm:grid-cols-2">
            {transporters.length > 0 && (
              <SelectField
                label="Transporter (from vendors)"
                name="transporter-vendor"
                value={f.vendor}
                onChange={(v) => {
                  const t = transporters.find((x) => String(x.id) === v);
                  setF({ ...f, vendor: v, transporter: t ? t.name : f.transporter });
                }}
                options={[{ value: "", label: "— Type a name instead —" }, ...transporters.map((t) => ({ value: String(t.id), label: t.name }))]}
              />
            )}
            <Field label="Transporter / courier name" name="transporter" value={f.transporter} maxLength={160} onChange={(e) => setF({ ...f, transporter: e.target.value })} />
            <Field label="LR / tracking number" name="lr" value={f.lr_number} maxLength={60} onChange={(e) => setF({ ...f, lr_number: e.target.value })} />
            <Field label="Vehicle number" name="vehicle" value={f.vehicle_number} maxLength={30} onChange={(e) => setF({ ...f, vehicle_number: e.target.value })} />
            <Field label="Dispatch date" name="dispatch-date" type="date" value={f.dispatch_date} onChange={(e) => setF({ ...f, dispatch_date: e.target.value })} hint="Leave empty for today" />
            <Field label="Packages" name="dispatch-packages" type="number" min={0} inputMode="numeric" value={f.dispatch_packages} onChange={(e) => setF({ ...f, dispatch_packages: e.target.value })} />
            <Field label={`Quantity (${data.unit})`} name="dispatch-qty" type="number" min={0} inputMode="numeric" value={f.dispatch_quantity} onChange={(e) => setF({ ...f, dispatch_quantity: e.target.value })} />
          </div>
          <TextAreaField label="Delivery address" name="delivery-address" value={f.delivery_address} rows={2} maxLength={1000} onChange={(e) => setF({ ...f, delivery_address: e.target.value })} />
          {order.order_type !== "digital" && !d.freight?.settled && (
            <FreightFields value={{ freight: f.freight, paid_by: f.paid_by, dc: f.dc }} onChange={(v) => setF({ ...f, ...v })}
              orderDc={d.freight?.delivery_charges ?? null} required={current === "ready"} />
          )}
          {current !== "ready" && (
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Delivered on" name="delivered-on" type="date" value={f.delivered_on} onChange={(e) => setF({ ...f, delivered_on: e.target.value })} hint="Leave empty for today" />
              <Field label="Received by" name="received-by" value={f.received_by} maxLength={120} onChange={(e) => setF({ ...f, received_by: e.target.value })} />
            </div>
          )}
          <TextAreaField label="Remarks" name="dispatch-remarks" value={f.remarks} rows={2} maxLength={2000} onChange={(e) => setF({ ...f, remarks: e.target.value })} />
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" loading={busy === "save"} disabled={!!busy} onClick={() => save()}>Save</Button>
            {data.dispatch_statuses.slice(Math.max(idx, 0) + 1).map((s) => (
              <Button key={s.key} variant={s.key === "delivered" ? "primary" : "secondary"} loading={busy === s.key} disabled={!!busy} onClick={() => save(s.key)}>
                {s.key === "delivered" ? "Mark delivered → complete order" : `Mark ${s.label.toLowerCase()}`}
              </Button>
            ))}
          </div>
        </div>
      ) : (
        order.stage === "dispatch" && <p className="text-sm text-slate-500">Approved for dispatch. Waiting for the dispatch team.</p>
      )}
    </Card>
  );
}

function fromDispatch(data: FulfilmentOverview) {
  const d = data.dispatch;
  return {
    vendor: d.transporter_vendor_id ? String(d.transporter_vendor_id) : "",
    transporter: d.transporter ?? "",
    lr_number: d.lr_number ?? "",
    vehicle_number: d.vehicle_number ?? "",
    dispatch_date: d.dispatch_date ?? "",
    dispatch_packages: str(d.dispatch_packages),
    dispatch_quantity: str(d.dispatch_quantity),
    delivery_address: d.delivery_address ?? data.default_address ?? "",
    delivered_on: d.delivered_on ?? "",
    received_by: d.received_by ?? "",
    remarks: d.remarks ?? "",
    freight: d.freight?.amount != null ? String(Number(d.freight.amount)) : "",
    paid_by: d.freight?.paid_by ?? "",
    dc: d.freight?.delivery_charges ?? "",
  };
}

// ----------------------------------------------------------------------------- v2.96 transport / courier charges

const rs = (v: unknown) => `₹${Number(v ?? 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const SHARE: Record<string, number> = { "50_off": 0.5, "100_off": 1, client_side: 0 };

/** Charges + who paid the transporter + a live "who owes whom". 50% OFF → choose; otherwise automatic. */
function FreightFields({ value, onChange, orderDc, required }: {
  value: { freight: string; paid_by: string; dc: string };
  onChange: (v: Partial<{ freight: string; paid_by: string; dc: string }>) => void;
  orderDc: string | null; required?: boolean;
}) {
  const dc = value.dc || orderDc || "";
  const auto = dc === "client_side" ? "client" : dc === "100_off" ? "us" : "";
  const paid = auto || value.paid_by;
  const amt = value.freight.trim() === "" ? null : Math.max(0, Number(value.freight));
  let preview: string | null = null;
  if (amt !== null && dc in SHARE && paid) {
    const ours = Math.round(amt * SHARE[dc] * 100) / 100;
    const theirs = Math.round((amt - ours) * 100) / 100;
    preview = paid === "client" ? (ours > 0 ? `Our share ${rs(ours)} → we pay the client ${rs(ours)} after delivery` : "Client bears it all — nothing due")
      : (theirs > 0 ? `Client's share ${rs(theirs)} → the client pays us ${rs(theirs)}` : "We bear it all — nothing due");
  }
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3">
      <p className="mb-2 text-sm font-medium text-slate-800">Transport / courier charges{required ? " *" : ""}</p>
      <div className="grid gap-3 sm:grid-cols-3">
        {!orderDc ? (
          <SelectField label="Delivery charges *" name="fr-dc" value={value.dc} onChange={(v) => onChange({ dc: v })}
            options={[{ value: "", label: "Choose…" }, ...DELIVERY_CHARGES.map(([k, l]) => ({ value: k, label: l }))]} />
        ) : (
          <div><p className="text-xs text-slate-500">Delivery charges (sales order)</p>
            <p className="mt-1 text-sm font-semibold text-slate-900">{DELIVERY_CHARGES.find(([k]) => k === orderDc)?.[1]}</p></div>
        )}
        <Field label="Charges (₹)" name="fr-amt" type="number" min={0} step="0.01" inputMode="decimal" value={value.freight}
          onChange={(e) => onChange({ freight: e.target.value })} hint="0 for self pickup" />
        {dc === "50_off" ? (
          <SelectField label="Transporter paid by *" name="fr-paid" value={value.paid_by} onChange={(v) => onChange({ paid_by: v })}
            options={[{ value: "", label: "Choose…" }, { value: "client", label: "Client paid (to-pay)" }, { value: "us", label: "We paid" }]} />
        ) : dc ? (
          <div><p className="text-xs text-slate-500">Transporter paid by</p>
            <p className="mt-1 text-sm text-slate-900">{auto === "client" ? "Client (automatic)" : "Us (automatic)"}</p></div>
        ) : <div />}
      </div>
      {preview && <p className="mt-2 text-sm font-semibold text-amber-900">{preview}</p>}
    </div>
  );
}

function FreightCard({ order, data, onSaved }: { order: Order; data: FulfilmentOverview; onSaved: (d: FulfilmentOverview) => void }) {
  const fr = data.dispatch.freight as Freight | null | undefined;
  const [edit, setEdit] = useState(false);
  const [settle, setSettle] = useState(false);
  const [undo, setUndo] = useState(false);
  const [v, setV] = useState({ freight: "", paid_by: "", dc: "" });
  const [s, setS] = useState({ settled_on: "", mode: "upi", reference: "", note: "" });
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<FulfilmentOverview>, done: () => void) => {
    setBusy(true);
    setErr(null);
    try { onSaved(await fn()); done(); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  };
  const has = fr?.amount != null;
  const due = has && Number(fr?.balance ?? 0) > 0;
  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900"><Truck className="h-4 w-4 text-slate-400" aria-hidden /> Transport charges</h2>
        {has && (fr?.settled ? <Badge tone="green">Settled</Badge> : due ? <Badge tone="amber">Pending</Badge> : <Badge tone="slate">Nothing due</Badge>)}
        <div className="ml-auto flex gap-2">
          {data.dispatch.can_freight && !fr?.settled && (
            <Button variant="secondary" onClick={() => { setV({ freight: has ? String(Number(fr?.amount)) : "", paid_by: fr?.paid_by ?? "", dc: fr?.delivery_charges ?? "" }); setEdit(true); setErr(null); }}>
              {has ? "Edit" : "Enter charges"}
            </Button>
          )}
          {due && !fr?.settled && data.dispatch.can_settle && <Button onClick={() => { setSettle(true); setErr(null); }}>Settle</Button>}
          {fr?.settled && order.can.set_stage && <Button variant="secondary" onClick={() => { setUndo(true); setReason(""); setErr(null); }}>Undo settlement</Button>}
        </div>
      </div>
      {has ? (
        <dl className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-3">
          <Item k="Charges" v={rs(fr?.amount)} />
          <Item k="Delivery charges" v={fr?.delivery_charges_label ?? "—"} />
          <Item k="Transporter paid by" v={fr?.paid_by === "client" ? "Client" : fr?.paid_by === "us" ? "Us" : "—"} />
          <Item k="Our share" v={rs(fr?.our_share)} />
          <Item k="Client's share" v={rs(fr?.client_share)} />
          <div><dt className="text-xs text-slate-500">Balance</dt><dd className={cx("font-semibold", due && !fr?.settled ? "text-amber-800" : "text-slate-900")}>{fr?.balance_label}</dd></div>
          {fr?.settled && <Item k="Settled" v={`${formatDate(fr.settled_on)} · ${fr.settle_mode ?? ""}${fr.settle_ref ? ` · ${fr.settle_ref}` : ""}`} wide />}
        </dl>
      ) : <p className="text-sm text-slate-500">No transport charges recorded for this order yet.</p>}
      {err && !edit && !settle && !undo && <div className="mt-3"><Alert>{err}</Alert></div>}

      {edit && (
        <Modal open title="Transport / courier charges" onClose={() => setEdit(false)}
          footer={<><Button variant="secondary" onClick={() => setEdit(false)} disabled={busy}>Cancel</Button>
            <Button loading={busy} onClick={() => void run(() => ordersService.setFreight(order.id, {
              freight_amount: Math.max(0, Number(v.freight || 0)), freight_paid_by: v.paid_by || null,
              delivery_charges: !fr?.delivery_charges || v.dc !== fr?.delivery_charges ? v.dc || null : null,
            }), () => setEdit(false))}>Save</Button></>}>
          <FreightFields value={v} onChange={(x) => setV({ ...v, ...x })} orderDc={fr?.delivery_charges ?? null} required />
          {err && <div className="mt-3"><Alert>{err}</Alert></div>}
        </Modal>
      )}
      {settle && fr && (
        <Modal open title={fr.direction === "we_pay_client" ? "Refund paid to the client" : "Received from the client"} onClose={() => setSettle(false)}
          footer={<><Button variant="secondary" onClick={() => setSettle(false)} disabled={busy}>Cancel</Button>
            <Button loading={busy} onClick={() => void run(() => ordersService.settleFreight(order.id, {
              settled_on: s.settled_on || null, mode: s.mode, reference: s.reference.trim() || null, note: s.note.trim() || null,
            }), () => setSettle(false))}>Mark settled</Button></>}>
          <p className="mb-3 text-sm text-slate-700"><b>{fr.balance_label}</b> — {order.order_code} · {order.customer_name}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Date" name="st-date" type="date" value={s.settled_on} onChange={(e) => setS({ ...s, settled_on: e.target.value })} hint="Leave empty for today" />
            <SelectField label="How" name="st-mode" value={s.mode} onChange={(m) => setS({ ...s, mode: m })}
              options={[["upi", "UPI"], ["bank", "Bank transfer"], ["cash", "Cash"], ["adjusted", "Adjusted in next order"], ["other", "Other"]].map(([value, label]) => ({ value, label }))} />
            <Field label="Reference / UTR" name="st-ref" value={s.reference} maxLength={120} onChange={(e) => setS({ ...s, reference: e.target.value })} />
          </div>
          <div className="mt-3"><TextAreaField label="Note" name="st-note" value={s.note} rows={2} maxLength={1000} onChange={(e) => setS({ ...s, note: e.target.value })} /></div>
          {err && <div className="mt-3"><Alert>{err}</Alert></div>}
        </Modal>
      )}
      {undo && (
        <Modal open title="Undo the settlement?" onClose={() => setUndo(false)}
          footer={<><Button variant="secondary" onClick={() => setUndo(false)} disabled={busy}>Keep it</Button>
            <Button variant="danger" loading={busy} onClick={() => void run(() => ordersService.undoFreight(order.id, reason), () => setUndo(false))}>Undo</Button></>}>
          <TextAreaField label="Why?" name="un-reason" value={reason} rows={2} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          {err && <div className="mt-3"><Alert>{err}</Alert></div>}
        </Modal>
      )}
    </Card>
  );
}

function Item({ k, v, wide }: { k: string; v: string; wide?: boolean }) {
  return (
    <div className={wide ? "sm:col-span-2" : undefined}>
      <dt className="text-xs text-slate-500">{k}</dt>
      <dd className="text-slate-900">{v}</dd>
    </div>
  );
}
