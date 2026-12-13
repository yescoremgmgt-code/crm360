"use client";

import { ArrowDown, ArrowUp, Eye, EyeOff, GripVertical } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Alert, Button, Modal, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { NavItem } from "@/lib/nav";

/** v2.59: each user's own side menu — the order of the items and which ones are hidden (saved to their login). */
export interface MenuPrefs { order: string[]; hidden: string[] }
const ALWAYS = ["/dashboard", "/notifications"]; // always shown
export const alwaysShown = (href: string) => ALWAYS.some((a) => href.endsWith(a));

let cache: MenuPrefs | null = null;
const listeners = new Set<(p: MenuPrefs) => void>();

export function useMenuPrefs(userId: number | undefined): MenuPrefs | null {
  const [prefs, setPrefs] = useState<MenuPrefs | null>(cache);
  useEffect(() => {
    if (!userId) return;
    const on = (p: MenuPrefs) => setPrefs(p);
    listeners.add(on);
    api<MenuPrefs>("/me/menu").then((p) => { cache = p; listeners.forEach((l) => l(p)); }).catch(() => undefined);
    return () => { listeners.delete(on); };
  }, [userId]);
  return prefs;
}

async function savePrefs(p: MenuPrefs): Promise<void> {
  const saved = await api<MenuPrefs>("/me/menu", { method: "PUT", body: p });
  cache = saved;
  listeners.forEach((l) => l(saved));
}

/** Put the items in the user's order (new items keep their place at the end) and leave out hidden ones. */
export function applyMenuPrefs(items: NavItem[], prefs: MenuPrefs | null, { keepHidden = false } = {}): NavItem[] {
  if (!prefs || (!prefs.order.length && !prefs.hidden.length)) return items;
  const pos = new Map(prefs.order.map((h, i) => [h, i]));
  const sorted = items.map((it, i) => ({ it, i })).sort((a, b) => {
    const pa = pos.get(a.it.href), pb = pos.get(b.it.href);
    if (pa !== undefined && pb !== undefined) return pa - pb;
    if (pa !== undefined) return -1;
    if (pb !== undefined) return 1;
    return a.i - b.i;
  }).map((x) => x.it);
  return keepHidden ? sorted : sorted.filter((it) => alwaysShown(it.href) || !prefs.hidden.includes(it.href));
}

export function MenuCustomizer({ items, prefs, onClose }: { items: NavItem[]; prefs: MenuPrefs | null; onClose: () => void }) {
  const [list, setList] = useState<NavItem[]>(() => applyMenuPrefs(items, prefs, { keepHidden: true }));
  const [hidden, setHidden] = useState<Set<string>>(() => new Set(prefs?.hidden ?? []));
  const [drag, setDrag] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const move = useCallback((from: number, to: number) => {
    setList((l) => {
      if (to < 0 || to >= l.length || from === to) return l;
      const next = [...l];
      const [x] = next.splice(from, 1);
      next.splice(to, 0, x);
      return next;
    });
  }, []);
  const toggle = (href: string) => setHidden((h) => {
    const n = new Set(h);
    if (n.has(href)) n.delete(href); else n.add(href);
    return n;
  });
  const save = async (p: MenuPrefs) => {
    setBusy(true); setError(null);
    try { await savePrefs(p); onClose(); } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };

  return (
    <Modal open title="Customize your menu" onClose={onClose}
      footer={<>
        <Button variant="secondary" onClick={() => void save({ order: [], hidden: [] })} disabled={busy}>Reset to default</Button>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} onClick={() => void save({ order: list.map((i) => i.href), hidden: [...hidden].filter((h) => !alwaysShown(h)) })}>Save</Button>
      </>}>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <p className="mb-3 text-sm text-slate-600">
        Move items up or down (or drag them), and hide the ones you don&apos;t need. Only your menu changes. Dashboard and
        Notifications always stay.
      </p>
      <ul className="max-h-[60vh] space-y-1 overflow-y-auto pr-1">
        {list.map((it, i) => {
          const Icon = it.icon;
          const fixed = alwaysShown(it.href);
          const off = !fixed && hidden.has(it.href);
          return (
            <li key={it.href} draggable onDragStart={() => setDrag(i)} onDragEnd={() => setDrag(null)}
              onDragOver={(e) => { e.preventDefault(); if (drag !== null && drag !== i) { move(drag, i); setDrag(i); } }}
              className={cx("flex items-center gap-2 rounded-lg border px-2 py-1.5 text-sm",
                off ? "border-slate-200 bg-slate-50 text-slate-400" : "border-slate-200 bg-white text-slate-800",
                drag === i && "ring-2 ring-navy-200")}>
              <GripVertical className="h-4 w-4 shrink-0 cursor-grab text-slate-300" aria-hidden />
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className={cx("flex-1 truncate", off && "line-through")}>{it.label}</span>
              <button type="button" onClick={() => move(i, i - 1)} disabled={i === 0} aria-label={`Move ${it.label} up`}
                className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30"><ArrowUp className="h-4 w-4" /></button>
              <button type="button" onClick={() => move(i, i + 1)} disabled={i === list.length - 1} aria-label={`Move ${it.label} down`}
                className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30"><ArrowDown className="h-4 w-4" /></button>
              {fixed ? (
                <span className="w-7 text-center text-[10px] text-slate-400" title="Always shown">—</span>
              ) : (
                <button type="button" onClick={() => toggle(it.href)} aria-label={off ? `Show ${it.label}` : `Hide ${it.label}`}
                  className="rounded p-1 text-slate-500 hover:bg-slate-100">{off ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}</button>
              )}
            </li>
          );
        })}
      </ul>
    </Modal>
  );
}
