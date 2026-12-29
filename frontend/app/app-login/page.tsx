"use client";

/* v2.104 (Boss, 29 Dec 2026): one-click login for the CRM 360 Windows app. The app opens this page in the normal
 * browser; if the browser is logged in, it makes a one-time pass (2 minutes, single use) and hands it to the app
 * through crm360://login — the browser asks "Open CRM 360?" once. */
import { useCallback, useEffect, useState } from "react";

import { api, ApiError, errorMessage } from "@/lib/api";

export default function AppLogin() {
  const [state, setState] = useState<"working" | "sent" | "error">("working");
  const [msg, setMsg] = useState<string | null>(null);

  const go = useCallback(async () => {
    setState("working");
    setMsg(null);
    try {
      const r = await api<{ url: string }>("/auth/app-pass", { method: "POST" });
      window.location.href = r.url;
      setState("sent");
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        window.location.replace("/login?next=/app-login");
        return;
      }
      setMsg(errorMessage(e));
      setState("error");
    }
  }, []);

  useEffect(() => { void go(); }, [go]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 text-center shadow-lg ring-1 ring-slate-200">
        <h1 className="mb-2 text-lg font-semibold text-slate-900">Log in to the CRM 360 Windows app</h1>
        {state === "working" && <p className="text-sm text-slate-600">One moment…</p>}
        {state === "sent" && (
          <>
            <p className="text-sm text-slate-700">
              Your browser asks <b>&quot;Open CRM 360?&quot;</b> — click <b>Open</b>. The app logs in as you.
            </p>
            <p className="mt-2 text-xs text-slate-500">Nothing happened? Make sure CRM 360 is installed on this PC, then try again. The pass works once, for 2 minutes.</p>
          </>
        )}
        {state === "error" && <p className="text-sm text-red-700">{msg}</p>}
        <div className="mt-4 flex justify-center gap-2">
          <button type="button" onClick={() => void go()} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-medium text-white hover:bg-navy-800">Try again</button>
          <button type="button" onClick={() => window.close()} className="rounded-lg px-4 py-2 text-sm text-slate-600 ring-1 ring-slate-300 hover:bg-slate-50">Close this tab</button>
        </div>
      </div>
    </main>
  );
}
