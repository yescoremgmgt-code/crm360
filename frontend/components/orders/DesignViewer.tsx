"use client";

import { Eye, FileText, ImageOff, X, ZoomIn } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties, type MouseEvent as RMouseEvent, type ReactNode, type SyntheticEvent } from "react";

import { createPortal } from "react-dom";

import { useAuth } from "@/components/AuthProvider";
import { cx, Spinner } from "@/components/ui";
import { ZoomPan } from "@/components/ZoomPan";
import { previewUrl } from "@/services/boards";

/**
 * View-only design (v2.7). The picture is drawn on a canvas with the viewer's name and the order code across it,
 * so there is no image to right-click, drag or long-press to save. Screenshots are still possible — the name on
 * it shows who took it.
 */
export function ProtectedDesign({
  orderId,
  versionId,
  fileId,
  orderCode,
  isPdf = false,
  maxHeight = 520,
  maxWidth,
  hiRes = false,
  clickToZoom = true,
  className,
}: {
  orderId: number;
  versionId?: number | null;
  fileId?: number | null; // v2.36
  orderCode: string;
  isPdf?: boolean;
  maxHeight?: number;
  maxWidth?: number; // v2.82: the lightbox gives its own width
  hiRes?: boolean; // v2.82: draw at the picture's own resolution so zooming stays sharp
  clickToZoom?: boolean; // v2.82: a click opens the zoom lightbox
  className?: string;
}) {
  const { user } = useAuth();
  const [zoom, setZoom] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "error" | "pdf">("loading");
  const [msg, setMsg] = useState("");

  useEffect(() => {
    if (isPdf) return;
    let cancelled = false;
    let url: string | null = null;
    setState("loading");
    (async () => {
      try {
        // v2.119: the on-page view gets a smaller copy (fast on phones); the zoom view (hiRes) gets the full picture
        const res = await fetch(previewUrl(orderId, versionId, fileId, hiRes ? undefined : 1600), { credentials: "same-origin", cache: "no-store" });
        if (!res.ok) {
          const j = await res.json().catch(() => null);
          throw new Error(j?.error?.message ?? "The design couldn't be loaded.");
        }
        if ((res.headers.get("content-type") ?? "").includes("pdf")) {
          if (!cancelled) setState("pdf");
          return;
        }
        url = URL.createObjectURL(await res.blob());
        const img = new Image();
        img.decoding = "async";
        await new Promise<void>((ok, bad) => {
          img.onload = () => ok();
          img.onerror = () => bad(new Error("The design couldn't be shown."));
          img.src = url!;
        });
        if (cancelled || !canvas.current || !wrap.current) return;
        const width = maxWidth ?? Math.max(wrap.current.clientWidth, 200);
        const scale = Math.min(width / img.naturalWidth, maxHeight / img.naturalHeight, 1);
        const w = Math.round(img.naturalWidth * scale);
        const h = Math.round(img.naturalHeight * scale);
        const base = Math.min(window.devicePixelRatio || 1, 2);
        // v2.82: in the zoom lightbox the canvas holds the full picture (up to 6000 px) so small text stays readable
        const dpr = hiRes ? Math.max(base, Math.min(img.naturalWidth / w, 6000 / Math.max(w, h))) : base;
        const c = canvas.current;
        c.width = Math.round(w * dpr);
        c.height = Math.round(h * dpr);
        c.dataset.naturalWidth = String(img.naturalWidth);
        c.style.width = `${w}px`;
        c.style.height = `${h}px`;
        const ctx = c.getContext("2d")!;
        ctx.scale(dpr, dpr);
        ctx.drawImage(img, 0, 0, w, h);
        // Watermark: viewer + order + date, repeated diagonally.
        const mark = `${user?.full_name ?? "View only"} · ${orderCode} · ${new Date().toLocaleDateString("en-IN")} · VIEW ONLY`;
        ctx.save();
        ctx.translate(w / 2, h / 2);
        ctx.rotate(-Math.PI / 6);
        const size = Math.max(11, Math.round(Math.min(w, h) / 26));
        ctx.font = `600 ${size}px system-ui, sans-serif`;
        ctx.textAlign = "center";
        const step = size * 5;
        const reach = Math.hypot(w, h);
        for (let y = -reach; y < reach; y += step) {
          for (let x = -reach; x < reach; x += ctx.measureText(mark).width + size * 4) {
            ctx.fillStyle = "rgba(255,255,255,0.28)";
            ctx.fillText(mark, x + 1, y + 1);
            ctx.fillStyle = "rgba(15,23,42,0.22)";
            ctx.fillText(mark, x, y);
          }
        }
        ctx.restore();
        setState("ready");
      } catch (e) {
        if (!cancelled) {
          setMsg(e instanceof Error ? e.message : "The design couldn't be loaded.");
          setState("error");
        }
      } finally {
        if (url) URL.revokeObjectURL(url);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [orderId, versionId, fileId, orderCode, isPdf, maxHeight, maxWidth, hiRes, user?.full_name]);

  const block = (e: SyntheticEvent) => e.preventDefault();

  if (isPdf || state === "pdf") {
    // The app never lets pages be framed (security), so a PDF can't be shown inline here.
    return (
      <div className={cx("flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900", className)}>
        <FileText className="mt-0.5 h-5 w-5 shrink-0" aria-hidden />
        <div>
          <b>This design was sent as a PDF</b>, which can&apos;t be previewed here. Ask the designer to also send a
          JPG or PNG version of the design so it shows in this box.
        </div>
      </div>
    );
  }

  return (
    <div
      ref={wrap}
      className={cx("group relative flex min-h-[120px] select-none items-center justify-center overflow-hidden rounded-lg",
        !hiRes && "border border-slate-200 bg-slate-50", clickToZoom && state === "ready" && "cursor-zoom-in", className)}
      style={{ WebkitTouchCallout: "none", WebkitUserSelect: "none" } as CSSProperties}
      onContextMenu={block}
      onDragStart={block}
      onClick={clickToZoom && state === "ready" ? () => setZoom(true) : undefined}
      title={clickToZoom && state === "ready" ? "Click to open and zoom" : undefined}
    >
      <canvas ref={canvas} className={cx("block", !hiRes && "max-w-full", state !== "ready" && "hidden")} onContextMenu={block} />
      {clickToZoom && state === "ready" && (
        <span className="pointer-events-none absolute right-2 top-2 inline-flex items-center gap-1 rounded-md bg-black/55 px-1.5 py-0.5 text-[11px] text-white opacity-80 group-hover:opacity-100">
          <ZoomIn className="h-3 w-3" aria-hidden /> Zoom
        </span>
      )}
      {zoom && createPortal(
        // React events still bubble out of a portal: stop them so a click here doesn't reopen it
        <div onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
          <DesignLightbox open onClose={() => setZoom(false)} orderId={orderId} versionId={versionId} fileId={fileId} orderCode={orderCode} />
        </div>,
        document.body,
      )}
      {state === "loading" && <Spinner label="Loading design…" />}
      {state === "error" && (
        <p className="flex items-center gap-2 p-4 text-sm text-slate-500">
          <ImageOff className="h-4 w-4" aria-hidden /> {msg}
        </p>
      )}
    </div>
  );
}

/** Click (or tap) to open a design in a large view-only lightbox. */
export function DesignLightbox({
  open,
  onClose,
  orderId,
  versionId,
  fileId,
  orderCode,
  isPdf,
  title,
  footer,
}: {
  open: boolean;
  onClose: () => void;
  orderId: number;
  versionId?: number | null;
  fileId?: number | null;
  orderCode: string;
  isPdf?: boolean;
  title?: string;
  footer?: ReactNode;
}) {
  // v2.82 (Boss, 20 Dec 2026): full screen with zoom & pan; still view-only and watermarked
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[100] flex flex-col bg-black/90" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="flex items-center gap-3 px-4 py-3 text-sm text-white" onClick={(e) => e.stopPropagation()}>
        <span className="min-w-0 flex-1 truncate">{title ?? `Design — ${orderCode}`} <span className="text-white/50">· view only</span></span>
        <button type="button" onClick={onClose} className="rounded p-1.5 hover:bg-white/10" aria-label="Close"><X className="h-5 w-5" /></button>
      </div>
      <div className="relative min-h-0 flex-1 px-3 pb-3" onClick={(e) => e.stopPropagation()}>
        {isPdf ? (
          <div className="mx-auto max-w-lg"><ProtectedDesign orderId={orderId} versionId={versionId} fileId={fileId} orderCode={orderCode} isPdf clickToZoom={false} /></div>
        ) : (
          <ZoomPan resetKey={`${versionId}-${fileId}`}>
            {(box) => (
              <ProtectedDesign orderId={orderId} versionId={versionId} fileId={fileId} orderCode={orderCode}
                maxHeight={box.h} maxWidth={box.w} hiRes clickToZoom={false} className="!min-h-0 !overflow-visible" />
            )}
          </ZoomPan>
        )}
      </div>
      {footer && <div className="border-t border-white/10 bg-black/60 px-4 py-3" onClick={(e) => e.stopPropagation()}>{footer}</div>}
    </div>
  );
}

/**
 * Hover (mouse) shows a floating preview; click opens the order.
 * On phones there is no hover, so a small eye button opens the lightbox instead.
 */
export function HoverDesign({
  orderId,
  versionId,
  orderCode,
  children,
}: {
  orderId: number;
  versionId: number | null;
  orderCode: string;
  children: ReactNode;
}) {
  const [hover, setHover] = useState<{ x: number; y: number } | null>(null);
  const [box, setBox] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  function enter(e: RMouseEvent) {
    if (!versionId) return;
    const x = e.clientX;
    const y = e.clientY;
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setHover({ x, y }), 250);
  }
  function leave() {
    if (timer.current) clearTimeout(timer.current);
    setHover(null);
  }

  const W = 340;
  const pos = hover
    ? {
        left: Math.min(hover.x + 16, (typeof window !== "undefined" ? window.innerWidth : 1200) - W - 8),
        top: Math.max(8, Math.min(hover.y - 40, (typeof window !== "undefined" ? window.innerHeight : 800) - 300)),
      }
    : null;

  return (
    <div className="relative" onMouseEnter={enter} onMouseLeave={leave}>
      {children}
      {versionId && (
        <button
          type="button"
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            setBox(true);
          }}
          className="absolute right-1.5 top-1.5 rounded-md bg-white/90 p-1 text-slate-500 shadow-xs hover:text-navy-700"
          aria-label={`View design for ${orderCode}`}
        >
          <Eye className="h-3.5 w-3.5" />
        </button>
      )}
      {hover && pos && versionId && (
        <div className="pointer-events-none fixed z-40 rounded-xl border border-slate-200 bg-white p-2 shadow-xl" style={{ ...pos, width: W }}>
          <ProtectedDesign orderId={orderId} versionId={versionId} orderCode={orderCode} maxHeight={260} clickToZoom={false} />
          <div className="mt-1 text-center text-[11px] text-slate-500">{orderCode} · click for full order details</div>
        </div>
      )}
      <DesignLightbox open={box} onClose={() => setBox(false)} orderId={orderId} versionId={versionId} orderCode={orderCode} />
    </div>
  );
}
