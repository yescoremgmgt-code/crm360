"use client";

import { Download, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { ZoomPan } from "@/components/ZoomPan";
import { ordersService } from "@/services/orders";

/** v2.34.1: a payment proof (photo or PDF) shown over the page. Click outside, ✕ or Esc to close. */
export function ProofLightbox({ fileId, name, type, onClose }: {
  fileId: number; name?: string | null; type?: string | null; onClose: () => void;
}) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  const url = ordersService.fileViewUrl(fileId);
  const isPdf = (type ?? "").includes("pdf") || (name ?? "").toLowerCase().endsWith(".pdf");
  return (
    <div className="fixed inset-0 z-[60] flex flex-col bg-black/80 p-3 sm:p-6" role="dialog" aria-modal="true" aria-label="Payment proof" onClick={onClose}>
      <div className="mb-2 flex items-center gap-2 text-sm text-white" onClick={(e) => e.stopPropagation()}>
        <span className="min-w-0 flex-1 truncate">{name ?? "Payment proof"}</span>
        <a href={ordersService.fileUrl(fileId)} className="inline-flex items-center gap-1 rounded-lg bg-white/10 px-3 py-1.5 hover:bg-white/20">
          <Download className="h-4 w-4" aria-hidden /> Download
        </a>
        <button type="button" onClick={onClose} className="rounded-lg bg-white/10 p-1.5 hover:bg-white/20" aria-label="Close">
          <X className="h-5 w-5" />
        </button>
      </div>
      <div className="flex min-h-0 flex-1 items-center justify-center">
        {isPdf ? (
          <iframe src={url} title={name ?? "Payment proof"} className="h-full w-full max-w-4xl rounded-lg bg-white" onClick={(e) => e.stopPropagation()} />
        ) : (
          <div className="h-full w-full" onClick={(e) => e.stopPropagation()}>
            <ZoomPan>
              {(box) => (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={url} alt={name ?? "Payment proof"} draggable={false} className="block rounded-lg object-contain shadow-2xl"
                  style={{ maxWidth: box.w, maxHeight: box.h }} />
              )}
            </ZoomPan>
          </div>
        )}
      </div>
    </div>
  );
}

/** A "Proof" button that opens the lightbox. */
export function ProofButton({ fileId, name, type, className, children }: {
  fileId: number; name?: string | null; type?: string | null; className?: string; children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} title={name ?? "Proof"} className={className}>{children}</button>
      {open && <ProofLightbox fileId={fileId} name={name} type={type} onClose={() => setOpen(false)} />}
    </>
  );
}
