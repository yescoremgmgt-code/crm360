"use client";

import { Download, Share2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui";

/** v2.13: download / share the sales order PDF (customer copy, with prices). */
export function OrderPdfButtons({ orderId, code, className }: { orderId: number; code: string; className: string }) {
  const url = `/api/orders/${orderId}/pdf`;
  const [canShare, setCanShare] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    try {
      const probe = new File([new Blob(["x"], { type: "application/pdf" })], "x.pdf", { type: "application/pdf" });
      setCanShare(!!navigator.canShare && navigator.canShare({ files: [probe] }));
    } catch {
      setCanShare(false);
    }
  }, []);

  async function share() {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(url, { credentials: "same-origin" });
      if (!res.ok) throw new Error("Could not make the PDF.");
      // v2.22: use the server's file name (the customer / party name)
      const cd = res.headers.get("Content-Disposition") || "";
      const star = /filename\*=UTF-8''([^;]+)/i.exec(cd);
      const plain = /filename="([^"]+)"/i.exec(cd);
      const name = star ? decodeURIComponent(star[1]) : plain ? plain[1] : `${code}.pdf`;
      const file = new File([await res.blob()], name, { type: "application/pdf" });
      await navigator.share({ files: [file], title: `Sales order ${code}`, text: `Sales order ${code} from Yes Print` });
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message || "Could not share the PDF.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <a href={url} download className={className}>
        <Download className="h-4 w-4" aria-hidden /> Download PDF
      </a>
      {canShare && (
        <Button variant="secondary" loading={busy} onClick={share}>
          <Share2 className="h-4 w-4" aria-hidden /> Share (WhatsApp…)
        </Button>
      )}
      {error && <span className="self-center text-xs text-red-600">{error}</span>}
    </>
  );
}
