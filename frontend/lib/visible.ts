"use client";

import { useEffect, useRef } from "react";

/**
 * v2.119.0 (Boss, 2 Jan 2027 — the CRM was getting heavy on salespeople's phones): a repeating check that pauses while
 * the app is in the background (phone locked, another app open, tab hidden) and runs once right away when the app is
 * opened again — instead of waking the phone every minute for nothing.
 */
export function useVisibleInterval(fn: () => void, ms: number, enabled = true) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (!enabled) return;
    let last = Date.now();
    const run = () => { last = Date.now(); ref.current(); };
    const t = window.setInterval(() => { if (document.visibilityState === "visible") run(); }, ms);
    const onVisible = () => {
      if (document.visibilityState === "visible" && Date.now() - last > Math.min(ms, 30_000)) run();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => { window.clearInterval(t); document.removeEventListener("visibilitychange", onVisible); };
  }, [ms, enabled]);
}
