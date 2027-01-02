"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

import { apiActivity, readCookie, CSRF_COOKIE } from "@/lib/api";

/**
 * v2.119.0 (Boss, 2 Jan 2027): measures how long the CRM takes to open and to move between pages on this phone / PC,
 * and sends it (in small batches) for the Boss's Speed report. Nothing about the page's content is sent — only the
 * page address (numbers replaced), the time, and the kind of device.
 *
 * - open : from tapping the app / reloading until the first page has shown its data
 * - page : from tapping a link in the CRM until the new page's data has loaded
 * A page counts as loaded when no CRM request has been running for 0.4 s (background checks don't count).
 */
type Sample = { kind: "open" | "page"; path: string; ms: number; timed_out: boolean; requests: number } & Record<string, unknown>;

const QUIET_MS = 400;
const LIMIT_MS = 30_000;
let queue: Sample[] = [];
let device: Record<string, unknown> | null = null;

function baseDevice(): Record<string, unknown> {
  const ua = navigator.userAgent;
  const android = /Android\s([\d.]+)/.exec(ua);
  const ios = /(?:iPhone|iPad).*OS\s([\d_]+)/.exec(ua);
  const model = /Android[^;]*;\s*([^;)]+?)(?:\sBuild|\))/.exec(ua)?.[1]?.trim();
  const chrome = /(?:Chrome|CriOS)\/(\d+)/.exec(ua);
  const firefox = /Firefox\/(\d+)/.exec(ua);
  const safari = !chrome && /Version\/(\d+).*Safari/.exec(ua);
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { effectiveType?: string } };
  return {
    os: android ? `Android ${android[1]}` : ios ? `iOS ${ios[1].replace(/_/g, ".")}` : /Windows/.test(ua) ? "Windows" : /Mac OS X/.test(ua) ? "Mac" : /Linux/.test(ua) ? "Linux" : "Other",
    device: model && model !== "K" ? model : /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : android ? "Android phone" : "Computer",
    browser: chrome ? `Chrome ${chrome[1]}` : firefox ? `Firefox ${firefox[1]}` : safari ? `Safari ${safari[1]}` : "Other",
    installed: window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true,
    memory_gb: nav.deviceMemory ?? null,
    cpus: navigator.hardwareConcurrency || null,
    net: nav.connection?.effectiveType ?? null,
    screen_w: window.screen?.width ?? null,
    app_version: process.env.NEXT_PUBLIC_APP_VERSION ?? null,
  };
}

async function deviceInfo(): Promise<Record<string, unknown>> {
  if (device) return device;
  device = baseDevice();
  try { // Chrome on Android can tell the real phone model
    const uad = (navigator as Navigator & { userAgentData?: { getHighEntropyValues: (h: string[]) => Promise<{ model?: string; platformVersion?: string; platform?: string }> } }).userAgentData;
    if (uad) {
      const h = await uad.getHighEntropyValues(["model", "platformVersion"]);
      if (h.model) device.device = h.model;
      if (h.platform === "Android" && h.platformVersion) device.os = `Android ${h.platformVersion.split(".")[0]}`;
    }
  } catch { /* not available */ }
  return device;
}

function flush() {
  if (!queue.length) return;
  const batch = queue.slice(0, 20);
  queue = queue.slice(20);
  const csrf = readCookie(CSRF_COOKIE);
  fetch("/api/perf", {
    method: "POST", keepalive: true, credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(csrf ? { "X-CSRF-Token": csrf } : {}) },
    body: JSON.stringify({ samples: batch }),
  }).catch(() => undefined);
}

/** Resolves with the time (ms since page start) when the CRM's requests have been quiet, or the limit. */
function whenSettled(start: number): Promise<{ at: number; timedOut: boolean; requests: number }> {
  const startedBefore = apiActivity.started;
  return new Promise((done) => {
    const tick = () => {
      const now = performance.now();
      if (now - start > LIMIT_MS) return done({ at: now, timedOut: true, requests: apiActivity.started - startedBefore });
      const quietSince = Math.max(apiActivity.lastEnd, start);
      if (apiActivity.inflight === 0 && now - quietSince >= QUIET_MS && now - start >= 150) {
        const at = apiActivity.lastEnd > start ? apiActivity.lastEnd : now - QUIET_MS;
        return done({ at, timedOut: false, requests: apiActivity.started - startedBefore });
      }
      window.setTimeout(tick, 100);
    };
    window.setTimeout(tick, 100);
  });
}

async function record(kind: "open" | "page", path: string, start: number) {
  const r = await whenSettled(start);
  if (document.visibilityState !== "visible" && kind === "page") return; // the person switched away: not a fair time
  const d = await deviceInfo();
  queue.push({ ...d, kind, path, ms: Math.max(0, Math.round(r.at - start)), timed_out: r.timedOut, requests: r.requests });
  if (queue.length >= 10) flush();
}

export function PerfMonitor() {
  const pathname = usePathname();
  const first = useRef(true);
  const clickAt = useRef<number | null>(null);

  useEffect(() => {
    // a tap on a link inside the CRM starts the clock for the next page
    const onClick = (e: MouseEvent) => {
      const a = (e.target as HTMLElement | null)?.closest?.("a");
      if (a && a.origin === window.location.origin && !a.target) clickAt.current = performance.now();
    };
    document.addEventListener("click", onClick, true);
    const onHide = () => { if (document.visibilityState === "hidden") flush(); };
    document.addEventListener("visibilitychange", onHide);
    const t = window.setInterval(flush, 60_000);
    return () => {
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("visibilitychange", onHide);
      window.clearInterval(t);
    };
  }, []);

  useEffect(() => {
    if (!pathname) return;
    if (first.current) {
      first.current = false;
      void record("open", pathname, 0); // performance.now() counts from the moment the app/page started loading
      return;
    }
    const c = clickAt.current;
    const start = c !== null && performance.now() - c < 15_000 ? c : performance.now();
    clickAt.current = null;
    void record("page", pathname, start);
  }, [pathname]);

  return null;
}
