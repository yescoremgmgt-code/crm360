"use client";

import { ArrowDownToLine, ArrowUpFromLine, Layers, Pencil, Plus, Scale, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Alert, Button, Card, Field, Modal, PageHeader, SelectField, Spinner, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { vendorsService, type Vendor } from "@/services/orders";
import {
  fmtQty, paperStockService,
  type PaperLedger, type PaperMove, type PaperOverview, type PaperType, type PaperUsage,
} from "@/services/paperStock";

type Role = "admin" | "employee";
type Tab = "stock" | "usage" | "types";
type MoveKind = "in" | "return" | "adjust";

function todayIso() {
  return new Date().toLocaleDateString("en-CA");
}

const KIND_INFO: Record<MoveKind, { label: string; help: string }> = {
  in: { label: "Paper sent to vendor", help: "Paper we sent to the vendor (adds to their stock)." },
  return: { label: "Returned from vendor", help: "Paper taken back from the vendor (removes from their stock)." },
  adjust: { label: "Adjustment", help: "Correction after counting. Use a minus number to reduce, e.g. -200." },
};

/** v2.33: our paper held at vendors — for the Boss and the Paper team. */
export function PaperStockPage({ role }: { role: Role }) {
  const orderBase = role === "admin" ? "/admin/orders" : "/employee/orders";
  const [tab, setTab] = useState<Tab>("stock");
  const [data, setData] = useState<PaperOverview | null>(null);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [openVendor, setOpenVendor] = useState<number | null>(null);
  const [adding, setAdding] = useState<{ kind: MoveKind; vendorId?: number; typeId?: number } | null>(null);
  const [q, setQ] = useState("");

  const load = useCallback(() => {
    paperStockService.overview().then(setData).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(() => {
    load();
    vendorsService.list().then((v) => setVendors(v.filter((x) => x.is_active))).catch(() => undefined);
    const v = new URLSearchParams(window.location.search).get("vendor");
    if (v) setOpenVendor(Number(v));
  }, [load]);

  const shown = useMemo(() => (data?.vendors ?? []).filter((v) => !q.trim()
    || v.vendor_name.toLowerCase().includes(q.trim().toLowerCase())
    || v.items.some((i) => i.paper_type.toLowerCase().includes(q.trim().toLowerCase()))), [data, q]);

  return (
    <>
      <PageHeader
        title="Paper stock at vendors"
        subtitle="Our paper held by each vendor. Paper used for orders is taken off automatically from Paper Arrangement."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setAdding({ kind: "in" })}><ArrowDownToLine className="mr-1 h-4 w-4" />Paper sent to vendor</Button>
            <Button variant="secondary" onClick={() => setAdding({ kind: "return" })}><ArrowUpFromLine className="mr-1 h-4 w-4" />Returned</Button>
            <Button variant="secondary" onClick={() => setAdding({ kind: "adjust" })}><Scale className="mr-1 h-4 w-4" />Adjustment</Button>
          </div>
        }
      />
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <div className="mb-4 inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
        {([["stock", "Stock"], ["usage", "Paper used"], ["types", "Paper types"]] as [Tab, string][]).map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={cx("rounded-md px-3 py-1.5", tab === k ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>{l}</button>
        ))}
      </div>

      {tab === "stock" && (!data ? <Spinner /> : (
        <>
          {data.types.length === 0 && (
            <div className="mb-3"><Alert tone="amber">Add your paper types first (Paper types tab), e.g. &quot;Art Card 300 GSM 20x30&quot;.</Alert></div>
          )}
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search vendor or paper"
            className="mb-3 w-full max-w-sm rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          {shown.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
              No paper at vendors yet. Use &quot;Paper sent to vendor&quot; to enter what each vendor holds now (their opening stock).
            </div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {shown.map((v) => (
                <Card key={v.vendor_id} className={cx("p-4", v.negative && "ring-1 ring-red-300")}>
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <button onClick={() => setOpenVendor(v.vendor_id)} className="text-left font-semibold text-slate-900 hover:underline">{v.vendor_name}</button>
                    <button onClick={() => setOpenVendor(v.vendor_id)} className="text-xs font-medium text-navy-700 hover:underline">History</button>
                  </div>
                  <ul className="divide-y divide-slate-100 text-sm">
                    {v.items.map((i) => (
                      <li key={i.paper_type_id} className="flex items-center justify-between gap-2 py-1.5">
                        <span className="min-w-0 truncate text-slate-700">{i.paper_type}</span>
                        <span className={cx("font-semibold tabular-nums", i.balance < 0 ? "text-red-600" : i.balance === 0 ? "text-slate-400" : "text-slate-900")}>
                          {i.balance_text}
                        </span>
                      </li>
                    ))}
                  </ul>
                  {v.negative && <p className="mt-2 text-xs text-red-600">Below zero — send paper or correct the stock.</p>}
                </Card>
              ))}
            </div>
          )}
        </>
      ))}

      {tab === "usage" && <UsageTab vendors={vendors} types={data?.types ?? []} orderBase={orderBase} />}
      {tab === "types" && <TypesTab onChanged={load} />}

      {openVendor && (
        <LedgerModal vendorId={openVendor} types={data?.types ?? []} orderBase={orderBase} onClose={() => setOpenVendor(null)}
          onAdd={(kind, typeId) => setAdding({ kind, vendorId: openVendor, typeId })} onChanged={load} />
      )}
      {adding && (
        <MoveModal initial={adding} vendors={vendors} types={data?.types ?? []} onClose={() => setAdding(null)}
          onSaved={() => { setAdding(null); load(); if (openVendor) setOpenVendor((v) => v); }} />
      )}
    </>
  );
}

