"use client";

import { CheckCircle2, ClipboardCheck, Package, ShieldCheck, Truck, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Badge, Button, Card, cx, Field, Modal, SelectField, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import {
  ordersService,
  vendorsService,
  type DispatchUpdate,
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
  };
}

function Item({ k, v, wide }: { k: string; v: string; wide?: boolean }) {
  return (
    <div className={wide ? "sm:col-span-2" : undefined}>
      <dt className="text-xs text-slate-500">{k}</dt>
      <dd className="text-slate-900">{v}</dd>
    </div>
  );
}
