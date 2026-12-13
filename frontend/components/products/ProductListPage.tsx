"use client";

import { ArrowDown, ArrowUp, Check, Eye, EyeOff, Pencil, Plus, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Button, Card, PageHeader, Spinner, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { dmService, productListService, type DmPackage, type ProductOption } from "@/services/productList";

/** v2.42: the Boss's product list — what salespeople pick from on sales orders and estimates. */
export function ProductListPage() {
  const [rows, setRows] = useState<ProductOption[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<{ id: number; name: string } | null>(null);

  const load = useCallback(() => {
    productListService.list(true).then(setRows).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); load(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const add = () => run(async () => { await productListService.add(name); setName(""); });
  const move = (i: number, d: -1 | 1) => {
    if (!rows) return;
    const next = [...rows];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    setRows(next);
    void run(() => productListService.reorder(next.map((r) => r.id)));
  };

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="Products" subtitle="The product dropdown on sales orders and estimates. Hidden products stay on old orders." />
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <Card className="mb-4 p-4">
        <form onSubmit={(e) => { e.preventDefault(); if (name.trim().length >= 2) void add(); }} className="flex gap-2">
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="New product, e.g. Calendar"
            className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          <Button type="submit" loading={busy} disabled={name.trim().length < 2}><Plus className="mr-1 h-4 w-4" />Add</Button>
        </form>
      </Card>
      {!rows ? <Spinner /> : (
        <Card className="divide-y divide-slate-100 p-0">
          {rows.map((r, i) => (
            <div key={r.id} className={cx("flex items-center gap-2 px-4 py-2.5", !r.is_active && "bg-slate-50")}>
              <span className="w-6 text-xs text-slate-400">{i + 1}.</span>
              {editing?.id === r.id ? (
                <form className="flex flex-1 gap-1" onSubmit={(e) => { e.preventDefault(); void run(async () => { await productListService.edit(r.id, { name: editing.name }); setEditing(null); }); }}>
                  <input autoFocus value={editing.name} onChange={(e) => setEditing({ id: r.id, name: e.target.value })} maxLength={80}
                    className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1 text-sm" />
                  <button type="submit" className="rounded p-1.5 text-emerald-700 hover:bg-emerald-50" aria-label="Save"><Check className="h-4 w-4" /></button>
                  <button type="button" onClick={() => setEditing(null)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Cancel"><X className="h-4 w-4" /></button>
                </form>
              ) : (
                <span className={cx("flex-1 text-sm", r.is_active ? "text-slate-900" : "text-slate-400 line-through")}>
                  {r.name}{!r.is_active && <span className="ml-2 text-xs no-underline">(hidden)</span>}
                </span>
              )}
              {editing?.id !== r.id && (
                <div className="flex items-center gap-0.5">
                  <button disabled={i === 0 || busy} onClick={() => move(i, -1)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30" aria-label="Move up"><ArrowUp className="h-4 w-4" /></button>
                  <button disabled={i === rows.length - 1 || busy} onClick={() => move(i, 1)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30" aria-label="Move down"><ArrowDown className="h-4 w-4" /></button>
                  <button onClick={() => setEditing({ id: r.id, name: r.name })} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Rename"><Pencil className="h-4 w-4" /></button>
                  <button onClick={() => void run(() => productListService.edit(r.id, { is_active: !r.is_active }))}
                    className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={r.is_active ? "Hide" : "Show"} title={r.is_active ? "Hide from the dropdown" : "Show in the dropdown"}>
                    {r.is_active ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              )}
            </div>
          ))}
        </Card>
      )}
      <p className="mt-3 text-xs text-slate-500">
        File cover options and the rate calculator show only for products whose name starts with “File Cover”.
        Renaming a product doesn't change old orders.
      </p>
      <DmPackages />
    </div>
  );
}

/** v2.54: Digital Marketing packages — offered on Digital Marketing orders (the Boss, Satish and Lalan only). */
function DmPackages() {
  const [rows, setRows] = useState<DmPackage[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<{ id: number; name: string; price: string } | null>(null);
  const load = useCallback(() => {
    dmService.packages().then(setRows).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(load, [load]);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); load(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const num = (v: string) => (v.trim() === "" ? null : Number(v));
  const move = (i: number, d: -1 | 1) => {
    if (!rows) return;
    const next = [...rows];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    setRows(next);
    void run(() => dmService.reorder(next.map((r) => r.id)));
  };
  return (
    <div className="mt-8">
      <h2 className="mb-1 text-lg font-semibold text-slate-900">Digital Marketing packages</h2>
      <p className="mb-3 text-sm text-slate-600">
        Shown with Meta Ads, Google Ads, Reel Shoot and Manual entry on Digital Marketing orders (the Boss, Satish Sir and
        Lalan Sir only). The default price fills in the amount; it can be changed on the order.
      </p>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <Card className="mb-4 p-4">
        <form onSubmit={(e) => { e.preventDefault(); if (name.trim().length >= 2) void run(async () => { await dmService.add({ name, default_price: num(price) }); setName(""); setPrice(""); }); }}
          className="flex flex-wrap gap-2">
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="Package name, e.g. Growth"
            className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" aria-label="Package name" />
          <input value={price} onChange={(e) => setPrice(e.target.value)} type="number" min={0} step="0.01" placeholder="Default price ₹ (optional)"
            className="w-48 rounded-lg border border-slate-300 px-3 py-2 text-sm" aria-label="Default price" />
          <Button type="submit" loading={busy} disabled={name.trim().length < 2}><Plus className="mr-1 h-4 w-4" />Add package</Button>
        </form>
      </Card>
      {!rows ? <Spinner /> : rows.length === 0 ? <p className="text-sm text-slate-500">No packages yet.</p> : (
        <Card className="divide-y divide-slate-100 p-0">
          {rows.map((r, i) => (
            <div key={r.id} className={cx("flex items-center gap-2 px-4 py-2.5", !r.is_active && "bg-slate-50")}>
              <span className="w-6 text-xs text-slate-400">{i + 1}.</span>
              {editing?.id === r.id ? (
                <form className="flex flex-1 flex-wrap gap-1" onSubmit={(e) => { e.preventDefault(); void run(async () => { await dmService.edit(r.id, { name: editing.name, default_price: num(editing.price) }); setEditing(null); }); }}>
                  <input autoFocus value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} maxLength={80}
                    className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1 text-sm" aria-label="Package name" />
                  <input value={editing.price} onChange={(e) => setEditing({ ...editing, price: e.target.value })} type="number" min={0} step="0.01"
                    className="w-32 rounded-md border border-slate-300 px-2 py-1 text-sm" aria-label="Default price" placeholder="Price ₹" />
                  <button type="submit" className="rounded p-1.5 text-emerald-700 hover:bg-emerald-50" aria-label="Save"><Check className="h-4 w-4" /></button>
                  <button type="button" onClick={() => setEditing(null)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Cancel"><X className="h-4 w-4" /></button>
                </form>
              ) : (
                <>
                  <span className={cx("flex-1 text-sm", r.is_active ? "text-slate-900" : "text-slate-400 line-through")}>
                    {r.name}
                    {r.default_price != null && <span className="ml-2 text-slate-500">₹{Number(r.default_price).toLocaleString("en-IN")}</span>}
                  </span>
                  <div className="flex gap-0.5">
                    <button disabled={i === 0 || busy} onClick={() => move(i, -1)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30" aria-label="Move up"><ArrowUp className="h-4 w-4" /></button>
                    <button disabled={i === rows.length - 1 || busy} onClick={() => move(i, 1)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30" aria-label="Move down"><ArrowDown className="h-4 w-4" /></button>
                    <button onClick={() => setEditing({ id: r.id, name: r.name, price: r.default_price != null ? String(Number(r.default_price)) : "" })}
                      className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-4 w-4" /></button>
                    <button onClick={() => void run(() => dmService.edit(r.id, { is_active: !r.is_active }))}
                      className="rounded p-1.5 text-slate-500 hover:bg-slate-100" aria-label={r.is_active ? "Hide" : "Show"}>
                      {r.is_active ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </>
              )}
            </div>
          ))}
        </Card>
      )}
    </div>
  );
}