// ----------------------------------------------------------------------------- add / edit an entry

function MoveModal({ initial, vendors, types, onClose, onSaved, editing }: {
  initial: { kind: MoveKind; vendorId?: number; typeId?: number }; vendors: Vendor[]; types: PaperType[];
  onClose: () => void; onSaved: () => void; editing?: PaperMove;
}) {
  const [kind, setKind] = useState<MoveKind>(editing ? (editing.kind as MoveKind) : initial.kind);
  const [vendorId, setVendorId] = useState(String(editing?.vendor_id ?? initial.vendorId ?? ""));
  const [typeId, setTypeId] = useState(String(editing?.paper_type_id ?? initial.typeId ?? ""));
  const [qty, setQty] = useState(editing ? String(editing.kind === "adjust" ? editing.change : editing.qty) : "");
  const [day, setDay] = useState(editing?.moved_on ?? todayIso());
  const [note, setNote] = useState(editing?.note ?? "");
  const [avail, setAvail] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setAvail(null);
    if (vendorId && typeId) paperStockService.available(Number(vendorId), Number(typeId)).then((r) => setAvail(r.available)).catch(() => undefined);
  }, [vendorId, typeId]);

  const n = Number(qty);
  const after = avail === null || !qty || !Number.isFinite(n) ? null
    : editing ? null : avail + (kind === "in" ? n : kind === "return" ? -n : n);

  const save = async () => {
    setBusy(true); setError(null);
    try {
      if (editing) await paperStockService.editMove(editing.id, { qty, moved_on: day, note: note || null });
      else await paperStockService.addMove({ kind, vendor_id: Number(vendorId), paper_type_id: Number(typeId), qty, moved_on: day, note: note || null });
      onSaved();
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };

  return (
    <Modal open title={editing ? `Edit: ${editing.kind_label}` : KIND_INFO[kind].label} onClose={onClose}
      footer={<div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={save} loading={busy} disabled={!vendorId || !typeId || !qty || (kind === "adjust" && !note.trim())}>Save</Button>
      </div>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        {!editing && (
          <div className="grid grid-cols-3 gap-1 rounded-lg border border-slate-200 p-0.5 text-sm">
            {(Object.keys(KIND_INFO) as MoveKind[]).map((k) => (
              <button key={k} type="button" onClick={() => setKind(k)} className={cx("rounded-md px-2 py-1.5", kind === k ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>
                {k === "in" ? "Sent" : k === "return" ? "Returned" : "Adjust"}
              </button>
            ))}
          </div>
        )}
        <p className="text-xs text-slate-500">{KIND_INFO[kind].help}</p>
        <SelectField label="Vendor" name="pv" value={vendorId} onChange={setVendorId} disabled={!!editing}
          options={[{ value: "", label: "— Choose vendor —" }, ...vendors.map((v) => ({ value: String(v.id), label: v.name }))]} />
        <SelectField label="Paper type" name="pt" value={typeId} onChange={setTypeId} disabled={!!editing}
          options={[{ value: "", label: types.length ? "— Choose paper —" : "— Add paper types first —" }, ...types.map((t) => ({ value: String(t.id), label: t.name }))]} />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Quantity" name="pq" type="number" step="any" value={qty} onChange={(e) => setQty(e.target.value)}
            hint={kind === "adjust" ? "Minus to reduce, e.g. -200" : undefined} />
          <Field label="Date" name="pd" type="date" value={day} max={todayIso()} onChange={(e) => setDay(e.target.value)} />
        </div>
        <Field label={kind === "adjust" ? "Reason" : "Note (optional)"} name="pn" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500}
          placeholder={kind === "adjust" ? "e.g. Counted at the vendor on 30 Nov" : "e.g. Challan no., who took it"} />
        {avail !== null && (
          <p className="text-sm text-slate-600">
            Vendor has <b>{fmtQty(avail)}</b> now{after !== null && <> · after this <b className={cx(after < 0 && "text-red-600")}>{fmtQty(after)}</b></>}
          </p>
        )}
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- one vendor's history

function LedgerModal({ vendorId, types, orderBase, onClose, onAdd, onChanged }: {
  vendorId: number; types: PaperType[]; orderBase: string; onClose: () => void;
  onAdd: (kind: MoveKind, typeId?: number) => void; onChanged: () => void;
}) {
  const [typeId, setTypeId] = useState<number | null>(null);
  const [data, setData] = useState<PaperLedger | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<PaperMove | null>(null);

  const load = useCallback(() => {
    paperStockService.ledger(vendorId, typeId).then(setData).catch((e) => setError(errorMessage(e)));
  }, [vendorId, typeId]);
  useEffect(load, [load]);

  const del = async (m: PaperMove) => {
    if (!window.confirm(`Delete this entry (${m.kind_label}, ${m.change_text} ${m.paper_type})?`)) return;
    try { await paperStockService.deleteMove(m.id); load(); onChanged(); } catch (e) { setError(errorMessage(e)); }
  };
  const typeName = (id: number) => types.find((t) => t.id === id)?.name ?? "?";

  return (
    <Modal open size="lg" title={data ? `${data.vendor.name} — paper stock` : "Paper stock"} onClose={onClose}
      footer={<div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={() => onAdd("adjust", typeId ?? undefined)}><Scale className="mr-1 h-4 w-4" />Adjustment</Button>
        <Button variant="secondary" onClick={() => onAdd("return", typeId ?? undefined)}><ArrowUpFromLine className="mr-1 h-4 w-4" />Returned</Button>
        <Button onClick={() => onAdd("in", typeId ?? undefined)}><Plus className="mr-1 h-4 w-4" />Paper sent</Button>
      </div>}>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {!data ? <Spinner /> : (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            <button onClick={() => setTypeId(null)} className={cx("rounded-full border px-3 py-1 text-xs", typeId === null ? "border-navy-900 bg-navy-900 text-white" : "border-slate-300")}>All paper</button>
            {data.balances.map((b) => (
              <button key={b.paper_type_id} onClick={() => setTypeId(b.paper_type_id)}
                className={cx("rounded-full border px-3 py-1 text-xs", typeId === b.paper_type_id ? "border-navy-900 bg-navy-900 text-white" : "border-slate-300")}>
                {typeName(b.paper_type_id)}: <b className={cx(b.balance < 0 && typeId !== b.paper_type_id && "text-red-600")}>{b.balance_text}</b>
              </button>
            ))}
          </div>
          {data.moves.length === 0 ? <p className="py-6 text-center text-sm text-slate-500">No entries yet.</p> : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate-500">
                  <tr><th className="py-1.5 pr-3">Date</th><th className="pr-3">What</th><th className="pr-3">Paper</th><th className="pr-3 text-right">Change</th><th className="pr-3 text-right">Balance</th><th /></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.moves.map((m) => (
                    <tr key={m.id} className="align-top">
                      <td className="whitespace-nowrap py-1.5 pr-3">{formatDate(m.moved_on)}</td>
                      <td className="pr-3">
                        <div>{m.kind_label}{m.order && <> · <Link href={`${orderBase}/${m.order.id}`} className="text-navy-700 hover:underline">{m.order.code}</Link> {m.order.customer_name}</>}</div>
                        {(m.note && !m.order) && <div className="text-xs text-slate-500">{m.note}</div>}
                        {m.by && <div className="text-[11px] text-slate-400">{m.by}</div>}
                      </td>
                      <td className="pr-3">{m.paper_type}</td>
                      <td className={cx("pr-3 text-right font-medium tabular-nums", m.change < 0 ? "text-red-600" : "text-emerald-700")}>{m.change_text}</td>
                      <td className={cx("pr-3 text-right tabular-nums", (m.balance_after ?? 0) < 0 && "text-red-600")}>{m.balance_after_text}</td>
                      <td className="whitespace-nowrap text-right">
                        {m.editable && (
                          <>
                            <button onClick={() => setEditing(m)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-3.5 w-3.5" /></button>
                            <button onClick={() => del(m)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-red-600" aria-label="Delete"><Trash2 className="h-3.5 w-3.5" /></button>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-slate-500">&quot;Used for order&quot; entries change from that order&apos;s Paper Arrangement step.</p>
            </div>
          )}
        </div>
      )}
      {editing && (
        <MoveModal initial={{ kind: editing.kind as MoveKind }} editing={editing} vendors={[{ id: editing.vendor_id, name: editing.vendor_name } as Vendor]}
          types={types} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); onChanged(); }} />
      )}
    </Modal>
  );
}

// ----------------------------------------------------------------------------- paper used for orders

function UsageTab({ vendors, types, orderBase }: { vendors: Vendor[]; types: PaperType[]; orderBase: string }) {
  const [start, setStart] = useState(() => { const d = new Date(); d.setDate(1); return d.toLocaleDateString("en-CA"); });
  const [end, setEnd] = useState(todayIso());
  const [vendorId, setVendorId] = useState("");
  const [typeId, setTypeId] = useState("");
  const [data, setData] = useState<PaperUsage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    paperStockService.usage({ start, end, vendor_id: vendorId ? Number(vendorId) : null, paper_type_id: typeId ? Number(typeId) : null })
      .then(setData).catch((e) => setError(errorMessage(e)));
  }, [start, end, vendorId, typeId]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-xs text-slate-600">From<input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" /></label>
        <label className="text-xs text-slate-600">To<input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} className="ml-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" /></label>
        <select value={vendorId} onChange={(e) => setVendorId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
          <option value="">All vendors</option>{vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
        </select>
        <select value={typeId} onChange={(e) => setTypeId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
          <option value="">All paper</option>{types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
      </div>
      {error && <Alert>{error}</Alert>}
      {!data ? <Spinner /> : (
        <>
          <Card className="p-4">
            <h3 className="mb-2 text-sm font-semibold text-slate-900">Total used</h3>
            {data.totals.length === 0 ? <p className="text-sm text-slate-500">No paper used for orders in this period.</p> : (
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate-500"><tr><th className="py-1">Vendor</th><th>Paper</th><th className="text-right">Used</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {data.totals.map((t, i) => <tr key={i}><td className="py-1.5">{t.vendor_name}</td><td>{t.paper_type}</td><td className="text-right font-semibold tabular-nums">{t.qty_text}</td></tr>)}
                </tbody>
              </table>
            )}
          </Card>
          {data.moves.length > 0 && (
            <Card className="p-4">
              <h3 className="mb-2 text-sm font-semibold text-slate-900">By order</h3>
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate-500"><tr><th className="py-1">Date</th><th>Order</th><th>Vendor</th><th>Paper</th><th className="text-right">Qty</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {data.moves.map((m) => (
                    <tr key={m.id}>
                      <td className="whitespace-nowrap py-1.5">{formatDate(m.moved_on)}</td>
                      <td>{m.order && <><Link href={`${orderBase}/${m.order.id}`} className="text-navy-700 hover:underline">{m.order.code}</Link> <span className="text-slate-500">{m.order.customer_name}</span></>}</td>
                      <td>{m.vendor_name}</td><td>{m.paper_type}</td>
                      <td className="text-right tabular-nums">{fmtQty(m.qty)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- paper types

function TypesTab({ onChanged }: { onChanged: () => void }) {
  const [types, setTypes] = useState<PaperType[] | null>(null);
  const [name, setName] = useState("");
  const [edit, setEdit] = useState<{ id: number; name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => { paperStockService.types(true).then(setTypes).catch((e) => setError(errorMessage(e))); }, []);
  useEffect(load, [load]);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); load(); onChanged(); return true; } catch (e) { setError(errorMessage(e)); return false; } finally { setBusy(false); }
  };

  return (
    <Card className="max-w-2xl p-4">
      <p className="mb-3 text-sm text-slate-500">One name per paper, including GSM and size, e.g. &quot;Art Card 300 GSM 20x30&quot;. Staff pick from this list in Paper Arrangement.</p>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <form className="mb-3 flex gap-2" onSubmit={async (e) => { e.preventDefault(); if (await run(() => paperStockService.addType(name))) setName(""); }}>
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} placeholder="New paper type" className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        <Button type="submit" loading={busy} disabled={name.trim().length < 2}><Plus className="mr-1 h-4 w-4" />Add</Button>
      </form>
      {!types ? <Spinner /> : types.length === 0 ? <p className="py-4 text-center text-sm text-slate-500">No paper types yet.</p> : (
        <ul className="divide-y divide-slate-100">
          {types.map((t) => (
            <li key={t.id} className={cx("flex items-center gap-2 py-2 text-sm", !t.is_active && "opacity-50")}>
              <Layers className="h-4 w-4 text-slate-400" />
              {edit?.id === t.id ? (
                <form className="flex flex-1 gap-2" onSubmit={async (e) => { e.preventDefault(); if (await run(() => paperStockService.editType(t.id, { name: edit.name }))) setEdit(null); }}>
                  <input autoFocus value={edit.name} onChange={(e) => setEdit({ id: t.id, name: e.target.value })} maxLength={120} className="flex-1 rounded border border-slate-300 px-2 py-1" />
                  <Button type="submit" loading={busy}>Save</Button>
                  <button type="button" onClick={() => setEdit(null)} aria-label="Cancel"><X className="h-4 w-4" /></button>
                </form>
              ) : (
                <>
                  <span className="flex-1">{t.name}{!t.is_active && " (hidden)"}</span>
                  <button onClick={() => setEdit({ id: t.id, name: t.name })} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Rename"><Pencil className="h-3.5 w-3.5" /></button>
                  <button onClick={() => run(() => paperStockService.editType(t.id, { is_active: !t.is_active }))} className="text-xs text-navy-700 hover:underline">
                    {t.is_active ? "Hide" : "Show"}
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
