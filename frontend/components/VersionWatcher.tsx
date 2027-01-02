"use client";

/* v2.66.1: after an update the server runs a new version, but a phone or a tab left open keeps the old screens
   (for example without the new "Lamination sides" box) while the server already expects the new fields.
   This checks the server's version every few minutes and when the app comes back to the front, and shows a
   "Reload" bar when they differ. */

import { RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";

const BUILT = process.env.NEXT_PUBLIC_APP_VERSION ?? "";

export function VersionWatcher() {
  const [server, setServer] = useState<string | null>(null);

  useEffect(() => {
    if (!BUILT) return;
    let stop = false;
    const check = () =>
      fetch("/api/health", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((j: { version?: string } | null) => { if (!stop && j?.version) setServer(j.version); })
        .catch(() => undefined);
    check();
    const t = setInterval(() => { if (document.visibilityState === "visible") check(); }, 5 * 60_000); // v2.119: not in the background
    const onShow = () => document.visibilityState === "visible" && check();
    document.addEventListener("visibilitychange", onShow);
    return () => { stop = true; clearInterval(t); document.removeEventListener("visibilitychange", onShow); };
  }, []);

  if (!server || !BUILT || server === BUILT) return null;
  return (
    <div className="sticky top-0 z-[45] flex flex-wrap items-center justify-center gap-3 bg-amber-500 px-4 py-2 text-sm font-medium text-white print:hidden">
      <span>A new version of the CRM is ready (v{server}). Reload to get the latest screens — save your work first.</span>
      <button
        onClick={() => window.location.reload()}
        className="inline-flex items-center gap-1 rounded-md bg-white px-3 py-1 text-amber-700 hover:bg-amber-50"
      >
        <RefreshCw className="h-4 w-4" aria-hidden /> Reload
      </button>
    </div>
  );
}
