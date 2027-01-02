"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api";

/**
 * v2.119.0: ONE combined background check (GET /api/me/pulse) for the notification bell and the Messages / Groups
 * counts — it used to be three separate requests every minute on every page. It pauses while the app is in the
 * background and checks again as soon as it is opened. The live connection still updates things instantly; anything
 * that hears about a change calls refreshPulse().
 */
export interface Pulse { notifications: number; messages: number | null; groups: number | null }

const EVERY = 60_000;
let state: Pulse | null = null;
const listeners = new Set<(p: Pulse) => void>();
let timer: number | null = null;
let soon: number | null = null;
let last = 0;
let busy = false;

async function fetchNow() {
  if (busy) return;
  busy = true;
  last = Date.now();
  try {
    state = await api<Pulse>("/me/pulse");
    listeners.forEach((l) => l(state!));
  } catch {
    /* offline or logged out: keep the last numbers */
  } finally {
    busy = false;
  }
}

/** Ask for fresh counts (several calls close together become one request). */
export function refreshPulse() {
  if (typeof window === "undefined") return;
  if (soon) window.clearTimeout(soon);
  soon = window.setTimeout(() => { soon = null; void fetchNow(); }, 400);
}

function onVisible() {
  if (document.visibilityState === "visible" && Date.now() - last > 15_000) void fetchNow();
}

function start() {
  if (timer !== null) return;
  void fetchNow();
  timer = window.setInterval(() => { if (document.visibilityState === "visible") void fetchNow(); }, EVERY);
  document.addEventListener("visibilitychange", onVisible);
}

function stop() {
  if (timer !== null) window.clearInterval(timer);
  timer = null;
  document.removeEventListener("visibilitychange", onVisible);
}

export function usePulse(): Pulse | null {
  const [p, setP] = useState<Pulse | null>(state);
  useEffect(() => {
    listeners.add(setP);
    if (state) setP(state);
    start();
    return () => {
      listeners.delete(setP);
      if (listeners.size === 0) stop();
    };
  }, []);
  return p;
}
