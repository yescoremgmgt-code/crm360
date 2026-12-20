"use client";

import { ChevronLeft, ChevronRight, Download, X } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { ZoomPan } from "@/components/ZoomPan";

/** v2.46: full-screen viewer for designs (images, carousels) and videos. Arrow keys / buttons move between items. */
export interface LightboxItem { url: string; name: string; content_type: string }

export function Lightbox({ items, start = 0, onClose, title, footer, downloadUrl }: {
  items: LightboxItem[]; start?: number; onClose: () => void; title?: string;
  footer?: ReactNode; // v2.82: e.g. Approve / Send back under the picture
  downloadUrl?: (it: LightboxItem) => string | null; // v2.82: null hides the download button
}) {
  const [i, setI] = useState(Math.min(Math.max(start, 0), Math.max(items.length - 1, 0)));
  const go = useCallback((d: number) => setI((x) => (items.length ? (x + d + items.length) % items.length : 0)), [items.length]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) {
        if (e.key === "Escape") (e.target as HTMLElement).blur();
        return;
      }
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowRight") go(1);
      else if (e.key === "ArrowLeft") go(-1);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [go, onClose]);
  const it = items[i];
  if (!it) return null;
  const isImg = it.content_type.startsWith("image/");
  const isVid = it.content_type.startsWith("video/");
  return (
    <div className="fixed inset-0 z-[100] flex flex-col bg-black/90" onClick={onClose} role="dialog" aria-modal="true">
      <div className="flex items-center gap-3 px-4 py-3 text-sm text-white" onClick={(e) => e.stopPropagation()}>
        <span className="min-w-0 flex-1 truncate">{title ? `${title} · ` : ""}{it.name}{items.length > 1 ? ` (${i + 1} of ${items.length})` : ""}</span>
        {(() => {
          const dl = downloadUrl ? downloadUrl(it) : `${it.url}${it.url.includes("?") ? "&" : "?"}download=1`;
          return dl ? <a href={dl} className="rounded p-1.5 hover:bg-white/10" aria-label="Download"><Download className="h-5 w-5" /></a> : null;
        })()}
        <button onClick={onClose} className="rounded p-1.5 hover:bg-white/10" aria-label="Close"><X className="h-5 w-5" /></button>
      </div>
      <div className="relative flex min-h-0 flex-1 items-center justify-center px-12 pb-6" onClick={(e) => e.stopPropagation()}>
        {isImg ? (
          // v2.82: zoom & pan
          <ZoomPan resetKey={it.url}>
            {(box) => (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={it.url} alt={it.name} draggable={false} className="block object-contain" style={{ maxWidth: box.w, maxHeight: box.h }} />
            )}
          </ZoomPan>
        ) : isVid ? (
          // eslint-disable-next-line jsx-a11y/media-has-caption
          <video key={it.url} src={it.url} controls autoPlay className="max-h-full max-w-full" />
        ) : it.content_type === "application/pdf" ? (
          <iframe src={it.url} title={it.name} className="h-full w-full rounded bg-white" />
        ) : (
          <div className="rounded-lg bg-white/10 p-6 text-center text-white">This file can&apos;t be shown here. Use download.</div>
        )}
        {items.length > 1 && (
          <>
            <button onClick={() => go(-1)} className="absolute left-2 z-10 rounded-full bg-white/10 p-2 text-white hover:bg-white/20" aria-label="Previous"><ChevronLeft className="h-6 w-6" /></button>
            <button onClick={() => go(1)} className="absolute right-2 z-10 rounded-full bg-white/10 p-2 text-white hover:bg-white/20" aria-label="Next"><ChevronRight className="h-6 w-6" /></button>
          </>
        )}
      </div>
      {footer && <div className="border-t border-white/10 bg-black/60 px-4 py-3" onClick={(e) => e.stopPropagation()}>{footer}</div>}
    </div>
  );
}
