"use client";

import { Maximize, Minus, Plus, RotateCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from "react";

/**
 * v2.82 (Boss, 20 Dec 2026): zoom & pan for a picture in a lightbox, so Lallan Sir can check a final copy closely.
 * Mouse wheel / + − buttons / pinch to zoom (up to 8×), drag to move, double-click to zoom into a spot,
 * Fit, 100 % (actual size) and Rotate. Keys: + − 0.
 * `children(box)` draws the picture fitted inside `box` (the free space, in CSS pixels).
 */
const MAX = 8;
type View = { s: number; x: number; y: number; r: number };
const FIT: View = { s: 1, x: 0, y: 0, r: 0 };

export function ZoomPan({ children, resetKey }: { children: (box: { w: number; h: number }) => ReactNode; resetKey?: unknown }) {
  const area = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const [v, setV] = useState<View>(FIT);
  const vRef = useRef(v);
  vRef.current = v;
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const pinch = useRef<{ d: number; s: number } | null>(null);
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);

  useEffect(() => setV(FIT), [resetKey]);
  useEffect(() => {
    const el = area.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBox({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    setBox({ w: el.clientWidth, h: el.clientHeight });
    return () => ro.disconnect();
  }, []);

  /** Zoom to scale `ns`, keeping the point (px, py) — relative to the area's centre — where it is. */
  const zoomAt = useCallback((ns: number, px = 0, py = 0) => {
    setV((cur) => {
      const s = Math.min(MAX, Math.max(1, ns));
      if (s === 1) return { ...FIT, r: cur.r };
      const k = s / cur.s;
      return { ...cur, s, x: px - (px - cur.x) * k, y: py - (py - cur.y) * k };
    });
  }, []);
  const rel = (cx: number, cy: number) => {
    const r = area.current!.getBoundingClientRect();
    return [cx - r.left - r.width / 2, cy - r.top - r.height / 2] as const;
  };

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const [px, py] = rel(e.clientX, e.clientY);
      zoomAt(vRef.current.s * Math.exp(-e.deltaY * 0.0018), px, py);
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [zoomAt]);

  const actual = useCallback(() => {
    const c = content.current;
    const pic = c?.querySelector("img, canvas") as HTMLImageElement | HTMLCanvasElement | null;
    if (!c || !pic) return;
    const natural = pic instanceof HTMLImageElement ? pic.naturalWidth : Number(pic.dataset.naturalWidth || pic.width);
    const shown = pic.getBoundingClientRect().width / vRef.current.s;
    if (natural && shown) zoomAt(natural / shown);
  }, [zoomAt]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key === "+" || e.key === "=") zoomAt(vRef.current.s * 1.4);
      else if (e.key === "-") zoomAt(vRef.current.s / 1.4);
      else if (e.key === "0") setV((c) => ({ ...FIT, r: c.r }));
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [zoomAt]);

  function down(e: RPointerEvent) {
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      pinch.current = { d: Math.hypot(a.x - b.x, a.y - b.y), s: vRef.current.s };
      drag.current = null;
    } else {
      drag.current = { x: e.clientX, y: e.clientY, vx: vRef.current.x, vy: vRef.current.y };
    }
  }
  function move(e: RPointerEvent) {
    if (!pointers.current.has(e.pointerId)) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch.current && pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      const [px, py] = rel((a.x + b.x) / 2, (a.y + b.y) / 2);
      zoomAt(pinch.current.s * (Math.hypot(a.x - b.x, a.y - b.y) / Math.max(1, pinch.current.d)), px, py);
    } else if (drag.current && vRef.current.s > 1) {
      const d = drag.current;
      setV((c) => ({ ...c, x: d.vx + e.clientX - d.x, y: d.vy + e.clientY - d.y }));
    }
  }
  function up(e: RPointerEvent) {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
    if (pointers.current.size === 0) drag.current = null;
  }

  // a sideways picture still fits after a quarter turn
  const c = content.current;
  const turned = v.r % 180 !== 0;
  const fitTurn = turned && c && c.offsetWidth && c.offsetHeight
    ? Math.min(1, box.w / c.offsetHeight, box.h / c.offsetWidth) : 1;
  const btn = "rounded-md p-1.5 text-white hover:bg-white/15 disabled:opacity-40";

  return (
    <div className="relative h-full w-full">
      <div
        ref={area}
        className="absolute inset-0 flex touch-none select-none items-center justify-center overflow-hidden"
        style={{ cursor: v.s > 1 ? (drag.current ? "grabbing" : "grab") : "zoom-in" }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onDoubleClick={(e) => {
          const [px, py] = rel(e.clientX, e.clientY);
          if (vRef.current.s > 1) setV((cur) => ({ ...FIT, r: cur.r }));
          else zoomAt(2.5, px, py);
        }}
      >
        <div
          ref={content}
          style={{
            transform: `translate(${v.x}px, ${v.y}px) scale(${v.s * fitTurn}) rotate(${v.r}deg)`,
            transition: pointers.current.size ? "none" : "transform 120ms ease-out",
          }}
        >
          {box.w > 0 && children(box)}
        </div>
      </div>
      <div className="absolute bottom-3 left-1/2 z-10 flex -translate-x-1/2 items-center gap-0.5 rounded-lg bg-black/70 px-1.5 py-1 text-xs text-white shadow-lg"
        onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
        <button type="button" className={btn} onClick={() => zoomAt(v.s / 1.4)} disabled={v.s <= 1} aria-label="Zoom out"><Minus className="h-4 w-4" /></button>
        <span className="w-12 text-center tabular-nums">{Math.round(v.s * 100)}%</span>
        <button type="button" className={btn} onClick={() => zoomAt(v.s * 1.4)} disabled={v.s >= MAX} aria-label="Zoom in"><Plus className="h-4 w-4" /></button>
        <span className="mx-1 h-4 w-px bg-white/25" />
        <button type="button" className={btn} onClick={() => setV((cur) => ({ ...FIT, r: cur.r }))} title="Fit to screen (0)" aria-label="Fit to screen"><Maximize className="h-4 w-4" /></button>
        <button type="button" className={`${btn} px-2 font-medium`} onClick={actual} title="Actual size">100%</button>
        <button type="button" className={btn} onClick={() => setV((cur) => ({ ...cur, r: (cur.r + 90) % 360 }))} title="Rotate" aria-label="Rotate"><RotateCw className="h-4 w-4" /></button>
      </div>
    </div>
  );
}
