"use client";

import { Check, Download, FileText, X, ZoomIn } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { ZoomPan } from "@/components/ZoomPan";
import { ordersService } from "@/services/orders";

/** v2.34.1: a payment proof (photo or PDF) shown over the page. Click outside, ✕ or Esc to close. */
export function ProofLightbox({ fileId, name, type, onClose, footer }: {
  fileId: number; name?: string | null; type?: string | null; onClose: () => void;
  footer?: ReactNode; // v2.89: e.g. Verify / Reject under the screenshot
}) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key === "Escape") onClose();
    };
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
      {footer && <div className="mt-2 rounded-lg bg-black/60 px-4 py-3" onClick={(e) => e.stopPropagation()}>{footer}</div>}
    </div>
  );
}

/** v2.89: Verify / Reject (reason needed) — used inside the proof lightbox. */
export function VerifyBar({ summary, onVerify, onReject }: {
  summary?: ReactNode; onVerify: () => Promise<void>; onReject: (reason: string) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<"" | "ok" | "no">("");
  const [err, setErr] = useState<string | null>(null);
  const run = async (kind: "ok" | "no") => {
    if (kind === "no" && reason.trim().length < 3) { setErr("Write why the proof is rejected."); return; }
    setBusy(kind);
    setErr(null);
    try {
      await (kind === "ok" ? onVerify() : onReject(reason.trim()));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Couldn't save — try again.");
      setBusy("");
    }
  };
  return (
    <div className="mx-auto flex max-w-4xl flex-wrap items-center gap-2 text-white">
      {summary && <div className="w-full text-sm text-white/90">{summary}</div>}
      <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000}
        placeholder="Reason — needed only to reject (e.g. amount not received)"
        className="min-w-[220px] flex-1 rounded-lg border border-white/20 bg-white/10 px-3 py-2 text-sm text-white placeholder:text-white/50 focus:border-white/50 focus:outline-none" />
      <button type="button" disabled={!!busy} onClick={() => void run("no")}
        className="inline-flex items-center gap-1 rounded-lg bg-white/15 px-4 py-2 text-sm font-medium hover:bg-white/25 disabled:opacity-50">
        <X className="h-4 w-4" aria-hidden /> {busy === "no" ? "Rejecting…" : "Reject"}
      </button>
      <button type="button" disabled={!!busy} onClick={() => void run("ok")}
        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold hover:bg-emerald-500 disabled:opacity-50">
        <Check className="h-4 w-4" aria-hidden /> {busy === "ok" ? "Verifying…" : "Verify"}
      </button>
      {err && <p className="w-full text-sm text-red-300">{err}</p>}
    </div>
  );
}

/** v2.89 (Boss, 25 Dec 2026): the payment screenshot shown right on the page; a click opens it big with zoom
 * (and Verify / Reject when `footer` is given). PDFs show a small card. */
export function ProofThumb({ fileId, name, type, height = 180, footer, className }: {
  fileId: number; name?: string | null; type?: string | null; height?: number; footer?: (close: () => void) => ReactNode;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [broken, setBroken] = useState(false);
  const isPdf = (type ?? "").includes("pdf") || (name ?? "").toLowerCase().endsWith(".pdf");
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} title={`${name ?? "Payment proof"} — click to open and zoom`}
        className={`group relative block shrink-0 cursor-zoom-in overflow-hidden rounded-lg bg-slate-100 ring-1 ring-slate-200 hover:ring-2 hover:ring-navy-400 ${className ?? ""}`}
        style={{ height, width: isPdf || broken ? Math.round(height * 0.75) : undefined, maxWidth: "100%" }}>
        {isPdf || broken ? (
          <span className="flex h-full flex-col items-center justify-center gap-1 px-2 text-center text-xs text-slate-600">
            <FileText className="h-8 w-8 text-red-600" aria-hidden />
            <span className="line-clamp-2 break-all">{name ?? (isPdf ? "PDF proof" : "Proof")}</span>
            <span className="font-medium text-navy-700">Open</span>
          </span>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={ordersService.fileThumbUrl(fileId, height > 240 ? 960 : 480)} alt={name ?? "Payment proof"} loading="lazy" decoding="async"
            onError={() => setBroken(true)} className="block h-full w-auto max-w-full object-contain" />
        )}
        <span className="pointer-events-none absolute right-1 top-1 inline-flex items-center gap-0.5 rounded bg-black/55 px-1 py-0.5 text-[10px] text-white opacity-80 group-hover:opacity-100">
          <ZoomIn className="h-3 w-3" aria-hidden /> Zoom
        </span>
      </button>
      {open && <ProofLightbox fileId={fileId} name={name} type={type} onClose={() => setOpen(false)}
        footer={footer ? footer(() => setOpen(false)) : undefined} />}
    </>
  );
}

/** A "Proof" button that opens the lightbox. */
export function ProofButton({ fileId, name, type, className, children, footer }: {
  fileId: number; name?: string | null; type?: string | null; className?: string; children: ReactNode;
  footer?: (close: () => void) => ReactNode; // v2.89
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} title={name ?? "Proof"} className={className}>{children}</button>
      {open && <ProofLightbox fileId={fileId} name={name} type={type} onClose={() => setOpen(false)}
        footer={footer ? footer(() => setOpen(false)) : undefined} />}
    </>
  );
}
