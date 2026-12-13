"use client";

// Phone push notifications (Web Push). Lets the phone ring for new tasks, messages and
// approvals even when Yes Print CRM 360 is closed. Free: uses the phone browser's own push service.

import { api } from "@/lib/api";

export type PushState = "unsupported" | "needs-install" | "blocked" | "off" | "on";

const KEY_STORE = "ct360-push-key";

export function isIos(): boolean {
  return typeof navigator !== "undefined" && /iPhone|iPad|iPod/i.test(navigator.userAgent);
}

function isStandalone(): boolean {
  return (
    typeof window !== "undefined" &&
    (window.matchMedia("(display-mode: standalone)").matches ||
      (navigator as Navigator & { standalone?: boolean }).standalone === true)
  );
}

export function pushSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

function toKey(b64: string): Uint8Array {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function registration(): Promise<ServiceWorkerRegistration> {
  const existing = await navigator.serviceWorker.getRegistration("/");
  if (existing) return existing;
  await navigator.serviceWorker.register("/sw.js");
  return navigator.serviceWorker.ready;
}

export async function getPushState(): Promise<PushState> {
  if (!pushSupported()) return isIos() && !isStandalone() ? "needs-install" : "unsupported";
  if (Notification.permission === "denied") return "blocked";
  if (Notification.permission !== "granted") return "off";
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  return sub ? "on" : "off";
}

async function send(sub: PushSubscription) {
  const json = sub.toJSON() as { endpoint?: string; keys?: { p256dh?: string; auth?: string } };
  await api<void>("/push/subscribe", {
    method: "POST",
    body: { endpoint: json.endpoint, keys: { p256dh: json.keys?.p256dh, auth: json.keys?.auth } },
  });
}

/** Ask permission (must be called from a tap) and register this phone. */
export async function enablePush(): Promise<PushState> {
  if (!pushSupported()) return getPushState();
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return permission === "denied" ? "blocked" : "off";
  const { key } = await api<{ key: string; enabled: boolean }>("/push/public-key");
  const reg = await registration();
  let sub = await reg.pushManager.getSubscription();
  if (sub && readStoredKey() !== key) {
    await sub.unsubscribe().catch(() => undefined); // server key changed: start fresh
    sub = null;
  }
  if (!sub) {
    sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: toKey(key) as unknown as BufferSource,
    });
  }
  await send(sub);
  storeKey(key);
  return "on";
}

/** Stop notifications on this phone only. */
export async function disablePush(): Promise<PushState> {
  if (!pushSupported()) return getPushState();
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  if (sub) {
    await api<void>("/push/unsubscribe", { method: "POST", body: { endpoint: sub.endpoint } }).catch(() => undefined);
    await sub.unsubscribe().catch(() => undefined);
  }
  return getPushState();
}

/** On every app start: make sure the server still knows this phone (quietly, no prompts). */
export async function syncPush(): Promise<void> {
  if (!pushSupported() || Notification.permission !== "granted") return;
  try {
    const reg = await navigator.serviceWorker.getRegistration("/");
    const sub = reg ? await reg.pushManager.getSubscription() : null;
    const { key } = await api<{ key: string; enabled: boolean }>("/push/public-key");
    if (!sub || readStoredKey() !== key) {
      await enablePush(); // permission already granted, so no prompt appears
      return;
    }
    await send(sub);
  } catch {
    /* try again next time */
  }
}

export async function sendTestPush(): Promise<void> {
  await api<void>("/push/test", { method: "POST" });
}

function readStoredKey(): string | null {
  try {
    return localStorage.getItem(KEY_STORE);
  } catch {
    return null;
  }
}

function storeKey(k: string) {
  try {
    localStorage.setItem(KEY_STORE, k);
  } catch {
    /* ignore */
  }
}
